"""The public website and live demo. It runs on its own Sprite, on port 8080.

Visitors only ever reach their own rules, the example events and the demo's own
inbox. Nothing here reads anyone's private email or messages anybody.

    python3 -m ulysses.server inbox demo@agentmail.to   # use this inbox; prints its private wake-up address
    python3 -m ulysses.server                           # runs the site
"""

from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, db
from .demo import EVENTS, RULES, Demo, DemoError
from .gateway import gateway

STATIC = Path(__file__).parent / "static"
PUBLIC = {"app.css", "app.js", "landing.css", "landing.js", "docs.css", "docs.js",
          "start.css", "start.js"}  # the private setup page isn't served here
PAGES = {"/": "index.html", "/demo": "demo.html", "/demo/": "demo.html",
         "/start": "start.html", "/start/": "start.html", "/docs": "docs.html", "/docs/": "docs.html"}
MAX_BODY = 4096
MAX_SIGNAL = 1_000_000  # an AgentMail signal can include a whole email, which is ignored
MAIL_EVERY = 4  # seconds between inbox checks, however many visitors are waiting
# Daily limits that protect the free tiers: (per session, per address, everyone).
LIMITS = {"seal": (20, 40, 400), "event": (60, 120, 1500)}
SLOTS = threading.BoundedSemaphore(8)
DEMO = Demo(gateway, db.connect())
last_mail_check = 0.0
mail_gate = threading.Lock()

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; media-src 'self' blob:; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
}


def setting(key: str) -> str:
    value = db.get_meta(DEMO.conn, key)
    if value is None:
        value = secrets.token_urlsafe(32)
        db.set_meta(DEMO.conn, key, value)
    return value


def check_inbox() -> None:
    """Used while a visitor waits for their email. Everyone waiting shares one check every few seconds."""
    global last_mail_check
    with mail_gate:
        if time.time() - last_mail_check < MAIL_EVERY:
            return
        last_mail_check = time.time()
    DEMO.check_mail(signal=False)


