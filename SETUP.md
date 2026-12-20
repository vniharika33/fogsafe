# FogSafe setup guide (no AWS experience needed)

There are three ways to run FogSafe. Do **Part A** first (1 minute) so you know the app works.
Then do **Part B** to put it on AWS. If AWS gets stuck, **Part C** runs it with AWS's own
tools on your computer, which the hackathon rules also accept.

> Your AWS password, access keys and card details are yours alone. Never paste them into a
> chat, a file in this project, or a screenshot. Nothing in this guide needs you to share them.

---

## Part A: see it running on your computer (1 minute)

You only need **Python 3.9 or newer**.

- **Windows:** install from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"**
  on the first screen. In the steps below, type `python` instead of `python3`.
- **Mac:** open Terminal and type `python3 --version`. If it asks to install developer tools, say yes.

1. Unzip `winter-hacks-road-risk.zip` somewhere easy, like your Desktop.
2. Open a terminal **in that folder**:
   - Windows: open the folder in File Explorer, click the address bar, type `cmd`, press Enter.
   - Mac: right-click the folder → **New Terminal at Folder**.
3. Run:
   ```
   python3 local/server.py
   ```
4. Open **http://localhost:8000** in Chrome.
5. The **Any route** tab opens with Greater Noida → Agra. Click **Foggy-night demo**, then
   **▶ Simulate the drive**. You should see the car move and hear the warnings. Try other
   places too, like Delhi → Jaipur. The **Yamuna Expressway** tab has the detailed one-road view.
   Press `Ctrl + C` in the terminal to stop the server.

"Live data" uses real forecasts from the internet. If the forecast is clear today the route will
look mostly green, which is correct. The demo scenario is there for showing fog on demand.

Optional, to show judges the code is tested:
```
python3 -m unittest discover -s backend/tests -v
```

---

## Part B: deploy to AWS (about 20 minutes)

You'll do everything in your browser using **AWS CloudShell**, a terminal that AWS runs for you.
It already has the AWS tools installed and is already signed in as you, so you never have to
create or copy access keys.

### B1. Create your AWS account (you do this yourself)

1. Go to https://aws.amazon.com and click **Create an AWS Account**.
2. Enter your email, an account name (e.g. `fogsafe-hackathon`) and verify the email.
3. Choose a strong password.
4. Contact info: choose **Personal**, fill in your details.
5. Card details: AWS asks for a card to verify you. It may place a small temporary charge
   (often ₹2) that is refunded. If AWS offers a **Free plan** with credits, choose it.
6. Verify your phone number.
7. Support plan: choose **Basic support - Free**.
8. Wait for the "your account is ready" email (usually minutes, sometimes a few hours),
   then sign in at https://console.aws.amazon.com as the **root user** with your email.

Tip: turn on MFA for the root user (top right, your name → **Security credentials** →
**Assign MFA device**). It takes two minutes and protects your card.

### B2. Set a spending alert (2 minutes, strongly recommended)

FogSafe should cost nothing or a few rupees, but an alert protects you from surprises.

1. In the search bar at the top, type **Budgets** and open **AWS Budgets** (under Billing).
2. Click **Create budget** → **Use a template** → **Zero spend budget**.
3. Enter your email and click **Create budget**. AWS will email you if anything starts costing money.

### B3. Pick the Mumbai region

At the top right of the console there's a region name (like "N. Virginia"). Click it and choose
**Asia Pacific (Mumbai) ap-south-1**. Everything below happens in Mumbai.

### B4. Open CloudShell and upload the project

1. Click the **CloudShell** icon in the top bar (it looks like `>_`), or search "CloudShell".
   Wait about a minute for the terminal to start.
2. Click **Actions** (top right of the CloudShell window) → **Upload file** → choose
   `winter-hacks-road-risk.zip` → **Upload**.
3. In the CloudShell terminal, type these one at a time:
   ```
   unzip -o winter-hacks-road-risk.zip
   cd winter-hacks-road-risk
   sam --version
   ```
   `sam --version` should print a version number. (If it says "command not found", see
   *Problems* at the end.)

### B5. Deploy

Still in CloudShell, inside the `winter-hacks-road-risk` folder:
```
sam deploy
```
Don't run `sam build`; this project doesn't need it.

It takes 2-4 minutes. It creates: a DynamoDB table, two Lambda functions, an EventBridge
schedule and an API Gateway. At the end you'll see an **Outputs** table. Copy the **AppUrl**
value. It looks like `https://abc123xyz.execute-api.ap-south-1.amazonaws.com/`.

If you lose it, this prints the outputs again:
```
aws cloudformation describe-stacks --stack-name fogsafe --query "Stacks[0].Outputs" --output table
```

### B6. Load the first data and open the app

The scheduled refresh runs every 30 minutes. To load data right now, run:
```
aws lambda invoke --function-name "$(aws cloudformation describe-stacks --stack-name fogsafe --query "Stacks[0].Outputs[?OutputKey=='IngestFunctionName'].OutputValue" --output text)" out.json && cat out.json
```
You should see `"saved": true, "mode": "live"`.

