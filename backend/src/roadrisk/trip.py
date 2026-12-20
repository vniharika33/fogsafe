"""Any-route mode: compare 2-3 real road routes between any two places in India.

Routing comes from the public OSRM server (OpenStreetMap data, free, no key). It is a demo
server meant for light use, so results are cached and each driver request makes one routing
call. If it can't be reached, the app falls back to clearly labelled approximate routes.

Each route is split into stretches; fog and smog for every stretch of every route come from
ONE weather call and ONE air-quality call (Open-Meteo accepts many locations at once). The
same fusion and confidence code as the expressway mode then scores each stretch.
"""
import json
import math
import time
import urllib.request

from . import blackspots, corridor, explain, risk, sample, sources
from .places import nearest_city

OSRM_URL = "https://router.project-osrm.org/route/v1/driving/"
MAX_TRIP_KM = 1500
_route_cache = {}
_wx_cache = {}
CACHE_S = 30 * 60


# ----------------------------------------------------------------- geometry

def _cum(pts):
    c = [0.0]
    for i in range(1, len(pts)):
        c.append(c[-1] + corridor.haversine_km(pts[i - 1], pts[i]))
    return c


def _point_at(pts, cum, km):
    km = max(0.0, min(cum[-1], km))
    for i in range(1, len(cum)):
        if km <= cum[i]:
            t = (km - cum[i - 1]) / ((cum[i] - cum[i - 1]) or 1e-9)
            a, b = pts[i - 1], pts[i]
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return pts[-1]


def _downsample(pts, max_points=400):
    if len(pts) <= max_points:
        return pts
    step = len(pts) / max_points
    out = [pts[int(i * step)] for i in range(max_points)]
    out.append(pts[-1])
    return out


def _dist_to_path_km(lat, lon, path):
    best = float("inf")
    for i in range(1, len(path)):
        a, b = path[i - 1], path[i]
        kx = 111.32 * math.cos(math.radians((a[0] + b[0]) / 2))
        ky = 110.57
        ax, ay, bx, by = a[1] * kx, a[0] * ky, b[1] * kx, b[0] * ky
        px, py = lon * kx, lat * ky
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy or 1e-9
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
        best = min(best, math.hypot(px - (ax + t * dx), py - (ay + t * dy)))
    return best


def stretch_blackspots(path, spots, within_km=2.0):
    keep, hits = 1.0, []
    for b in spots:
        if _dist_to_path_km(b["lat"], b["lon"], path) <= within_km:
            keep *= 1 - b["severity"] / 3.0 * 0.85
            hits.append(b)
    return risk.clamp(1 - keep), hits


def assign_blackspots(per_route, spots, max_km=5.0, tie_km=1.5):
    """Attach each hand-placed blackspot to the stretch it sits next to.

    The blackspot points are hand-placed and can be a few km off the real road, so a tight
    distance test misses them. Instead, a blackspot belongs to the route(s) that pass closest
    to it (within `max_km`, and within `tie_km` of the closest route, so a parallel highway
    10+ km away doesn't get it), and only to the nearest stretch on each such route.
    Returns {stretch_id: (exposure, [blackspots])}."""
    hits = {s["id"]: [] for _, _, st in per_route for s in st}
    for b in spots:
        near = []
        for _, _, st in per_route:
            best = min(((_dist_to_path_km(b["lat"], b["lon"], s["path"]), s["id"]) for s in st),
                       default=(float("inf"), None))
            near.append(best)
        closest = min((d for d, _ in near), default=float("inf"))
        for d, sid in near:
            if sid and d <= max_km and d <= closest + tie_km:
                hits[sid].append(b)
    out = {}
    for sid, hs in hits.items():
        keep = 1.0
        for b in hs:
            keep *= 1 - b["severity"] / 3.0 * 0.85
        out[sid] = (risk.clamp(1 - keep), hs)
    return out


# ----------------------------------------------------------------- routes

