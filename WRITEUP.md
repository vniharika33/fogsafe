# FogSafe: know where the fog, smog and crash spots meet before you drive

## The problem

Every December and January, dense fog and smog settle over North India's expressways.
Visibility can drop below 50 metres in minutes, and on high-speed roads like the
Yamuna Expressway that means multi-vehicle pile-ups. Uttar Pradesh lowers the expressway's
speed limit to 75 km/h in fog season because of them.

A driver leaving Greater Noida for Agra at 5 AM has no single place to ask: *where on my
route, and at what time, will it be dangerous, and how sure is that?* A weather app shows
fog for a city. An air-quality app shows smog for a city. Nobody tells you that the stretch
you'll reach at 5:40 AM is in thick fog, under severe smog, next to a known crash spot.

## What FogSafe does

Type any two places in India and a departure time. FogSafe:

1. Gets up to 3 real driving routes and splits each into stretches, working out when you'll
   reach each one.
2. Reads fog and smog forecasts **for that stretch at that time**.
3. Combines them with known accident blackspots into a **0-100 risk score**.
4. Shows **how confident** it is, and why.
5. Gives a **safe speed** for the visibility, based on stopping distance.
6. Suggests a **safer time to leave** (for example: "leaving at 11 PM instead brings the route
   down to moderate risk").
7. **Recommends the safest route**, and tags the fastest one so you can see the trade-off.
8. In drive mode, **speaks a warning 3 km before** each high-risk zone.

There's also a curated deep-dive on the Yamuna Expressway, one of India's worst winter-fog
roads, with hand-placed accident blackspots.

## How it works (the interesting part)

Three inputs update at very different speeds: weather every hour, air quality on a slower
model cycle, blackspots once a year at most. FogSafe fuses them carefully:

- **Time alignment.** Each feed is read at the driver's ETA for each stretch, interpolated
  between hourly steps, so the same road gives different answers at 5 AM and at noon.
- **Two fog signals.** Weather models are weak at shallow ground fog, so fog is scored from the
  visibility forecast *and* from near-surface physics (temperature near dew point, humidity near
  100%, light wind). When physics says fog but the forecast doesn't, the fog score goes up and
  confidence goes down, with the reason shown.
- **Smog-fog interaction.** Smog alone reduces visibility less than fog, but the two together
  are denser and last longer, so the fusion adds an interaction term.
- **Blackspots** amplify the weather hazard instead of simply adding to it: fog near a toll
  plaza is worse than fog on an empty stretch.
- **Honest confidence.** Each input has a reliability (model skill, data age, agreement between
  fog signals, approximate blackspot positions). These are weighted by how much each input is
  driving that stretch's score, then reduced for how far ahead the forecast is.
- **Safe speed** comes from the stopping-distance equation `v·t + v²/(2a) = visibility`.

## Built on AWS

- **Amazon EventBridge** runs a **Lambda** every 30 minutes that pulls fog and smog data for all
  10 stretches in one batched request per feed.
- **Amazon DynamoDB** stores the latest snapshot, so a driver's request never waits on the
  data providers.
- **Amazon API Gateway** (HTTP API) and a second **Lambda** get alternative routes from
  OpenStreetMap's OSRM router, fetch fog and smog for every stretch of every route in one
  batched call per feed, run the fusion and serve the web app.
- **Amazon Bedrock** (optional) rewrites each warning as one calm sentence a driver can hear.
  The app never depends on it.
- The whole stack is one **AWS SAM** template that deploys with `sam deploy`. The demo runs on
  the AWS Lambda runtime locally through the AWS SAM CLI.

## Data and honesty

- Weather and air quality are **live** from Open-Meteo (free, no key): visibility, temperature,
  dew point, humidity, wind, and CAMS PM2.5.
- Routes come from the free OSRM router and place search from a built-in city list or
  OpenStreetMap Nominatim. If routing is down, the app shows labelled approximate lines.
- **Blackspots cover only a hand-placed set on the Yamuna Expressway.** India has no free,
  nationwide blackspot map with coordinates, and the government's list (data.gov.in) gives
  names only. On other routes the score uses fog and smog alone, and the app says so.
  Official coordinates can be dropped into one list without changing anything else.
- A clearly labelled **demo scenario** shows a typical foggy December night on demand, and the
  app falls back to it if the live feeds are down.

## Challenges

- Getting fog right: model visibility alone misses ground fog, which led to the second,
  physics-based fog signal and the agreement-based confidence.
- Making confidence mean something rather than being a decorative number.
- Keeping the backend dependency-free (standard-library Python) so the Lambdas deploy with no
  build step.

## Tools and credits

- **AI coding tool:** Claude (by Anthropic) was used to help write the code, tests and docs.
- **Map:** Leaflet (BSD-2 licence, bundled) with map tiles and data © OpenStreetMap
  contributors (ODbL).
- **Weather and air quality:** Open-Meteo (CC BY 4.0), including CAMS air-quality data.
- **Routing and place search:** the public OSRM demo server and OpenStreetMap Nominatim, both
  using OpenStreetMap data and kept within their usage limits (results cached, Nominatim at
  most 1 request per second).

## What's next

- Official blackspot coordinates and live crash reports.
- Re-routing during the drive when conditions change.
- Push notifications and Android Auto voice alerts.
- Learning fog-prone stretches from past visibility observations.
