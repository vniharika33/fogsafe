"""Accident blackspots on the corridor.

IMPORTANT - READ BEFORE THE DEMO
The Government of India publishes a state-wise list of top accident blackspots
(data.gov.in, "States-wise List of Top Ten Black Spots 2016-2018"), but it gives
place NAMES, not map coordinates, and news reports about Yamuna Expressway
crashes name areas (Jewar, Tappal, Mathura, Agra end) rather than exact points.

So the points below are HAND-PLACED and ILLUSTRATIVE: each was put on the real
expressway line (a point taken from an OpenStreetMap route) near an area that public reporting associates with winter fog
pile-ups, with a severity we chose (1 = watch, 3 = known pile-up area).
They are NOT official blackspot coordinates. To use official data, replace this
list with coordinates from the UP PWD / YEIDA / MoRTH blackspot register; nothing
else in the code needs to change.
"""
from . import corridor

DATA_NOTE = (
    "Blackspot locations are hand-placed and illustrative, near areas named in public "
    "reporting on winter fog crashes. They are not official coordinates."
)

# (id, name, lat, lon, severity 1-3, why it is on the list)
_RAW = [
    ("B1", "Near Zero Point / Pari Chowk approach", 28.4410, 77.5030, 1,
     "Busy merge where expressway and city traffic meet."),
    ("B2", "Near Jewar", 28.1640, 77.5690, 3,
     "Area named in winter fog pile-up reports; toll queues mean sudden braking."),
    ("B3", "Near Tappal interchange", 27.9960, 77.6050, 2,
     "Interchange in open farmland where fog settles."),
    ("B4", "Near Mathura interchange", 27.5580, 77.7490, 3,
     "Area named in reports of multi-vehicle fog crashes."),
    ("B5", "Near Baldeo side", 27.3970, 77.8080, 2,
     "Low-lying stretch near water bodies and canals; dense ground fog."),
    ("B6", "Agra end approach", 27.2400, 78.0480, 1,
     "Traffic merge near the Agra end."),
]


def all_blackspots():
    out = []
    for bid, name, lat, lon, sev, why in _RAW:
        km, off = corridor.km_of_point(lat, lon)
        out.append({
            "id": bid, "name": name, "lat": lat, "lon": lon, "severity": sev,
            "why": why, "km": round(km, 1), "off_route_km": round(off, 2),
            "source": "hand-placed (illustrative)",
        })
    return out
