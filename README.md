# FogSafe: winter road-risk alerts for drivers

Every winter, dense fog and smog turn North India's expressways into crash zones. On the
Yamuna Expressway (Greater Noida to Agra), multi-vehicle pile-ups in fog are a yearly
headline, and Uttar Pradesh cuts the speed limit to 75 km/h in fog season for that reason.

A driver today has to piece the danger together from a weather app, an air-quality app and
local knowledge of which stretch is notorious. **FogSafe does that fusion for them.**

FogSafe has two modes:

- **Any route:** type any two places in India. FogSafe gets up to 3 real driving routes, scores
  every stretch of each one, and recommends the **route with the least fog, smog and blackspot
  risk** for your departure time (tagging the fastest one too, so you see the trade-off).
- **Yamuna Expressway:** a curated deep-dive on one of India's worst winter-fog roads, with
  hand-placed blackspots, both directions and a speed slider.

In both modes, FogSafe:

- splits the route into stretches and works out **when you'll reach each one**;
- reads the **fog** forecast (visibility, plus a dew-point physics cross-check) and the
  **smog** forecast (PM2.5) **for that exact time** on that stretch;
- adds known **accident blackspots**;
- gives each stretch a **risk score (0-100)** with a **confidence level** and the reasons for it;
- tells you the **safe speed** for the visibility (stopping-distance physics);
- suggests a **safer departure time**; and
- in drive mode, **speaks a warning 3 km before** each high-risk zone.

## Architecture

```mermaid
flowchart LR
  EB[Amazon EventBridge<br/>every 30 min] --> IN[AWS Lambda<br/>ingest]
  IN -->|fog + smog for 10 stretches| OM[(Open-Meteo<br/>weather + air quality)]
  IN --> DB[(Amazon DynamoDB<br/>latest snapshot)]
  U[Driver's browser] --> GW[Amazon API Gateway<br/>HTTP API]
  GW --> API[AWS Lambda<br/>risk API + web app]
  API --> DB
  API -->|any-route mode| OSRM[(OSRM routing +<br/>Nominatim place search)]
  API -->|fog + smog for every stretch| OM
  API -. optional .-> BR[Amazon Bedrock<br/>plain-language warning]
```

| AWS service | What it does here |
|---|---|
| **EventBridge** (schedule) | Triggers a data refresh every 30 minutes |
| **Lambda** `ingest` | Pulls weather + air quality for every stretch in one batched call each, stores a snapshot |
| **DynamoDB** | Holds the latest snapshot so driver requests are fast and don't hit the data APIs |
| **API Gateway** (HTTP API) | Public HTTPS endpoint for the app and the `/api/route` JSON API |
| **Lambda** `api` | Gets alternative routes (any-route mode), runs the risk fusion for each route and time, serves the web app |
| **Bedrock** (optional) | Rewrites each warning as one calm sentence a driver can hear; the app works without it |
| **SAM** (CloudFormation) | The whole stack is one `template.yaml`, deployed with `sam deploy` |

## The hard part: fusing three feeds that update at different speeds

| Input | Updates | How it's used |
|---|---|---|
| Visibility, temperature, dew point, humidity, wind | hourly model steps | Fog hazard |
| PM2.5 (CAMS model) | hourly steps, refreshed less often | Smog hazard, India AQI bands |
| Blackspots | static (yearly at most) | Exposure multiplier |

1. **Time alignment.** For each stretch we compute the driver's ETA and read every feed *at
   that time* by interpolating between hourly steps. Leaving at 5 AM and leaving at noon give
   different answers for the same road.
2. **Two independent fog signals.** Weather models are weakest at shallow ground fog. So we
   score fog from the visibility forecast *and* from near-surface physics (temperature close to
   dew point, humidity near 100%, light wind). If physics says fog but the forecast says clear,
   we raise the fog score and **lower the confidence**, and we say why.
3. **Fusion.** `visibility_hazard = max(fog, 0.6·smog) + 0.3·fog·smog` (smog-fog is denser than
   either), then `risk = 100 · (0.12·blackspot + 0.88·visibility_hazard·(0.7 + 0.3·blackspot))`.
   Levels: low < 25 ≤ moderate < 50 ≤ high < 75 ≤ severe.
4. **Honest confidence.** Each input gets a reliability (model skill × data freshness, with fog
   also scaled by how well the two fog signals agree; blackspots are fixed at 0.7 because their
   positions are approximate). These are **weighted by how much each input drives this
   stretch's score**, then reduced for forecast lead time. The app shows the number and the
   top reasons, e.g. *"forecast is 9 h ahead; visibility forecast and dew point disagree"*.
