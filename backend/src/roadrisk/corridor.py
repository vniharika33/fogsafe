"""The road corridor: Yamuna Expressway, Greater Noida (Delhi side) to Agra.

The path below is an APPROXIMATE polyline through eight waypoints. Six of them were
taken from points on the real road in an OpenStreetMap (OSRM) route along the
expressway; the two "side" points in between are interpolated. It is good enough to split the road into ~16 km stretches
and to draw it on a map, but it is not survey-grade geometry. The real road is
about 165 km long; this polyline is a little shorter, so kilometre marks are
approximate too.
"""
import math

ROUTE_NAME = "Yamuna Expressway (Greater Noida - Agra)"

# (lat, lon, label) from the Delhi end to the Agra end. Approximate.
WAYPOINTS = [
    (28.4410, 77.5030, "Greater Noida (Zero Point)"),
    (28.3000, 77.5350, "Dankaur side"),
    (28.1640, 77.5690, "Jewar"),
    (27.9960, 77.6050, "Tappal"),
    (27.7800, 77.6800, "Nohjheel side"),
    (27.5580, 77.7490, "Mathura interchange"),
    (27.3970, 77.8080, "Baldeo side"),
    (27.2400, 78.0480, "Agra end"),
]

SEGMENT_COUNT = 10
DIRECTIONS = {"delhi_to_agra": "Greater Noida to Agra", "agra_to_delhi": "Agra to Greater Noida"}


def haversine_km(a, b):
    r = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    d = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(d))


def _cumulative():
    cum = [0.0]
    for i in range(1, len(WAYPOINTS)):
        cum.append(cum[-1] + haversine_km(WAYPOINTS[i - 1], WAYPOINTS[i]))
    return cum


_CUM = _cumulative()
LENGTH_KM = _CUM[-1]


def point_at_km(km):
    """Interpolated (lat, lon) at a distance along the route (Delhi end = 0)."""
    km = max(0.0, min(LENGTH_KM, km))
    for i in range(1, len(_CUM)):
        if km <= _CUM[i]:
            span = _CUM[i] - _CUM[i - 1] or 1e-9
            t = (km - _CUM[i - 1]) / span
            a, b = WAYPOINTS[i - 1], WAYPOINTS[i]
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return WAYPOINTS[-1][:2]


def km_of_point(lat, lon):
    """Project a point onto the polyline; returns (km_along, distance_off_route_km)."""
    best = (0.0, float("inf"))
    for i in range(1, len(WAYPOINTS)):
        a, b = WAYPOINTS[i - 1], WAYPOINTS[i]
        # local flat projection is fine at this scale
        kx = 111.32 * math.cos(math.radians((a[0] + b[0]) / 2))
        ky = 110.57
        ax, ay = a[1] * kx, a[0] * ky
        bx, by = b[1] * kx, b[0] * ky
        px, py = lon * kx, lat * ky
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy or 1e-9
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
        cx, cy = ax + t * dx, ay + t * dy
        off = math.hypot(px - cx, py - cy)
        if off < best[1]:
            best = (_CUM[i - 1] + t * (_CUM[i] - _CUM[i - 1]), off)
    return best


def _nearest_label(km):
    best = min(range(len(WAYPOINTS)), key=lambda i: abs(_CUM[i] - km))
    return WAYPOINTS[best][2]


def segments():
    """Split the route into equal stretches. Each has a midpoint used for weather."""
    out = []
    step = LENGTH_KM / SEGMENT_COUNT
    for i in range(SEGMENT_COUNT):
        s, e = i * step, (i + 1) * step
        n = 6
        path = [point_at_km(s + (e - s) * j / n) for j in range(n + 1)]
        mid = point_at_km((s + e) / 2)
        out.append({
            "id": f"S{i + 1:02d}",
            "name": f"near {_nearest_label((s + e) / 2)}",
            "start_km": round(s, 1),
            "end_km": round(e, 1),
            "mid": [round(mid[0], 4), round(mid[1], 4)],
            "path": [[round(p[0], 5), round(p[1], 5)] for p in path],
        })
    return out