class Handler(BaseHTTPRequestHandler):
    server_version = "Ulysses"
    timeout = 60
    new_session: str | None = None

    # ---- helpers ----------------------------------------------------------
    def end_headers(self):
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        if self.new_session:
            self.send_header("Set-Cookie", f"ulysses={self.new_session}; Path=/; Max-Age=86400; "
                                           "HttpOnly; Secure; SameSite=Strict")
        super().end_headers()

    def _bytes(self, status: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload) -> None:
        self._bytes(status, json.dumps(payload).encode(), "application/json")

    def _file(self, name: str) -> None:
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        self._bytes(200, (STATIC / name).read_bytes(), ctype, "no-cache")

    def _session(self) -> str | None:
        try:
            morsel = SimpleCookie(self.headers.get("Cookie", "")).get("ulysses")
        except CookieError:
            return None
        return morsel.value if morsel and re.fullmatch(r"[0-9a-f]{32}", morsel.value) else None

    def _read(self, limit: int) -> bytes:
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = -1
        if not 0 <= size <= limit:
            self.close_connection = True
            raise DemoError("That request is too large.")
        return self.rfile.read(size)

    def _allow(self, action: str) -> None:
        per_session, per_address, everyone = LIMITS[action]
        limits = {f"{action}:all": everyone}
        session, address = self._session(), self.headers.get("Fly-Client-IP")
        if session:
            limits[f"{action}:s:{session}"] = per_session
        if address:  # only a salted hash of the address is kept, for one day
            digest = hashlib.sha256((setting("salt") + address).encode()).hexdigest()[:16]
            limits[f"{action}:a:{digest}"] = per_address
        if not db.take(DEMO.conn, limits):
            raise DemoError("That's today's limit for this demo, which runs on free services. "
                            "Please come back tomorrow.")

    def log_message(self, fmt, *args):
        # The wake-up address is secret, so only log the first part of a path.
        sys.stderr.write(f"{self.command} /{self.path.split('?')[0].lstrip('/').split('/')[0][:12]}\n")

    # ---- routes -----------------------------------------------------------
    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route in PAGES:
            return self._file(PAGES[route])
        if route.startswith("/static/") and route[len("/static/"):] in PUBLIC:
            return self._file(route[len("/static/"):])
        if route == "/health":
            return self._json(200, {"ok": True, "version": __version__})
        if route == "/api/demo":
            return self._json(200, {"rules": RULES, "events": [
                {"id": k, "source": source, "title": title} for k, (source, title, _) in EVENTS.items()]})
        if route == "/api/mail":
            try:
                status = DEMO.mail_status(self._session())
                if status["result"] is None and self.path.endswith("?check"):
                    check_inbox()
                    status = DEMO.mail_status(self._session())
                return self._json(200, status)
            except DemoError as e:
                return self._json(409, {"error": str(e)})
            except Exception as e:
                print(f"mail check failed: {type(e).__name__}", flush=True)
                return self._json(503, {"error": "The inbox can't be checked right now."})
        if route == "/api/voice":
            try:
                return self._bytes(200, DEMO.sample_voice(), "audio/mpeg", "public, max-age=86400")
            except Exception as e:
                print(f"voice failed: {type(e).__name__}", flush=True)
                return self._json(503, {"error": "The sample voice isn't available right now."})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        try:
            if self.path.startswith("/bell/"):
                return self._bell()
            handler = {"/api/seal": self._seal, "/api/event": self._event}.get(self.path)
            if handler is None:
                self.close_connection = True
                return self._json(404, {"error": "not found"})
            # Requiring JSON means another site can't post here with a plain form.
            if self.headers.get_content_type() != "application/json":
                self.close_connection = True
                raise DemoError("That request wasn't valid.")
            try:
                body = json.loads(self._read(MAX_BODY))
            except ValueError:
                raise DemoError("That request wasn't valid.") from None
            if not isinstance(body, dict):
                raise DemoError("That request wasn't valid.")
            handler(body)
        except DemoError as e:
            self._json(400, {"error": str(e)})

    def _seal(self, body: dict):
        self._allow("seal")
        sealed = DEMO.seal(body.get("rules"))
        self.new_session = sealed.pop("session")
        self._json(200, sealed)

    def _event(self, body: dict):
        event = body.get("event")
        if not isinstance(event, str):
            raise DemoError("Choose one of the events.")
        DEMO.find(self._session())
        self._allow("event")
        if not SLOTS.acquire(blocking=False):
            return self._json(503, {"error": "Lots of people are trying this. Please try again in a few seconds."})
        try:
            result = DEMO.example(self._session(), event)
        except DemoError:
            raise
        except Exception as e:
            print(f"event check failed: {type(e).__name__}", flush=True)
            return self._json(503, {"error": "Ulysses couldn't check this, so it can't say whether your rules are safe. "
                                             "Please try again."})
        finally:
            SLOTS.release()
        self._json(200, result)

    def _bell(self):
        """New email arrived. What the signal says is ignored, and the inbox is read instead."""
        self._read(MAX_SIGNAL)
        given = self.path[len("/bell/"):].encode()
        if not hmac.compare_digest(given, setting("bell_secret").encode()):
            return self._json(404, {"error": "not found"})
        try:
            DEMO.check_mail(signal=True)
        except Exception as e:  # AgentMail sends the signal again after an error
            print(f"bell failed: {type(e).__name__}", flush=True)
            return self._json(503, {"ok": False})
        self._json(200, {"ok": True})


def main() -> None:
    if sys.argv[1:2] == ["inbox"] and len(sys.argv) == 3:
        db.set_meta(DEMO.conn, "demo_inbox", sys.argv[2])
        print(f"/bell/{setting('bell_secret')}")
        return
    port = int(os.environ.get("PORT", "8080"))
    print(f"Ulysses {__version__} (public) listening on :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
