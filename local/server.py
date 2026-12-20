"""Run FogSafe on your own computer with nothing but Python 3.9+.

    python3 local/server.py            # then open http://localhost:8000
    python3 local/server.py --port 9000

It calls the SAME Lambda handler code that runs on AWS, wrapped in a tiny web
server that pretends to be API Gateway. Data is cached in backend/.cache/
instead of DynamoDB.
"""
import argparse
import base64
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

SRC = Path(__file__).resolve().parents[1] / "backend" / "src"
sys.path.insert(0, str(SRC))
os.environ.setdefault("ALLOW_REFRESH", "true")

import api  # noqa: E402  (the Lambda handler)


class Handler(BaseHTTPRequestHandler):
    def _run(self, method):
        parts = urlsplit(self.path)
        event = {
            "rawPath": parts.path,
            "queryStringParameters": dict(parse_qsl(parts.query)) or None,
            "requestContext": {"http": {"method": method}},
        }
        resp = api.handler(event, None)
        body = (base64.b64decode(resp["body"]) if resp.get("isBase64Encoded")
                else resp["body"].encode("utf-8"))
        self.send_response(resp["statusCode"])
        for k, v in resp.get("headers", {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._run("GET")

    def do_POST(self):
        self._run("POST")

    def log_message(self, fmt, *args):
        sys.stderr.write("  " + (fmt % args) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    print(f"FogSafe running at http://localhost:{args.port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
