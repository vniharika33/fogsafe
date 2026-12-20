"""Turning a place name into coordinates.

1. A small built-in list of Indian cities (approximate city-centre coordinates). It answers
   instantly, works offline, and keeps calls to the free geocoder low.
2. Otherwise OpenStreetMap's Nominatim (free, no key). Its usage policy asks for at most one
   request per second, an identifying User-Agent and caching, so results are cached here and
   this app only geocodes when a driver asks for a trip.
"""
import json
import time
import urllib.parse
import urllib.request

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "FogSafe/1.0 (Winter Hacks hackathon demo)"

# name -> (lat, lon). Approximate city centres.
CITIES = {
    "delhi": (28.6139, 77.2090), "new delhi": (28.6139, 77.2090), "noida": (28.5355, 77.3910),
    "greater noida": (28.4744, 77.5040), "gurugram": (28.4595, 77.0266), "gurgaon": (28.4595, 77.0266),
    "ghaziabad": (28.6692, 77.4538), "faridabad": (28.4089, 77.3178), "agra": (27.1767, 78.0081),
    "mathura": (27.4924, 77.6737), "aligarh": (27.8974, 78.0880), "jewar": (28.1225, 77.5560),
    "jaipur": (26.9124, 75.7873), "alwar": (27.5530, 76.6346), "chandigarh": (30.7333, 76.7794),
    "ambala": (30.3782, 76.7767), "panipat": (29.3909, 76.9635), "karnal": (29.6857, 76.9905),
    "sonipat": (28.9931, 77.0151), "rohtak": (28.8955, 76.6066), "hisar": (29.1492, 75.7217),
    "ludhiana": (30.9010, 75.8573), "amritsar": (31.6340, 74.8723), "jalandhar": (31.3260, 75.5762),
    "lucknow": (26.8467, 80.9462), "kanpur": (26.4499, 80.3319), "prayagraj": (25.4358, 81.8463),
    "varanasi": (25.3176, 82.9739), "patna": (25.5941, 85.1376), "meerut": (28.9845, 77.7064),
    "dehradun": (30.3165, 78.0322), "haridwar": (29.9457, 78.1642), "bareilly": (28.3670, 79.4304),
    "moradabad": (28.8386, 78.7733), "gwalior": (26.2183, 78.1828), "etawah": (26.7856, 79.0158),
    "firozabad": (27.1592, 78.3957), "bhopal": (23.2599, 77.4126), "indore": (22.7196, 75.8577),
    "kolkata": (22.5726, 88.3639), "mumbai": (19.0760, 72.8777), "pune": (18.5204, 73.8567),
    "hyderabad": (17.3850, 78.4867), "bengaluru": (12.9716, 77.5946), "bangalore": (12.9716, 77.5946),
    "chennai": (13.0827, 80.2707), "ahmedabad": (23.0225, 72.5714),
}

_cache = {}
_last_call = [0.0]


def _title(name):
    return " ".join(w.capitalize() for w in name.split())


def parse_coords(text):
    """Accepts '28.61, 77.21' style input."""
    try:
        a, b = [float(x) for x in text.replace(" ", "").split(",")]
    except ValueError:
        return None
    if 6 <= a <= 38 and 68 <= b <= 98:  # roughly India
        return a, b
    return None


def geocode(text):
    """Returns {'name', 'lat', 'lon', 'source'} or raises ValueError."""
    q = " ".join((text or "").strip().split())
    if not q:
        raise ValueError("Please enter a place.")
    key = q.lower()
    if key in CITIES:
        lat, lon = CITIES[key]
        return {"name": _title(q), "lat": lat, "lon": lon, "source": "built-in city list"}
    xy = parse_coords(q)
    if xy:
        return {"name": f"{xy[0]:.4f}, {xy[1]:.4f}", "lat": xy[0], "lon": xy[1], "source": "coordinates"}
    if key in _cache:
        return _cache[key]
    wait = 1.0 - (time.time() - _last_call[0])  # Nominatim: max 1 request per second
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()
    params = {"q": q, "format": "jsonv2", "countrycodes": "in", "limit": 1}
    req = urllib.request.Request(NOMINATIM_URL + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            hits = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Couldn't look up '{q}' right now. Try a city name like Delhi or Jaipur.") from exc
    if not hits:
        raise ValueError(f"Couldn't find '{q}' in India. Try a nearby city name.")
    h = hits[0]
    out = {"name": h.get("name") or h.get("display_name", q).split(",")[0],
           "lat": float(h["lat"]), "lon": float(h["lon"]), "source": "OpenStreetMap Nominatim"}
    _cache[key] = out
    return out


def nearest_city(lat, lon, max_km=35):
    from .corridor import haversine_km
    best, dist = None, max_km
    seen = set()
    for name, (a, b) in CITIES.items():
        if (a, b) in seen:
            continue
        seen.add((a, b))
        d = haversine_km((lat, lon), (a, b))
        if d < dist:
            best, dist = name, d
    return _title(best) if best else None
