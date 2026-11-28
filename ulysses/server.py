"""Ulysses web service. Runs as a Sprite service on port 8080.

The Sprite's URL routes here and wakes the Sprite on each request, so this
costs nothing while nobody is using it.
"""

from __future__ import annotations

import json
import mimetypes
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, db
from .gateway import gateway

STATIC = Path(__file__).parent / "static"
STARTED = time.time()
CONN = db.connect()


class Handler(BaseHTTPRequestHandler):
    server_version = f"Ulysses/{__version__}"

    # ---- helpers ----------------------------------------------------------
    def _json(self, status: int, payload) -> None:
        body = json.dumps(payload, indent=1).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path) -> None:
        if not path.is_file():
            return self._json(404, {"error": "not found"})
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # one line per request to the service log
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # ---- routes -----------------------------------------------------------
    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route == "/health":
            return self._json(200, {
                "ok": True,
                "version": __version__,
                "uptime_s": round(time.time() - STARTED, 1),
                "events": db.count_events(CONN),
            })
        if route == "/api/status":
            try:
                connectors = gateway.status()
            except Exception as e:  # gateway unreachable (e.g. not inside a Sprite)
                return self._json(503, {"error": str(e)})
            return self._json(200, {"connectors": connectors, "keys_on_this_machine": 0})
        if route in ("/", "/index.html"):
            return self._file(STATIC / "index.html")
        if route.startswith("/static/"):
            target = (STATIC / route[len("/static/"):]).resolve()
            if STATIC.resolve() not in target.parents:
                return self._json(404, {"error": "not found"})
            return self._file(target)
        return self._json(404, {"error": "not found"})


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Ulysses {__version__} listening on :{port}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
