"""Unit tests. Run from the project folder:  python3 -m unittest discover -s backend/tests -v"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ["LOCAL_CACHE"] = str(Path(tempfile.mkdtemp()) / "snap.json")
os.environ.pop("TABLE_NAME", None)

from roadrisk import blackspots, corridor, places, risk, sources, trip  # noqa: E402
import api  # noqa: E402


class Hazards(unittest.TestCase):
    def test_fog_monotonic(self):
        vals = [risk.fog_from_visibility(v) for v in (30, 100, 300, 800, 3000, 20000)]
        self.assertEqual(vals, sorted(vals, reverse=True))
        self.assertEqual(risk.fog_from_visibility(20000), 0.0)
        self.assertEqual(risk.fog_from_visibility(40), 1.0)

    def test_fog_inverse(self):
        for v in (80, 300, 900, 3000):
            self.assertAlmostEqual(risk.visibility_from_fog(risk.fog_from_visibility(v)), v, delta=v * 0.02)

    def test_physics(self):
        self.assertGreater(risk.fog_from_physics(8, 7.8, 99, 3), 0.9)   # saturated + calm
        self.assertEqual(risk.fog_from_physics(18, 8, 50, 3), 0.0)      # dry
        self.assertEqual(risk.fog_from_physics(8, 7.8, 99, 25), 0.0)    # windy

    def test_smog_bands(self):
        self.assertEqual(risk.smog_from_pm25(20), 0.0)
        self.assertEqual(risk.aqi_band(300), "Severe")
        self.assertLess(risk.smog_from_pm25(100), risk.smog_from_pm25(200))

    def test_safe_speed(self):
        self.assertLessEqual(risk.safe_speed_kmh(50), 45)
        self.assertLessEqual(risk.safe_speed_kmh(500), risk.FOG_LIMIT_KMH)
        self.assertEqual(risk.safe_speed_kmh(10000), risk.ROAD_LIMIT_KMH)

    def test_interp(self):
        h = {"time": [0, 3600], "visibility": [100, 300]}
        self.assertEqual(risk.interp(h, "visibility", 1800), 200)
        self.assertIsNone(risk.interp(h, "visibility", 7200))


class Fusion(unittest.TestCase):
    def setUp(self):
        self.segs = corridor.segments()
        self.spots = blackspots.all_blackspots()
        self.now = int(time.time())
        self.meta = {"weather_source": "open-meteo", "air_source": "open-meteo-cams",
                     "weather_at": self.now, "air_at": self.now}

    def _h(self, vis, pm, temp=10, dew=5, rh=70, wind=8):
        t = [self.now - 3600 + i * 3600 for i in range(30)]
        n = len(t)
        return ({"time": t, "visibility": [vis] * n, "temperature_2m": [temp] * n, "dew_point_2m": [dew] * n,
                 "relative_humidity_2m": [rh] * n, "wind_speed_10m": [wind] * n},
                {"time": t, "pm2_5": [pm] * n, "pm10": [pm * 1.6] * n})

    def test_fog_plus_blackspot_is_worst(self):
        seg_bs = next(s for s in self.segs if risk.blackspot_exposure(s, self.spots)[0] > 0.5)
        seg_no = next(s for s in self.segs if risk.blackspot_exposure(s, self.spots)[0] == 0)
        w, a = self._h(60, 300)
        r1 = risk.assess_segment(seg_bs, w, a, self.now, self.spots, self.meta, self.now)
        r2 = risk.assess_segment(seg_no, w, a, self.now, self.spots, self.meta, self.now)
        self.assertEqual(r1["risk"]["level"], "severe")
        self.assertGreater(r1["risk"]["score"], r2["risk"]["score"])
        cw, ca = self._h(15000, 25)
        r3 = risk.assess_segment(seg_bs, cw, ca, self.now, self.spots, self.meta, self.now)
        self.assertEqual(r3["risk"]["level"], "low")

    def test_physics_raises_missed_fog_and_lowers_confidence(self):
        seg = self.segs[0]
        w, a = self._h(8000, 80, temp=7, dew=6.9, rh=99, wind=2)   # model says clear, air saturated
        r = risk.assess_segment(seg, w, a, self.now, self.spots, self.meta, self.now)
        self.assertGreater(r["scores"]["fog"], 0.6)
        self.assertLess(r["inputs"]["effective_visibility_m"], 500)
        self.assertTrue(any("disagree" in x for x in r["confidence"]["reasons"]))

    def test_confidence_drops_with_lead_and_age(self):
        seg = self.segs[0]
        w, a = self._h(150, 200)
        fresh = risk.assess_segment(seg, w, a, self.now, self.spots, self.meta, self.now)
        old_meta = dict(self.meta, weather_at=self.now - 5 * 3600, air_at=self.now - 10 * 3600)
        old = risk.assess_segment(seg, w, a, self.now + 12 * 3600, self.spots, old_meta, self.now)
        self.assertLess(old["confidence"]["value"], fresh["confidence"]["value"])


class SourcesAndApi(unittest.TestCase):
    def test_parses_open_meteo_list(self):
        fake = [{"hourly": {"time": [1], "visibility": [100]}}, {"hourly": {"time": [1], "visibility": [200]}}]
        with mock.patch.object(sources, "_get", return_value=fake):
            out = sources.fetch_weather([(1, 2), (3, 4)])
        self.assertEqual(out[1]["visibility"], [200])

    def test_route_demo(self):
        r = api.handler({"rawPath": "/api/route", "queryStringParameters": {"scenario": "demo"},
                         "requestContext": {"http": {"method": "GET"}}}, None)
        self.assertEqual(r["statusCode"], 200)
        body = json.loads(r["body"])
        self.assertEqual(len(body["segments"]), corridor.SEGMENT_COUNT)
        self.assertEqual(body["data"]["mode"], "demo")

    def test_route_live_falls_back_when_offline(self):
        with mock.patch.object(sources, "_get", side_effect=OSError("offline")):
            r = api.handler({"rawPath": "/api/route", "queryStringParameters": {},
                             "requestContext": {"http": {"method": "GET"}}}, None)
        body = json.loads(r["body"])
        self.assertEqual(r["statusCode"], 200)
        self.assertEqual(body["data"]["mode"], "demo")

    def test_route_live_with_mocked_feeds(self):
        now = int(time.time())
        t = [now - 3600 + i * 3600 for i in range(38)]

        def fake_get(url, params):
            n = len(params["latitude"].split(","))
            if "air-quality" in url:
                return [{"hourly": {"time": t, "pm2_5": [180] * len(t), "pm10": [250] * len(t)}} for _ in range(n)]
            return [{"hourly": {"time": t, "visibility": [400] * len(t), "temperature_2m": [9] * len(t),
                                "dew_point_2m": [8] * len(t), "relative_humidity_2m": [93] * len(t),
                                "wind_speed_10m": [4] * len(t)}} for _ in range(n)]
        if os.path.exists(os.environ["LOCAL_CACHE"]):
            os.remove(os.environ["LOCAL_CACHE"])
        with mock.patch.object(sources, "_get", side_effect=fake_get):
            r = api.handler({"rawPath": "/api/route", "queryStringParameters": {"direction": "agra_to_delhi"},
                             "requestContext": {"http": {"method": "GET"}}}, None)
        body = json.loads(r["body"])
        self.assertEqual(body["data"]["mode"], "live")
        self.assertEqual(body["segments"][0]["id"], "S10")  # Agra end first
        self.assertTrue(body["alerts"])

    def test_static_and_traversal(self):
        ok = api.handler({"rawPath": "/", "requestContext": {"http": {"method": "GET"}}}, None)
        self.assertEqual(ok["statusCode"], 200)
        bad = api.handler({"rawPath": "/../api.py", "requestContext": {"http": {"method": "GET"}}}, None)
        self.assertEqual(bad["statusCode"], 404)


class _FakeResp:
    def __init__(self, obj):
        self.body = json.dumps(obj).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _osrm_payload():
    # Two routes Greater Noida -> Agra in OSRM's documented shape ([lon, lat] pairs).
    straight = [[77.504 + (78.008 - 77.504) * i / 30, 28.474 + (27.177 - 28.474) * i / 30] for i in range(31)]
    via = [[p[0] + 0.15 * (1 - abs(15 - i) / 15), p[1]] for i, p in enumerate(straight)]
    return {"code": "Ok", "routes": [
        {"geometry": {"type": "LineString", "coordinates": straight}, "distance": 180000, "duration": 9000,
         "legs": [{"summary": "Yamuna Expressway"}]},
        {"geometry": {"type": "LineString", "coordinates": via}, "distance": 205000, "duration": 11400,
         "legs": [{"summary": "NH 19"}]},
    ]}


class AnyRoute(unittest.TestCase):
    def setUp(self):
        trip._route_cache.clear()
        trip._wx_cache.clear()
        places._cache.clear()

    def test_geocode_builtin_and_coords(self):
        self.assertEqual(places.geocode("  jaipur ")["lat"], 26.9124)
        self.assertEqual(places.geocode("28.5, 77.3")["source"], "coordinates")
        with self.assertRaises(ValueError):
            places.geocode("")

    def test_geocode_nominatim(self):
        fake = [{"lat": "27.98", "lon": "77.63", "name": "Tappal", "display_name": "Tappal, Aligarh, UP, India"}]
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(fake)):
            g = places.geocode("Tappal town")
        self.assertEqual((g["name"], g["lat"]), ("Tappal", 27.98))

    def test_trip_with_osrm_routes(self):
        now = int(time.time())
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(_osrm_payload())):
            out = trip.plan_trip(places.geocode("Greater Noida"), places.geocode("Agra"), now, "demo", now)
        self.assertEqual(out["data"]["routing"], "osrm")
        self.assertEqual(len(out["routes"]), 2)
        labels = {r["label"] for r in out["routes"]}
        self.assertEqual(labels, {"Yamuna Expressway", "NH 19"})
        self.assertEqual(sum("safest" in r["tags"] for r in out["routes"]), 1)
        fast = [r for r in out["routes"] if "fastest" in r["tags"]][0]
        self.assertEqual(fast["label"], "Yamuna Expressway")
        r0 = out["routes"][0]
        self.assertAlmostEqual(r0["segments"][-1]["to_km"], r0["distance_km"], delta=0.2)
        self.assertTrue(all(s["eta"] >= now for s in r0["segments"]))

    def test_trip_falls_back_when_routing_down(self):
        now = int(time.time())
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")), \
                mock.patch.object(sources, "_get", side_effect=OSError("offline")):
            out = trip.plan_trip(places.geocode("Delhi"), places.geocode("Jaipur"), now, "live", now)
        self.assertEqual(out["data"]["routing"], "approximate")
        self.assertEqual(out["data"]["mode"], "demo")
        self.assertIn("no blackspots", out["data"]["blackspot_note"])

    def test_blackspots_near_route(self):
        spots = blackspots.all_blackspots()
        on = [[28.20, 77.560], [28.12, 77.578]]       # passes the Jewar toll point
        off = [[26.9, 75.7], [26.95, 75.8]]           # Jaipur, nowhere near
        self.assertGreater(trip.stretch_blackspots(on, spots)[0], 0)
        self.assertEqual(trip.stretch_blackspots(off, spots)[0], 0)

    def test_blackspots_follow_the_nearest_real_road(self):
        # Real road geometry can sit a few km from the hand-placed points. Route A runs ~3.5 km
        # east of the corridor (like the real expressway might); route B is a parallel highway
        # ~15 km west. A must get the blackspots, B must not, and each spot counts once.
        spots = blackspots.all_blackspots()
        line = [(lat, lon + 0.036) for lat, lon, _ in corridor.WAYPOINTS]
        far = [(lat, lon - 0.15) for lat, lon, _ in corridor.WAYPOINTS[1:-1]]
        ra = {"pts": line, "km": 170.0, "minutes": 120.0, "label": "A"}
        rb = {"pts": far, "km": 160.0, "minutes": 130.0, "label": "B"}
        per_route = [("A", ra, trip.split(ra, "A")), ("B", rb, trip.split(rb, "B"))]
        bh = trip.assign_blackspots(per_route, spots)
        a_hits = [b["id"] for s in per_route[0][2] for b in bh[s["id"]][1]]
        b_hits = [b["id"] for s in per_route[1][2] for b in bh[s["id"]][1]]
        self.assertGreaterEqual(len(a_hits), 5)
        self.assertEqual(len(a_hits), len(set(a_hits)))
        self.assertEqual(b_hits, [])

    def test_demo_fog_is_same_place_same_value(self):
        from roadrisk import sample
        w1, _ = sample.build(2, start=1_800_000_000, points=[(28.1, 77.6), (27.5, 77.8)])
        w2, _ = sample.build(1, start=1_800_000_000, points=[(27.5, 77.8)])
        self.assertEqual(w1[1]["visibility"], w2[0]["visibility"])

    def test_api_trip_errors(self):
        r = api.handler({"rawPath": "/api/trip", "queryStringParameters": {"from": "Delhi", "to": "New Delhi"},
                         "requestContext": {"http": {"method": "GET"}}}, None)
        self.assertEqual(r["statusCode"], 400)


if __name__ == "__main__":
    unittest.main()