def fetch_routes(a, b):
    """Up to 3 OSRM routes as [{'pts': [(lat, lon)...], 'km', 'minutes', 'label'}]."""
    key = (round(a["lat"], 3), round(a["lon"], 3), round(b["lat"], 3), round(b["lon"], 3))
    hit = _route_cache.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    url = (OSRM_URL + f"{a['lon']},{a['lat']};{b['lon']},{b['lat']}"
           + "?alternatives=3&overview=full&geometries=geojson&steps=false")
    req = urllib.request.Request(url, headers={"User-Agent": "FogSafe/1.0 (Winter Hacks hackathon demo)"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError(data.get("message") or data.get("code") or "no route")
    out = []
    for r in data["routes"][:3]:
        pts = [(c[1], c[0]) for c in r["geometry"]["coordinates"]]
        summary = (r.get("legs") or [{}])[0].get("summary") or ""
        out.append({"pts": pts, "km": r["distance"] / 1000.0, "minutes": r["duration"] / 60.0,
                    "label": summary})
    _route_cache[key] = (time.time(), out)
    return out


def approximate_routes(a, b):
    """Fallback when routing is unreachable: a direct line and one bent alternative.
    Clearly NOT real roads; the app says so."""
    A, B = (a["lat"], a["lon"]), (b["lat"], b["lon"])
    direct = corridor.haversine_km(A, B)
    routes = []
    for k, bend in enumerate((0.0, 0.12)):
        mid = ((A[0] + B[0]) / 2 + bend * (B[1] - A[1]), (A[1] + B[1]) / 2 - bend * (B[0] - A[0]))
        pts = []
        for i in range(41):
            t = i / 40
            # quadratic curve through the bent midpoint
            lat = (1 - t) ** 2 * A[0] + 2 * (1 - t) * t * mid[0] + t * t * B[0]
            lon = (1 - t) ** 2 * A[1] + 2 * (1 - t) * t * mid[1] + t * t * B[1]
            pts.append((lat, lon))
        km = sum(corridor.haversine_km(pts[i - 1], pts[i]) for i in range(1, len(pts))) * 1.25
        routes.append({"pts": pts, "km": km, "minutes": km / 65 * 60,
                       "label": f"Approximate route {k + 1}"})
    return routes, direct


def split(route, route_id):
    pts = route["pts"]
    cum = _cum(pts)
    total = cum[-1]
    n = max(4, min(20, round(total / 15)))
    step = total / n
    real_km = route["km"]
    scale = real_km / total if total else 1.0  # report the routing engine's distance
    out = []
    for i in range(n):
        s, e = i * step, (i + 1) * step
        path = [_point_at(pts, cum, s + (e - s) * j / 6) for j in range(7)]
        mid = _point_at(pts, cum, (s + e) / 2)
        town = nearest_city(mid[0], mid[1])
        a_km, b_km = s * scale, e * scale
        out.append({
            "id": f"{route_id}-{i + 1:02d}",
            "name": f"near {town}" if town else f"km {a_km:.0f}-{b_km:.0f}",
            "start_km": round(a_km, 1), "end_km": round(b_km, 1),
            "mid": (round(mid[0], 4), round(mid[1], 4)),
            "path": [[round(p[0], 5), round(p[1], 5)] for p in path],
        })
    return out


# ----------------------------------------------------------------- weather for many points

def _weather_for(points, force_sample):
    now = int(time.time())
    errors = []
    weather = air = None
    w_at = a_at = None
    key = tuple((round(p[0], 2), round(p[1], 2)) for p in points)
    if not force_sample:
        hit = _wx_cache.get(key)
        if hit and now - hit[0] < CACHE_S:
            return hit[1]
        weather, w_at, air, a_at, errors = sources.fetch_live(points)
    s_w, s_a = sample.build(len(points), start=now, points=points)
    meta = {"created_at": now,
            "weather_source": "open-meteo" if weather else "sample",
            "air_source": "open-meteo-cams" if air else "sample",
            "weather_at": w_at or now, "air_at": a_at or now, "errors": errors}
    result = (meta, weather or s_w, air or s_a)
    if weather and air:
        _wx_cache[key] = (now, result)
    return result


# ----------------------------------------------------------------- the trip

def plan_trip(origin, dest, depart, scenario, now=None):
    now = now or int(time.time())
    direct = corridor.haversine_km((origin["lat"], origin["lon"]), (dest["lat"], dest["lon"]))
    if direct < 5:
        raise ValueError("Those two places are too close together to compare routes.")
    if direct > MAX_TRIP_KM:
        raise ValueError(f"Please pick places less than {MAX_TRIP_KM} km apart.")

    routing = "osrm"
    routing_error = None
    try:
        routes = fetch_routes(origin, dest)
    except Exception as exc:
        routes, _ = approximate_routes(origin, dest)
        routing, routing_error = "approximate", f"routing service unreachable: {exc}"

    spots = blackspots.all_blackspots()
    all_stretches = []
    per_route = []
    for i, r in enumerate(routes):
        rid = "ABC"[i]
        st = split(r, rid)
        per_route.append((rid, r, st))
        all_stretches.extend(st)

    bh_all = assign_blackspots(per_route, spots)
    meta, weather, air = _weather_for([s["mid"] for s in all_stretches], scenario == "demo")
    snap_points = {s["id"]: (w, a) for s, w, a in zip(all_stretches, weather, air)}

    out_routes = []
    for rid, r, st in per_route:
        speed = max(30.0, min(110.0, r["km"] / (r["minutes"] / 60.0))) if r["minutes"] else 60.0
        bh = {s["id"]: bh_all[s["id"]] for s in st}

        def evaluate(dep, st=st, speed=speed, bh=bh):
            res = []
            for s in st:
                t_enter = dep + s["start_km"] / speed * 3600
                t_mid = dep + (s["start_km"] + s["end_km"]) / 2 / speed * 3600
                w, a = snap_points[s["id"]]
                x = risk.assess_segment(s, w, a, t_mid, spots, meta, now, bhits=bh[s["id"]])
                x.update({"id": s["id"], "name": s["name"], "path": s["path"],
                          "from_start_km": s["start_km"], "to_km": s["end_km"],
                          "eta": int(t_enter), "eta_mid": int(t_mid),
                          "warn_at_km": round(max(0.0, s["start_km"] - 3.0), 1)})
                res.append(x)
            return res

        res = evaluate(depart)
        explain.add_explanations(res)
        summary = risk.route_summary(res, speed)
        best = risk.best_departure_for(evaluate, speed, max(now, depart - 6 * 3600))
        near = {b["id"]: b for x in res for b in x["blackspots"]}
        out_routes.append({
            "id": rid,
            "label": r["label"] or f"Route {rid}",
            "distance_km": round(r["km"], 1),
            "duration_min": round(r["minutes"]),
            "avg_speed_kmh": round(speed),
            "path": [[round(p[0], 5), round(p[1], 5)] for p in _downsample(r["pts"])],
            "summary": summary,
            "best_departure": best,
            "segments": res,
            "alerts": [{"segment": x["id"], "warn_at_km": x["warn_at_km"], "level": x["risk"]["level"],
                        "message": x["advice"]} for x in res if x["risk"]["level"] in ("high", "severe")],
            "blackspots_on_route": len(near),
        })

    # Safest route first; if two are close in risk, the faster one wins.
    fastest = min(out_routes, key=lambda r: r["duration_min"])
    def rank(r):
        return (round(r["summary"]["route_score"] / 6), r["duration_min"])
    ordered = sorted(out_routes, key=rank)
    rec = ordered[0]
    for r in out_routes:
        r["tags"] = (["safest"] if r is rec else []) + (["fastest"] if r is fastest else [])

    return {
        "from": origin, "to": dest,
        "request": {"depart": depart, "scenario": scenario},
        "generated_at": now,
        "recommended": rec["id"],
        "routes": ordered,
        "data": {"mode": _mode(meta), "routing": routing, "routing_error": routing_error,
                 "weather_source": meta["weather_source"], "air_source": meta["air_source"],
                 "weather_at": meta["weather_at"], "air_at": meta["air_at"],
                 "errors": meta["errors"] + ([routing_error] if routing_error else []),
                 "blackspot_note": blackspots.DATA_NOTE + " Outside the Yamuna Expressway there are "
                                   "no blackspots in the app yet, because India has no free "
                                   "nationwide blackspot map with coordinates."},
        "blackspots": spots,
    }


def _mode(meta):
    if meta["weather_source"] == "sample" and meta["air_source"] == "sample":
        return "demo"
    if meta["weather_source"] == "sample" or meta["air_source"] == "sample":
        return "partial"
    return "live"
