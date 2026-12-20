"""Live data from Open-Meteo (free for non-commercial use, no API key).

Two feeds that update at different speeds:
  * Weather (visibility, temperature, dew point, humidity, wind) - hourly model runs.
  * Air quality (PM2.5, PM10) - CAMS model, hourly steps, refreshed less often.
Each segment midpoint is one location; Open-Meteo accepts many locations in one call
and returns a JSON list (one object per location).

Uses only the Python standard library so the Lambda needs no extra packages.
"""
import json
import time
import urllib.parse
import urllib.request

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
WEATHER_VARS = ["visibility", "temperature_2m", "dew_point_2m", "relative_humidity_2m", "wind_speed_10m"]
AIR_VARS = ["pm2_5", "pm10"]
TIMEOUT_S = 7


def _get(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={"User-Agent": "winter-road-risk-demo/1.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _as_list(payload):
    # One location -> object; many -> list. Normalise to a list.
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and payload.get("error"):
        raise RuntimeError(payload.get("reason", "Open-Meteo error"))
    return [payload]


def _coords(points):
    return {
        "latitude": ",".join(str(p[0]) for p in points),
        "longitude": ",".join(str(p[1]) for p in points),
    }


def fetch_weather(points, hours=72):
    params = dict(_coords(points), hourly=",".join(WEATHER_VARS), timeformat="unixtime",
                  forecast_hours=hours, past_hours=2, wind_speed_unit="kmh")
    data = _as_list(_get(WEATHER_URL, params))
    if len(data) != len(points):
        raise RuntimeError("weather: location count mismatch")
    return [d["hourly"] for d in data]


def fetch_air(points, hours=72):
    params = dict(_coords(points), hourly=",".join(AIR_VARS), timeformat="unixtime",
                  forecast_hours=hours, past_hours=2)
    data = _as_list(_get(AIR_URL, params))
    if len(data) != len(points):
        raise RuntimeError("air: location count mismatch")
    return [d["hourly"] for d in data]


def fetch_live(points):
    """Returns (weather_list, weather_time, air_list, air_time, errors).
    Both feeds are fetched in parallel. Either list may be None if that feed failed;
    the caller fills the gap."""
    from concurrent.futures import ThreadPoolExecutor

    errors = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        fw = pool.submit(fetch_weather, points)
        fa = pool.submit(fetch_air, points)
        weather = air = None
        w_at = a_at = None
        try:
            weather = fw.result()
            w_at = int(time.time())
        except Exception as exc:  # network, HTTP or format error
            errors.append(f"weather feed failed: {exc}")
        try:
            air = fa.result()
            a_at = int(time.time())
        except Exception as exc:
            errors.append(f"air-quality feed failed: {exc}")
    return weather, w_at, air, a_at, errors