5. **Safe speed.** The fastest speed at which you can stop within what you can see:
   `v·t + v²/(2a) = visibility` with t = 2.5 s and a = 3 m/s², capped at the 75 km/h fog limit.

All of this is in [`backend/src/roadrisk/risk.py`](backend/src/roadrisk/risk.py), with tests
in [`backend/tests/test_risk.py`](backend/tests/test_risk.py).

## Data, and what is real

- **Weather and air quality are live** from [Open-Meteo](https://open-meteo.com/) (free for
  non-commercial use, no API key): the Forecast API and the Air Quality API. In any-route mode,
  all stretches of all routes go in **one** weather call and **one** air-quality call.
- **Routes** come from the public [OSRM](https://project-osrm.org/) server (OpenStreetMap data,
  free, no key, meant for light use, so results are cached). **Place names** are matched
  against a built-in list of ~45 Indian cities first, then OpenStreetMap
  [Nominatim](https://nominatim.org/) (max 1 request per second, cached). You can also type
  coordinates like `28.47, 77.50`. If routing can't be reached, the app draws clearly labelled
  approximate lines instead of real roads.
- **Blackspots only cover a hand-placed set on the Yamuna Expressway.** India has no free,
  nationwide blackspot map with coordinates, so on other routes the score uses fog and smog
  only, and the app says so.
- **Blackspot locations are hand-placed and illustrative.** The government's state-wise
  blackspot list on data.gov.in gives place names, not coordinates, so six points were placed
  by hand near areas that public reporting links to winter fog crashes. They're labelled as
  such in the app. Swapping in official coordinates means editing one list in
  `backend/src/roadrisk/blackspots.py`.
- **The road line is approximate**, drawn through eight waypoints.
- **Demo scenario.** A built-in, clearly labelled *"Foggy-night demo"* mode uses synthetic data
  shaped like a December fog night, so the app can be shown even when the real sky is clear.
  The app also falls back to it automatically if the live feeds can't be reached.

## Run it

- **On your computer, in 1 minute:** `python3 local/server.py`, then open http://localhost:8000
- **On AWS:** see [SETUP.md](SETUP.md) (written for someone who has never used AWS).
- **Tests:** `python3 -m unittest discover -s backend/tests -v`

## API

`GET /api/trip?from=Delhi&to=Jaipur&depart=<unix seconds>&scenario=live|demo`
Up to 3 routes, safest first, each with its stretches, summary, alerts and safest departure time.

`GET /api/route?direction=delhi_to_agra|agra_to_delhi&depart=<unix seconds>&speed=90&scenario=live|demo`
The Yamuna Expressway deep-dive.

Every stretch comes back in travel order with ETA, inputs, hazard scores, risk, confidence and
reasons, safe speed and advice.

## Project layout

```
template.yaml          AWS SAM: EventBridge, 2 Lambdas, DynamoDB, HTTP API, optional Bedrock
samconfig.toml         deploy settings (stack "fogsafe", region ap-south-1 Mumbai)
backend/src/
  api.py               Lambda: risk API + serves the web app
  ingest.py            Lambda: scheduled data refresh
  roadrisk/            fusion + confidence (risk.py), any-route mode (trip.py, places.py),
                       expressway corridor, data sources, demo data, explanations
  web/                 the map app (HTML/CSS/JS + Leaflet, no build step)
backend/tests/         unit tests (standard library only)
local/server.py        run everything locally with plain Python
```

A planning aid, not a guarantee: always drive to the conditions you can see.

## Credits

| What | Used for | Licence or terms |
|---|---|---|
| [Leaflet](https://leafletjs.com/) 1.9.4 | the map (bundled in `backend/src/web/vendor/leaflet`) | BSD-2, licence file included |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | map tiles, roads, places | data © OpenStreetMap contributors, ODbL |
| [Open-Meteo](https://open-meteo.com/) | visibility, weather, PM2.5 and PM10 forecasts | CC BY 4.0 (air quality includes CAMS data) |
| [OSRM](https://project-osrm.org/) | alternative driving routes (public demo server) | its usage policy; results cached 6 h |
| [Nominatim](https://nominatim.org/) | place search | its usage policy; at most 1 request per second, cached |

**AI coding tool:** Claude (by Anthropic) was used to help write the code, tests and docs.

All other code in this repository was written for this hackathon, starting on 17 December 2026.
