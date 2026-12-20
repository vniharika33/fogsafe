"""Lambda behind API Gateway (HTTP API). Serves the web app and the risk API.

GET  /                -> the map app (web/index.html and its files)
GET  /api/health      -> quick check
GET  /api/trip        -> any two places: compare 2-3 routes, safest first
       ?from=Delhi&to=Jaipur&depart=<unix seconds>&scenario=live|demo
GET  /api/route       -> risk for every stretch of the Yamuna Expressway
       ?direction=delhi_to_agra|agra_to_delhi
       &depart=<unix seconds>   (default: now)
       &speed=<planned km/h>    (default: 90)
       &scenario=live|demo      (demo = built-in foggy-night data)
POST /api/refresh     -> pull fresh data now (only if ALLOW_REFRESH=true, e.g. locally)
"""
import base64
import json
import os
import time
from pathlib import Path

from roadrisk import blackspots, corridor, explain, pipeline, places, risk, store, trip

WEB_DIR = Path(__file__).resolve().parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml",
         ".png": "image/png", ".txt": "text/plain; charset=utf-8"}
BINARY = {".png"}


def _resp(status, body, ctype="application/json", cache="no-store"):
    if not isinstance(body, str):
        body = json.dumps(body)
    return {"statusCode": status, "headers": {"Content-Type": ctype, "Cache-Control": cache,
                                              "Access-Control-Allow-Origin": "*"}, "body": body}


def _static(path):
    name = "index.html" if path in ("", "/") else path.lstrip("/")
    f = (WEB_DIR / name).resolve()
    if WEB_DIR not in f.parents or not f.is_file():
        return _resp(404, {"error": "not found"})
    if f.suffix in BINARY:
        r = _resp(200, base64.b64encode(f.read_bytes()).decode("ascii"), TYPES[f.suffix], "max-age=3600")
        r["isBase64Encoded"] = True
        return r
    return _resp(200, f.read_text(encoding="utf-8"), TYPES.get(f.suffix, "text/plain"), "max-age=60")


def _num(qs, key, default, lo, hi):
    try:
        return max(lo, min(hi, float(qs.get(key, default))))
    except (TypeError, ValueError):
        return default


def get_snapshot(scenario):
    if scenario == "demo":
        return pipeline.build_snapshot(force_sample=True)
    snap = store.load()
    if pipeline.is_stale(snap):
        fresh = pipeline.build_snapshot()
        if pipeline.data_mode(fresh["meta"]) != "demo":
            try:
                store.save(fresh)
            except Exception as exc:
                print(json.dumps({"store_save_error": str(exc)}))
            snap = fresh
        elif snap is None:
            snap = fresh  # nothing live and nothing cached: fall back to demo data
    return snap


def route(qs):
    now = int(time.time())
    direction = qs.get("direction", "delhi_to_agra")
    if direction not in corridor.DIRECTIONS:
        return _resp(400, {"error": "direction must be delhi_to_agra or agra_to_delhi"})
    scenario = "demo" if qs.get("scenario") == "demo" else "live"
    depart = int(_num(qs, "depart", now, now - 3600, now + 24 * 3600))
    speed = _num(qs, "speed", 90, 30, 120)

    snap = get_snapshot(scenario)
    segs = corridor.segments()
    spots = blackspots.all_blackspots()
    results = risk.assess_route(snap, segs, spots, direction, depart, speed, now)
    explain.add_explanations(results)
    summary = risk.route_summary(results, speed)
    best = risk.best_departure(snap, segs, spots, direction, speed, now, max(now, depart - 6 * 3600))
    alerts = [
        {"segment": r["id"], "warn_at_km": r["warn_at_km"], "level": r["risk"]["level"],
         "message": r["advice"]}
        for r in results if r["risk"]["level"] in ("high", "severe")
    ]
    meta = snap["meta"]
    return _resp(200, {
        "route": {"name": corridor.ROUTE_NAME, "direction": direction,
                  "direction_label": corridor.DIRECTIONS[direction],
                  "length_km": round(corridor.LENGTH_KM, 1), "waypoints": corridor.WAYPOINTS},
        "request": {"depart": depart, "speed_kmh": speed, "scenario": scenario},
        "generated_at": now,
        "data": {"mode": pipeline.data_mode(meta), "weather_source": meta["weather_source"],
                 "air_source": meta["air_source"], "weather_at": meta["weather_at"],
                 "air_at": meta["air_at"], "snapshot_at": meta["created_at"],
                 "errors": meta.get("errors", []), "blackspot_note": blackspots.DATA_NOTE},
        "summary": summary,
        "best_departure": best,
        "segments": results,
        "alerts": alerts,
        "blackspots": spots,
    })


def trip_route(qs):
    now = int(time.time())
    scenario = "demo" if qs.get("scenario") == "demo" else "live"
    depart = int(_num(qs, "depart", now, now - 3600, now + 24 * 3600))
    try:
        origin = places.geocode(qs.get("from", ""))
        dest = places.geocode(qs.get("to", ""))
        return _resp(200, trip.plan_trip(origin, dest, depart, scenario, now))
    except ValueError as exc:
        return _resp(400, {"error": str(exc)})


def handler(event, context):
    method = (event.get("requestContext", {}).get("http", {}).get("method") or "GET").upper()
    path = event.get("rawPath") or "/"
    qs = event.get("queryStringParameters") or {}
    try:
        if path == "/api/health":
            return _resp(200, {"ok": True, "time": int(time.time())})
        if path == "/api/route" and method == "GET":
            return route(qs)
        if path == "/api/trip" and method == "GET":
            return trip_route(qs)
        if path == "/api/refresh" and method == "POST":
            if os.environ.get("ALLOW_REFRESH", "false").lower() != "true":
                return _resp(403, {"error": "refresh is disabled here"})
            snap = pipeline.build_snapshot()
            if pipeline.data_mode(snap["meta"]) != "demo":
                store.save(snap)
            return _resp(200, {"mode": pipeline.data_mode(snap["meta"]), "errors": snap["meta"]["errors"]})
        if path.startswith("/api/"):
            return _resp(404, {"error": "unknown endpoint"})
        if method == "GET":
            return _static(path)
        return _resp(405, {"error": "method not allowed"})
    except Exception as exc:
        print(json.dumps({"error": repr(exc)}))
        return _resp(500, {"error": "internal error"})
