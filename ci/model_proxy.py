#!/usr/bin/env python3
"""Model-name rewriting proxy for local PLE dev runs.

eval/run.py asks the proxy for the declared model name
(``claude-opus-5-5``, and ``claude-opus-5-5-judge`` for the judge).
The Verdent router does not serve those names, so this proxy rewrites
the ``model`` field to a model the router does serve and forwards the
request, swapping the local dummy key for the real upstream key.

Runs inside the GitHub Actions runner on localhost; the upstream key
only ever comes from the MODEL_API_KEY secret via the environment.

Env:
  UPSTREAM_BASE_URL  e.g. https://api-router.verdent.ai/v1
  MODEL_API_KEY      upstream key (secret)
  MODEL_MAP          comma list of from=to pairs
                     (default claude-opus-5-5=gpt-6.3-astra,
                      claude-opus-5-5-judge=gpt-6.3-astra)
  PROXY_PORT         listen port (default 4000)
"""
import json
import os
import sys
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = os.environ.get("UPSTREAM_BASE_URL", "https://api-router.verdent.ai/v1").rstrip("/")
UPSTREAM_KEY = os.environ.get("MODEL_API_KEY", "")
PORT = int(os.environ.get("PROXY_PORT", "4000"))
MODEL_MAP = {}
for pair in os.environ.get(
    "MODEL_MAP",
    "claude-opus-5-5=gpt-6.3-astra,claude-opus-5-5-judge=gpt-6.3-astra",
).split(","):
    if "=" in pair:
        src, dst = pair.split("=", 1)
        MODEL_MAP[src.strip()] = dst.strip()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep logs, never headers/body
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _forward(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        if body and self.headers.get("Content-Type", "").startswith("application/json"):
            try:
                payload = json.loads(body)
                model = payload.get("model")
                if model in MODEL_MAP:
                    payload["model"] = MODEL_MAP[model]
                    body = json.dumps(payload).encode()
            except (ValueError, AttributeError):
                pass
        # self.path is like /v1/chat/completions; UPSTREAM already ends /v1
        path = self.path
        if path.startswith("/v1/"):
            path = path[3:]
        req = urllib.request.Request(UPSTREAM + path, data=body, method=method)
        req.add_header("Authorization", "Bearer " + UPSTREAM_KEY)
        if body:
            req.add_header("Content-Type", self.headers.get("Content-Type", "application/json"))
        try:
            with urllib.request.urlopen(req, timeout=3600) as resp:
                self._relay(resp.status, resp.headers, resp)
        except urllib.error.HTTPError as e:
            self._relay(e.code, e.headers, e)
        except Exception as e:  # upstream unreachable etc.
            msg = json.dumps({"error": {"message": f"proxy upstream error: {e}"}}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

    def _relay(self, status, headers, stream):
        self.send_response(status)
        for name in ("Content-Type", "Cache-Control"):
            if headers.get(name):
                self.send_header(name, headers[name])
        # chunked streaming so SSE responses pass through live
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
            self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()

    def do_GET(self):
        self._forward("GET")

    def do_POST(self):
        self._forward("POST")


if __name__ == "__main__":
    if not UPSTREAM_KEY:
        sys.exit("MODEL_API_KEY env is required")
    print(f"model proxy on 0.0.0.0:{PORT} -> {UPSTREAM}, map={MODEL_MAP}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