Now open your **AppUrl** in Chrome. The badge at the top right should say **Live data**.
That link is what you put in your submission and show in your video.

### B7. (Optional) Turn on Amazon Bedrock for plain-language warnings

The app already writes warnings with rules. Bedrock rewrites them as one calm sentence each,
which is a nice extra AWS service to show. To turn it on:
```
sam deploy --parameter-overrides EnableBedrock=true
```
Then open the app in **Foggy-night demo** mode. Stretches whose wording came from Bedrock show
*"wording by Amazon Bedrock"* under them. If they don't:
- In the console, search **Bedrock** → **Model catalog** → open **Nova Micro** and request or
  enable access if it asks.
- Look at the logs: search **CloudWatch** → **Log groups** → the one ending in `ApiFunction...`,
  and look for `bedrock_error`.
- The app keeps working with rule-based wording either way, so you can skip this.

To turn it off again: `sam deploy --parameter-overrides EnableBedrock=false`.

### B8. (Optional) Host the web page on AWS Amplify

The default deploy already serves the page from API Gateway, which is enough. If you also want
an Amplify link:
1. On your computer, open `backend/src/web/config.js` and set
   `window.ROADRISK_API = "https://abc123xyz.execute-api.ap-south-1.amazonaws.com";`
   (your AppUrl, **without** the last `/`).
2. Zip the **contents** of `backend/src/web` (select all files inside it → compress), so
   `index.html` is at the top of the zip.
3. Console → search **Amplify** → **Create new app** → **Deploy without Git** → name it
   `fogsafe` → drag in the zip → **Save and deploy**. You'll get a `…amplifyapp.com` link.

### Changing something later

Edit the files on your computer, zip the folder again, upload it to CloudShell, then:
```
rm -rf winter-hacks-road-risk && unzip -o winter-hacks-road-risk.zip && cd winter-hacks-road-risk && sam deploy
```

### After the hackathon: delete everything

So nothing is left running:
```
sam delete --stack-name fogsafe --region ap-south-1
```

### What it costs

Within the free tier, about nothing: the schedule runs the ingest Lambda ~1,500 times a month,
DynamoDB stores one small item, and API Gateway charges about $1 per million requests.
Your Zero spend budget will email you if anything changes.

---

## Part C: run it with AWS tools on your computer (if the AWS account gets stuck)

The rules count AWS open-source tools run locally. This runs the **same Lambda functions in
the same AWS runtime** on your machine using the AWS SAM CLI.

1. Install **Docker Desktop**: https://www.docker.com/products/docker-desktop/ and start it.
2. Install the **AWS SAM CLI**: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html
   (Windows: download and run the `.msi`. Mac: the `.pkg` installer.)
3. In a terminal inside the project folder:
   ```
   sam local start-api --port 3000 --env-vars local/env.json
   ```
   The first run downloads the Lambda image and can take a few minutes.
4. Open **http://127.0.0.1:3000/**.
5. To run the scheduled ingest function once, the way EventBridge would:
   ```
   sam local invoke IngestFunction --env-vars local/env.json
   ```

Locally there's no DynamoDB, so the functions cache data in a temporary file instead
(`local/env.json` sets this). Everything else is the same code that runs on AWS.

In your video, say that it runs on the AWS Lambda runtime through AWS SAM CLI locally.

---

## Part D: the repo for your submission

The hackathon asks for a repository link. When you're ready, you can create a repository on
GitHub (https://github.com/new), then use **Add file → Upload files** and drag in everything
from the project folder (not the `.cache` folder if you see one). Add the writeup from
`WRITEUP.md` and your video link to the submission form.

---

## Problems?

| What you see | What to do |
|---|---|
| `python3: command not found` (Windows) | Type `python` instead, or reinstall Python with "Add to PATH" ticked |
| Page says "Couldn't reach the risk service" | The server isn't running, or (Amplify) `config.js` has the wrong URL |
| Badge says "Live feeds unreachable" | Your internet or Open-Meteo is down; the demo scenario is being shown instead |
| Badge says "approximate routes" | The free routing server couldn't be reached; wait a minute and click **Compare routes** again |
| "Couldn't find" a place | Try the city name (e.g. Jaipur), or type coordinates like `26.91, 75.79` |
| `sam: command not found` in CloudShell | Run `pip3 install --user aws-sam-cli`, then `export PATH=$PATH:~/.local/bin` and try again |
| `sam deploy` says the stack is in `ROLLBACK_COMPLETE` | Run `sam delete --stack-name fogsafe`, then `sam deploy` again |
| `sam deploy` asks questions | Make sure you ran it inside the `winter-hacks-road-risk` folder (it needs `samconfig.toml`) |
| Everything is green on Live data | That's the real forecast. Use the Foggy-night demo for the video, or try leaving at 5-7 AM |
