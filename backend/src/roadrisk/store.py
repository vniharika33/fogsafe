"""Where the latest data snapshot lives.

On AWS (TABLE_NAME is set): one DynamoDB item, id="latest".
Locally (no TABLE_NAME): a JSON file, so the app runs with nothing installed.
"""
import json
import os
from pathlib import Path

_LOCAL = Path(os.environ.get("LOCAL_CACHE", Path(__file__).resolve().parents[2] / ".cache" / "snapshot.json"))


def _table():
    import boto3
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def save(snapshot):
    body = json.dumps(snapshot, separators=(",", ":"))
    if os.environ.get("TABLE_NAME"):
        _table().put_item(Item={
            "id": "latest",
            "fetched_at": int(snapshot["meta"]["created_at"]),
            "data": body,
        })
    else:
        _LOCAL.parent.mkdir(parents=True, exist_ok=True)
        _LOCAL.write_text(body)


def load():
    try:
        if os.environ.get("TABLE_NAME"):
            item = _table().get_item(Key={"id": "latest"}).get("Item")
            return json.loads(item["data"]) if item else None
        if _LOCAL.exists():
            return json.loads(_LOCAL.read_text())
    except Exception as exc:
        print(json.dumps({"store_load_error": str(exc)}))
    return None
