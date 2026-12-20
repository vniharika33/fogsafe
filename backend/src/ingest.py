"""Lambda: runs on an EventBridge schedule (every 30 minutes).

Pulls fresh weather + air quality for every stretch of the route and stores the
snapshot in DynamoDB, so driver requests are fast and don't hit the APIs each time.
"""
import json

from roadrisk import pipeline, store


def handler(event, context):
    snap = pipeline.build_snapshot()
    mode = pipeline.data_mode(snap["meta"])
    if mode == "demo":
        # Both feeds failed: keep the last good snapshot instead of overwriting it.
        print(json.dumps({"ingest": "skipped", "errors": snap["meta"]["errors"]}))
        return {"saved": False, "mode": mode, "errors": snap["meta"]["errors"]}
    store.save(snap)
    print(json.dumps({"ingest": "saved", "mode": mode, "errors": snap["meta"]["errors"]}))
    return {"saved": True, "mode": mode, "errors": snap["meta"]["errors"]}
