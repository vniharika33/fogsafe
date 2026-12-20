"""Builds a data snapshot for every stretch: live where possible, demo data otherwise."""
import time

from . import corridor, sample, sources

STALE_AFTER_S = 3 * 3600


def build_snapshot(force_sample=False):
    segs = corridor.segments()
    points = [tuple(s["mid"]) for s in segs]
    now = int(time.time())
    errors = []
    if force_sample:
        weather = air = None
        w_at = a_at = None
    else:
        weather, w_at, air, a_at, errors = sources.fetch_live(points)

    s_weather, s_air = sample.build(len(points), start=now)
    meta = {
        "created_at": now,
        "weather_source": "open-meteo" if weather else "sample",
        "air_source": "open-meteo-cams" if air else "sample",
        "weather_at": w_at or now,
        "air_at": a_at or now,
        "errors": errors,
    }
    weather = weather or s_weather
    air = air or s_air
    return {
        "meta": meta,
        "points": [
            {"seg_id": s["id"], "lat": s["mid"][0], "lon": s["mid"][1], "weather": w, "air": a}
            for s, w, a in zip(segs, weather, air)
        ],
    }


def data_mode(meta):
    if meta["weather_source"] == "sample" and meta["air_source"] == "sample":
        return "demo"
    if meta["weather_source"] == "sample" or meta["air_source"] == "sample":
        return "partial"
    return "live"


def is_stale(snapshot, now=None):
    now = now or int(time.time())
    return snapshot is None or now - snapshot["meta"]["created_at"] > STALE_AFTER_S
