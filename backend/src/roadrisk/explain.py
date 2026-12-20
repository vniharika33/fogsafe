"""Plain-language warning for each risky stretch.

Always produces a rule-based message. If ENABLE_BEDROCK=true, it also asks an
Amazon Bedrock model to rewrite the warnings for drivers, and silently keeps the
rule-based text if Bedrock is off, not enabled in the account, or fails.
"""
import json
import os
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def _clock(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%I:%M %p").lstrip("0")


def rule_message(r):
    i, s = r["inputs"], r["scores"]
    parts = []
    vis = i.get("effective_visibility_m")
    if s["fog"] >= 0.5 and vis is not None:
        parts.append(f"dense fog, visibility about {vis} m")
    elif s["fog"] >= 0.25 and vis is not None:
        parts.append(f"patchy fog, visibility about {vis} m")
    if s.get("smog") is not None and s["smog"] >= 0.4:
        parts.append(f"{i['aqi_band'].lower()} air (PM2.5 about {i['pm25']})")
    if r["blackspots"]:
        n = r["blackspots"][0]["name"]
        parts.append("a known crash-prone spot (" + n[0].lower() + n[1:] + ")")
    what = ", ".join(parts) if parts else "no major hazard expected"
    lvl = r["risk"]["level"]
    msg = f"{r['name'][0].upper() + r['name'][1:]} at about {_clock(r['eta'])}: {what}."
    if lvl in ("high", "severe"):
        msg += (f" Slow to {r['safe_speed_kmh']} km/h, use low beams and fog lights, "
                "keep a 4-second gap and don't overtake.")
    elif lvl == "moderate":
        if s["fog"] >= 0.25:
            msg += f" Keep to {r['safe_speed_kmh']} km/h or less, use low beams and leave extra gap."
        else:
            msg += " Smog can cut visibility suddenly: use low beams, keep a 3-second gap and keep windows shut."
    return msg


def add_explanations(results):
    for r in results:
        r["advice"] = rule_message(r)
        r["advice_source"] = "rules"
    if os.environ.get("ENABLE_BEDROCK", "false").lower() == "true":
        try:
            _bedrock_rewrite(results)
        except Exception as exc:  # never break the app because of the LLM
            print(json.dumps({"bedrock_error": str(exc)}))
    return results


def _bedrock_rewrite(results):
    import boto3  # available in the Lambda runtime

    risky = [r for r in results if r["risk"]["level"] in ("moderate", "high", "severe")]
    if not risky:
        return
    model = os.environ.get("BEDROCK_MODEL_ID", "apac.amazon.nova-micro-v1:0")
    facts = [{"id": r["id"], "facts": r["advice"], "level": r["risk"]["level"]} for r in risky]
    prompt = (
        "You write short road-safety warnings for drivers on an Indian expressway in winter. "
        "For each item, rewrite the facts as one calm, clear sentence of at most 30 words that a "
        "driver can hear while driving. Keep every number exactly as given. Do not add facts. "
        "Reply with JSON only: {\"ID\": \"sentence\", ...}.\n\n" + json.dumps(facts)
    )
    client = boto3.client("bedrock-runtime")
    resp = client.converse(
        modelId=model,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 600, "temperature": 0.2},
    )
    text = resp["output"]["message"]["content"][0]["text"]
    text = text[text.find("{"): text.rfind("}") + 1]
    rewritten = json.loads(text)
    for r in risky:
        new = rewritten.get(r["id"])
        if isinstance(new, str) and 10 < len(new) < 300:
            r["advice"] = new.strip()
            r["advice_source"] = "bedrock"
