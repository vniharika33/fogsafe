# Demo video script (about 2 min 45 s)

**Before recording**
- Open your AWS **AppUrl** in Chrome (or http://localhost:8000 if you're running locally).
- Click **Compare routes** once before you start, so the routes are already loaded and quick.
- Turn your computer's sound on so the spoken alert is recorded.
- Have these ready in other tabs: the AWS console showing the **fogsafe** stack
  (CloudFormation → Stacks → fogsafe → Resources), and `template.yaml` open.
- Record with OBS, Loom, or the Xbox Game Bar (Windows key + G). Keep it under 3 minutes.
- Times, scores and route names in [brackets] depend on when you record: read them off the screen.

---

### 0:00-0:20 The problem (app open on the Any route tab)

> "Every winter, fog and smog turn North India's highways into crash zones. Visibility drops
> below 50 metres and we get multi-vehicle pile-ups. Map apps show you the fastest route,
> but not the safest one in fog. FogSafe does."

### 0:20-0:55 Compare routes (Any route tab, click Foggy-night demo; it jumps to 5 AM)

> "I'm driving from Greater Noida to Agra at 5 AM. This is a built-in, clearly labelled demo of
> a typical December fog night, since today's real sky may be clear."

Point at the route cards and the map.

> "FogSafe gets up to three real routes, splits each into stretches, works out when I'll reach
> each one, and reads the fog and smog forecast for that exact time. It recommends
> [route name] as the safest, and tags the fastest so I see the trade-off."

Click the other route card to show it, then click back.

### 0:55-1:20 One stretch in detail (scroll to the worst stretch)

> "Near [place], visibility is about [N] metres and the air is [severe]. The safe speed there
> is [N], not 100. Every score comes with a confidence level and the reasons, like how far
> ahead the forecast is, or whether the visibility forecast and the dew-point physics agree."

### 1:20-1:35 Safer time to leave (the bars)

> "This chart tries every departure time. Leaving at [time] instead brings the route down to
> [level] risk."

### 1:35-1:55 Drive mode (click ▶ Simulate the drive)

> "Here's the drive. Three kilometres before each risky zone, FogSafe warns me out loud."

Let the first spoken alert play fully, then press Stop.

### 1:55-2:30 How it's built on AWS (switch to the console / template)

> "Under the hood it's serverless on AWS. API Gateway calls a Lambda that gets alternative
> routes from OpenStreetMap, then fetches fog and smog for every stretch of every route in one
> batched call, and fuses them with accident blackspots into one score, using two independent
> fog signals and confidence weighted by which input drives the score. For the Yamuna
> Expressway, EventBridge refreshes the data every 30 minutes into DynamoDB. Optionally,
> Amazon Bedrock rewrites each warning in plain language. The whole stack is one SAM template,
> deployed with one command."

Show the stack's Resources list for a few seconds, then `template.yaml`.

*(If you ran it locally instead: "It runs on the AWS Lambda runtime locally through the AWS SAM
CLI, from the same SAM template.")*

### 2:30-2:45 Close (switch to Live data)

> "On live data, this is today's real forecast. Accident blackspots are hand-placed on the
> Yamuna Expressway for now, because India has no free blackspot map with coordinates, and
> official data drops straight in. FogSafe: the safest route through winter fog, before you drive."

---

**Tips**
- Speak slowly; this is about 380 words.
- If live data is all green, that's fine: say "today's forecast is clear, so every route is green."
- If the badge says "approximate routes", the free routing server was busy: wait a minute and
  click **Compare routes** again before recording.
- Don't show your AWS account ID or email on screen; crop or blur the top-right corner of the console.
