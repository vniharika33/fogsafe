"""Risk fusion: fog + smog + blackspots -> one risk score per stretch, with confidence.

The three inputs update at very different speeds:
  * weather (visibility, dew point...)  hourly model steps
  * air quality (PM2.5)                 hourly steps, model refreshed less often
  * blackspots                          static, hand-placed (changes yearly at most)
So for each stretch we (1) work out WHEN the driver will be there, (2) read each
feed at that exact time by linear interpolation between hourly steps, (3) turn
each input into a 0-1 hazard, (4) fuse them, and (5) estimate how much to trust
the result, weighting each input's reliability by how much it drives the score.
"""
import math

# ---------------------------------------------------------------- helpers

def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def _piecewise(x, table):
    """Linear interpolation through (x, y) points; flat outside the table."""
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return table[-1][1]


def interp(hourly, var, t):
    """Value of `var` at unix time t, linearly interpolated between hourly steps."""
    times = hourly.get("time") or []
    vals = hourly.get(var) or []
    if not times or len(vals) != len(times):
        return None
    if t <= times[0]:
        return vals[0]
    for i in range(1, len(times)):
        if t <= times[i]:
            a, b = vals[i - 1], vals[i]
            if a is None or b is None:
                return a if b is None else b
            f = (t - times[i - 1]) / (times[i] - times[i - 1])
            return a + (b - a) * f
    return None  # beyond the forecast horizon


# ---------------------------------------------------------------- input hazards

# Visibility (metres) -> fog hazard, interpolated in log10(visibility).
_FOG_TABLE = [(math.log10(50), 1.0), (math.log10(200), 0.8), (math.log10(500), 0.5),
              (math.log10(1000), 0.25), (math.log10(5000), 0.0)]


def fog_from_visibility(vis_m):
    if vis_m is None:
        return None
    return clamp(_piecewise(math.log10(max(vis_m, 1.0)), _FOG_TABLE))


def visibility_from_fog(score):
    """Inverse of fog_from_visibility (used when physics says fog but the model doesn't)."""
    table = [(y, x) for x, y in reversed(_FOG_TABLE)]  # increasing score
    return 10 ** _piecewise(score, table)


def fog_from_physics(temp_c, dew_c, rh, wind_kmh):
    """Independent fog signal from near-surface physics: radiation fog forms when the air
    is saturated (temperature close to dew point, humidity ~100%) and the wind is light.
    Weather models often miss shallow ground fog, so this acts as a cross-check."""
    if temp_c is None or dew_c is None:
        return None
    spread = max(0.0, temp_c - dew_c)
    sat = clamp((3.0 - spread) / 2.5)               # 0 at >=3 C spread, 1 at <=0.5 C
    if rh is not None:
        sat = min(sat, clamp((rh - 85) / 12))       # needs RH above ~85%
    calm = 1.0 if wind_kmh is None else clamp((15 - wind_kmh) / 10)  # fog breaks up in wind
    return clamp(sat * calm)


# PM2.5 (ug/m3) -> smog hazard. Breakpoints follow India's AQI bands:
# 30 good, 60 satisfactory, 90 moderate, 120 poor, 250 very poor, >250 severe.
_SMOG_TABLE = [(30, 0.0), (60, 0.1), (90, 0.25), (120, 0.4), (250, 0.75), (400, 1.0)]


def smog_from_pm25(pm25):
    if pm25 is None:
        return None
    return clamp(_piecewise(pm25, _SMOG_TABLE))


def aqi_band(pm25):
    if pm25 is None:
        return "unknown"
    for limit, name in [(30, "Good"), (60, "Satisfactory"), (90, "Moderate"), (120, "Poor"), (250, "Very poor")]:
        if pm25 <= limit:
            return name
    return "Severe"


def blackspot_exposure(seg, spots, margin_km=1.5, max_off_route_km=3.0):
    """0-1: combines blackspots on (or just around) this stretch by severity."""
    keep = 1.0
    hits = []
    for b in spots:
        if b["off_route_km"] > max_off_route_km:
            continue
        if seg["start_km"] - margin_km <= b["km"] <= seg["end_km"] + margin_km:
            keep *= 1 - b["severity"] / 3.0 * 0.85
            hits.append(b)
    return clamp(1 - keep), hits


# ---------------------------------------------------------------- advice

REACTION_S = 2.5        # perception-reaction time used in road design
DECEL_MS2 = 3.0         # gentle-to-firm braking on a damp road
ROAD_LIMIT_KMH = 100    # Yamuna Expressway limit for cars
FOG_LIMIT_KMH = 75      # UP's winter fog speed cap on the expressway


