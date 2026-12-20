"""Built-in "foggy winter night" scenario.

Used when (a) the live feeds can't be reached, or (b) the user picks the demo
scenario in the app (handy when the real sky is clear on recording day).
It is SYNTHETIC: shaped like a typical December radiation-fog night on the
Delhi-Agra corridor (fog thickest 2-8 AM IST, worst in open low-lying stretches,
PM2.5 highest near the Delhi end). Every response built from it is labelled.
"""
import math
import time

IST = 5.5 * 3600

# Per-segment "fog proneness" (0-1) and PM2.5 baseline, Delhi end -> Agra end.
_FOG_PRONE = [0.45, 0.6, 0.95, 0.85, 0.7, 0.9, 1.0, 0.8, 0.6, 0.5]
_PM_BASE = [310, 290, 260, 235, 215, 205, 195, 190, 200, 215]


def _fog_strength(hour_ist):
    """0 at 1 PM, peaking about 5-6 AM IST."""
    # smooth bump centred on 5.5 h, wide enough to cover ~10 PM - 10 AM
    d = min(abs(hour_ist - 5.5), 24 - abs(hour_ist - 5.5))
    return max(0.0, math.cos(min(math.pi / 2, d / 7.5 * math.pi / 2))) ** 1.6


def _prone_at(lat, lon):
    """Smooth made-up fog proneness for any place, so the same spot gets the same demo fog
    on every route (makes route comparisons in demo mode consistent)."""
    v = 0.55 + 0.3 * math.sin(3.1 * lat + 1.3) * math.cos(2.7 * lon) + 0.15 * math.sin(11 * lat) * math.sin(9 * lon)
    return max(0.2, min(1.0, v))


def _pm_at(lat, lon):
    """Made-up PM2.5 baseline: highest around Delhi, easing with distance."""
    d = math.hypot((lat - 28.61) * 111, (lon - 77.21) * 98)
    return 150 + 170 * math.exp(-d / 220)


def build(n_points, start=None, hours=72, points=None):
    now = int(time.time()) if start is None else int(start)
    t0 = now - now % 3600 - 2 * 3600
    times = [t0 + h * 3600 for h in range(hours + 2)]
    weather, air = [], []
    for i in range(n_points):
        if points:
            fp, pmb = _prone_at(*points[i]), _pm_at(*points[i])
        else:
            fp, pmb = _FOG_PRONE[i % len(_FOG_PRONE)], _PM_BASE[i % len(_PM_BASE)]
        w = {"time": times, "visibility": [], "temperature_2m": [], "dew_point_2m": [],
             "relative_humidity_2m": [], "wind_speed_10m": []}
        a = {"time": times, "pm2_5": [], "pm10": []}
        for t in times:
            hr = ((t + IST) % 86400) / 3600.0
            f = _fog_strength(hr) * fp
            vis = 6000 * (1 - f) ** 3 + 40
            temp = 9 + 8 * (1 - _fog_strength(hr))
            spread = max(0.2, 4.5 * (1 - f))
            w["visibility"].append(round(vis))
            w["temperature_2m"].append(round(temp, 1))
            w["dew_point_2m"].append(round(temp - spread, 1))
            w["relative_humidity_2m"].append(round(min(100, 100 - 5 * spread)))
            w["wind_speed_10m"].append(round(3 + 9 * (1 - f), 1))
            pm = pmb * (0.75 + 0.45 * _fog_strength(hr))
            a["pm2_5"].append(round(pm))
            a["pm10"].append(round(pm * 1.6))
        weather.append(w)
        air.append(a)
    return weather, air