def safe_speed_kmh(visibility_m):
    """Fastest speed at which you can stop within what you can see:
    v*t + v^2/(2a) = visibility  ->  v = a*(-t + sqrt(t^2 + 2*D/a))."""
    if visibility_m is None:
        return ROAD_LIMIT_KMH
    d = max(visibility_m, 10.0)
    v = DECEL_MS2 * (-REACTION_S + math.sqrt(REACTION_S ** 2 + 2 * d / DECEL_MS2))
    kmh = int(v * 3.6 // 5 * 5)
    cap = FOG_LIMIT_KMH if visibility_m < 1000 else ROAD_LIMIT_KMH
    return max(20, min(cap, kmh))


def level_for(score):
    if score < 25:
        return "low"
    if score < 50:
        return "moderate"
    if score < 75:
        return "high"
    return "severe"


# ---------------------------------------------------------------- confidence

def _freshness(age_s, good_h, zero_h):
    if age_s is None:
        return 0.4
    h = age_s / 3600.0
    if h <= good_h:
        return 1.0
    return clamp(1 - 0.5 * (h - good_h) / (zero_h - good_h), 0.3, 1.0)


def confidence(fog, smog, bexp, fog_vis, fog_phys, meta, now, t_eta):
    reasons = []
    lead_h = max(0.0, (t_eta - now) / 3600.0)
    lead = 1 - min(0.35, 0.02 * lead_h)
    if lead_h >= 6:
        reasons.append(f"forecast is {lead_h:.0f} h ahead")

    w_fresh = _freshness(now - meta["weather_at"] if meta.get("weather_at") else None, 1.5, 6)
    a_fresh = _freshness(now - meta["air_at"] if meta.get("air_at") else None, 3, 12)
    if w_fresh < 0.9:
        reasons.append("weather data is a few hours old")
    if a_fresh < 0.9:
        reasons.append("air-quality data is a few hours old")

    if fog_vis is not None and fog_phys is not None:
        agree = 1 - 0.5 * abs(fog_vis - fog_phys)
        if agree < 0.8:
            reasons.append("visibility forecast and humidity/dew point disagree about fog")
    else:
        agree = 0.6
        reasons.append("some weather inputs are missing")

    c_fog = 0.85 * w_fresh * agree        # NWP models are weakest at shallow fog
    c_smog = (0.85 * a_fresh) if smog is not None else 0.4
    c_bs = 0.7                            # hand-placed, approximate locations
    if bexp > 0:
        reasons.append("blackspot positions are approximate")

    # weight each input's reliability by how much it drives this stretch's score
    wf = 0.05 + (fog or 0)
    ws = 0.05 + 0.6 * (smog or 0)
    wb = 0.05 + 0.3 * bexp
    value = (wf * c_fog + ws * c_smog + wb * c_bs) / (wf + ws + wb) * lead

    if meta.get("weather_source") == "sample" or meta.get("air_source") == "sample":
        # Demo data is synthetic, so this is the confidence the app WOULD show for the
        # same numbers from live feeds. The app labels demo mode clearly.
        reasons.insert(0, "demo scenario: confidence shown as if this were live data")

    value = round(clamp(value), 2)
    label = "High" if value >= 0.7 else "Medium" if value >= 0.5 else "Low"
    return {"value": value, "label": label, "reasons": reasons[:4]}


# ---------------------------------------------------------------- fusion

def assess_segment(seg, weather, air, t_eta, spots, meta, now, bhits=None):
    vis = interp(weather, "visibility", t_eta) if weather else None
    temp = interp(weather, "temperature_2m", t_eta) if weather else None
    dew = interp(weather, "dew_point_2m", t_eta) if weather else None
    rh = interp(weather, "relative_humidity_2m", t_eta) if weather else None
    wind = interp(weather, "wind_speed_10m", t_eta) if weather else None
    pm25 = interp(air, "pm2_5", t_eta) if air else None

    fog_vis = fog_from_visibility(vis)
    fog_phys = fog_from_physics(temp, dew, rh, wind)
    # Fusion rule 1: trust the visibility forecast, but let strong saturation physics
    # raise it (models under-forecast shallow radiation fog).
    fog = max(fog_vis or 0.0, 0.75 * (fog_phys or 0.0))
    smog = smog_from_pm25(pm25)
    bexp, hits = bhits if bhits is not None else blackspot_exposure(seg, spots)

    # Fusion rule 2: smog alone cuts visibility less than fog, but fog + smog together
    # ("smog-fog") is denser and lasts longer than either.
    vhaz = clamp(max(fog, 0.6 * (smog or 0)) + 0.3 * fog * (smog or 0))
    # Fusion rule 3: blackspots amplify the weather hazard and add a small baseline.
    score = round(100 * clamp(0.12 * bexp + 0.88 * vhaz * (0.7 + 0.3 * bexp)))

    eff_vis = vis
    if fog_phys is not None and fog > (fog_vis or 0):
        eff_vis = min(vis or 99999, visibility_from_fog(fog))

    return {
        "inputs": {
            "visibility_m": None if vis is None else round(vis),
            "effective_visibility_m": None if eff_vis is None else round(eff_vis),
            "temperature_c": None if temp is None else round(temp, 1),
            "dew_point_c": None if dew is None else round(dew, 1),
            "humidity_pct": None if rh is None else round(rh),
            "wind_kmh": None if wind is None else round(wind, 1),
            "pm25": None if pm25 is None else round(pm25),
            "aqi_band": aqi_band(pm25),
        },
        "scores": {
            "fog": round(fog, 2),
            "fog_from_visibility": None if fog_vis is None else round(fog_vis, 2),
            "fog_from_physics": None if fog_phys is None else round(fog_phys, 2),
            "smog": None if smog is None else round(smog, 2),
            "blackspot": round(bexp, 2),
            "visibility_hazard": round(vhaz, 2),
        },
        "risk": {"score": score, "level": level_for(score)},
        "confidence": confidence(fog, smog, bexp, fog_vis, fog_phys, meta, now, t_eta),
        "safe_speed_kmh": safe_speed_kmh(eff_vis),
        "blackspots": [{"id": b["id"], "name": b["name"], "severity": b["severity"]} for b in hits],
    }


def plan_route(segments, direction):
    """Order stretches in travel order and give each its distance from the start."""
    ordered = segments if direction == "delhi_to_agra" else list(reversed(segments))
    total = max(s["end_km"] for s in segments)
    out = []
    for s in ordered:
        if direction == "delhi_to_agra":
            a, b = s["start_km"], s["end_km"]
        else:
            a, b = total - s["end_km"], total - s["start_km"]
        out.append((s, a, b))
    return out


def assess_route(snapshot, segments, spots, direction, depart, speed_kmh, now):
    meta = snapshot["meta"]
    by_id = {p["seg_id"]: p for p in snapshot["points"]}
    results = []
    for seg, a_km, b_km in plan_route(segments, direction):
        t_enter = depart + a_km / speed_kmh * 3600
        t_mid = depart + (a_km + b_km) / 2 / speed_kmh * 3600
        pt = by_id.get(seg["id"], {})
        r = assess_segment(seg, pt.get("weather"), pt.get("air"), t_mid, spots, meta, now)
        r.update({
            "id": seg["id"], "name": seg["name"], "path": seg["path"],
            "from_start_km": round(a_km, 1), "to_km": round(b_km, 1),
            "eta": int(t_enter), "eta_mid": int(t_mid),
            "warn_at_km": round(max(0.0, a_km - 3.0), 1),
        })
        results.append(r)
    return results


def route_summary(results, speed_kmh):
    levels = {"low": 0, "moderate": 0, "high": 0, "severe": 0}
    planned_h = safe_h = 0.0
    for r in results:
        levels[r["risk"]["level"]] += 1
        km = r["to_km"] - r["from_start_km"]
        planned_h += km / speed_kmh
        safe_h += km / min(speed_kmh, r["safe_speed_kmh"])
    worst = max(results, key=lambda r: r["risk"]["score"])
    mean = sum(r["risk"]["score"] for r in results) / len(results)
    return {
        "levels": levels,
        "worst": {"id": worst["id"], "name": worst["name"], "score": worst["risk"]["score"],
                  "level": worst["risk"]["level"]},
        "mean_score": round(mean),
        "route_score": round(0.6 * worst["risk"]["score"] + 0.4 * mean),
        "planned_minutes": round(planned_h * 60),
        "safe_minutes": round(safe_h * 60),
        "extra_minutes_at_safe_speed": round((safe_h - planned_h) * 60),
    }


def best_departure(snapshot, segments, spots, direction, speed_kmh, now, start, hours=12):
    """Try departures every hour for the next `hours` hours; return the safest."""
    return best_departure_for(
        lambda dep: assess_route(snapshot, segments, spots, direction, dep, speed_kmh, now),
        speed_kmh, start, hours)


def best_departure_for(evaluate, speed_kmh, start, hours=12):
    """Generic version: `evaluate(depart)` returns the assessed stretches for that departure."""
    options = []
    for h in range(hours + 1):
        dep = start + h * 3600
        res = evaluate(dep)
        if any(r["inputs"]["visibility_m"] is None for r in res):
            break  # past the forecast horizon
        s = route_summary(res, speed_kmh)
        options.append({"depart": int(dep), "route_score": s["route_score"],
                        "worst_level": s["worst"]["level"]})
    if not options:
        return None
    best = min(options, key=lambda o: (o["route_score"], o["depart"]))
    return {"best": best, "options": options}
