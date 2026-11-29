"""Ulysses web service. Runs as a Sprite service on port 8080.

The Sprite's URL routes here and wakes the Sprite on each request, so this
costs nothing while nobody is using it.

Visitors only ever touch their own session and the built-in example events.
No public route reads the owner's inbox or sends anything to the owner's phone.
"""

from __future__ import annotations

import hashlib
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

from . import __version__, db, engine
from .gateway import gateway

STATIC = Path(__file__).parent / "static"
STARTED = time.time()
CONN = db.connect()

MAX_BODY = 4096
MAX_AUDIO = 1_000_000
AUDIO_TYPES = {"audio/webm", "audio/mp4", "audio/ogg"}
# Daily limits that protect the free tiers: (per session, per address, everyone).
LIMITS = {"rule": (15, 40, 300), "run": (25, 60, 500), "argue": (20, 50, 400),
          "speak": (15, 30, 150)}
RUN_SLOTS = threading.BoundedSemaphore(6)

SALT = db.get_meta(CONN, "salt")
if SALT is None:
    SALT = secrets.token_hex(16)
    db.set_meta(CONN, "salt", SALT)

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


class BadRequest(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    server_version = f"Ulysses/{__version__}"
    timeout = 120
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

    def _file(self, path: Path) -> None:
        if not path.is_file():
            return self._json(404, {"error": "not found"})
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self._bytes(200, path.read_bytes(), ctype, "no-cache")

    def _session(self) -> str | None:
        try:
            morsel = SimpleCookie(self.headers.get("Cookie", "")).get("ulysses")
        except CookieError:
            return None
        return morsel.value if morsel and re.fullmatch(r"[0-9a-f]{32}", morsel.value) else None

    def _body(self) -> dict:
        # Requiring JSON means another site can't post here with a plain form.
        if self.headers.get_content_type() != "application/json":
            raise BadRequest("send JSON")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise BadRequest("request is empty or too large")
            data = json.loads(self.rfile.read(size))
        except ValueError:
            raise BadRequest("that isn't valid JSON") from None
        if not isinstance(data, dict):
            raise BadRequest("send a JSON object")
        return data

    def _allow(self, action: str, session: str | None) -> bool:
        per_session, per_address, everyone = LIMITS[action]
        limits = {f"{action}:all": everyone}
        if session:  # first-time visitors have no session, so they must not share one limit
            limits[f"{action}:s:{session}"] = per_session
        address = self.headers.get("Fly-Client-IP")
        if address:  # only a salted hash of the address is kept, for one day
            digest = hashlib.sha256((SALT + address).encode()).hexdigest()[:16]
            limits[f"{action}:a:{digest}"] = per_address
        if db.take(CONN, limits):
            return True
        self._json(429, {"error": "That's today's limit for this demo, which runs on free tiers. "
                                  "Please come back tomorrow."})
        return False

    def log_message(self, fmt, *args):  # one line per request to the service log
        sys.stderr.write("%s\n" % (fmt % args))

    # ---- routes -----------------------------------------------------------
    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route == "/health":
            return self._json(200, {"ok": True, "version": __version__,
                                    "uptime_s": round(time.time() - STARTED, 1),
                                    "events": db.count_events(CONN)})
        if route == "/api/status":
            try:
                connectors = gateway.status()
            except Exception as e:  # gateway unreachable (e.g. not inside a Sprite)
                print(f"status failed: {e}", flush=True)
                return self._json(503, {"error": "The connector gateway can't be reached."})
            return self._json(200, {"connectors": connectors})
        if route == "/api/sirens":
            return self._json(200, {"sirens": engine.SIRENS, "examples": engine.EXAMPLES})
        if route == "/api/sample-voice":
            try:
                return self._bytes(200, engine.sample_voice(gateway), "audio/mpeg", "public, max-age=86400")
            except Exception as e:
                print(f"sample voice failed: {e}", flush=True)
                return self._json(503, {"error": "The sample voice isn't available right now."})
        if route in ("/", "/index.html"):
            return self._file(STATIC / "index.html")
        if route in ("/docs", "/docs/"):
            return self._file(STATIC / "docs.html")
        if route.startswith("/static/"):
            target = (STATIC / route[len("/static/"):]).resolve()
            if STATIC.resolve() in target.parents:
                return self._file(target)
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/api/transcribe":
            return self._transcribe()
        routes = {"/api/seal": self._seal, "/api/run": self._run, "/api/argue": self._argue}
        handler = routes.get(self.path)
        if handler is None:
            return self._json(404, {"error": "not found"})
        try:
            handler(self._body())
        except BadRequest as e:
            self.close_connection = True
            self._json(400, {"error": str(e)})

    def _seal(self, body: dict):
        """Each seal starts a new session. Anything already sealed never changes."""
        sentence = body.get("sentence")
        if not isinstance(sentence, str):
            raise BadRequest("write a note first")
        if not self._allow("rule", self._session()):
            return
        try:
            rule = engine.parse_promise(gateway, sentence)
        except engine.RuleError as e:
            return self._json(422, {"error": str(e)})
        session = secrets.token_hex(16)
        db.seal_rule(CONN, session, rule)
        self.new_session = session
        self._json(200, {"rule": rule, "fingerprint": engine.fingerprint(rule)})

    def _sealed(self) -> tuple[str, dict] | tuple[None, None]:
        session = self._session()
        rule = db.get_rule(CONN, session) if session else None
        if rule is None:
            self._json(409, {"error": "Seal a note first."})
            return None, None
        return session, rule

    def _run(self, body: dict):
        session, rule = self._sealed()
        if rule is None:
            return
        moment = body.get("moment")
        if rule["kind"] == "note" and (not isinstance(moment, str) or not 3 <= len(moment.strip()) <= 400):
            raise BadRequest("Describe the moment in 3 to 400 characters.")
        if not RUN_SLOTS.acquire(blocking=False):
            return self._json(503, {"error": "Several people are testing Ulysses. Try again in a few seconds."})
        try:
            if not self._allow("run", session):
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.close_connection = True
            steps = (engine.run_moment(gateway, rule, moment.strip()) if rule["kind"] == "note"
                     else engine.run_siren(gateway, CONN, rule))
            for item in steps:
                self.wfile.write(json.dumps(item).encode() + b"\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the visitor left
        finally:
            RUN_SLOTS.release()

    def _transcribe(self):
        """Turn a short recording into text. The audio isn't saved here. These
        content types make browsers block other sites from posting audio."""
        ctype = self.headers.get_content_type()
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if ctype not in AUDIO_TYPES or not 0 < size <= MAX_AUDIO:
            self.close_connection = True
            return self._json(400, {"error": "Please record up to 15 seconds of audio."})
        audio = self.rfile.read(size)
        if not self._allow("speak", self._session()):
            return
        try:
            text = engine.transcribe(gateway, audio, ctype)
        except Exception as e:
            print(f"transcribe failed: {type(e).__name__}", flush=True)
            return self._json(503, {"error": "Speech isn't available right now. Please type instead."})
        self._json(200, {"text": text[:240]})

    def _argue(self, body: dict):
        text = body.get("text")
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 500:
            raise BadRequest("write an argument, up to 500 characters")
        session, rule = self._sealed()
        if rule is None or not self._allow("argue", session):
            return
        before = engine.fingerprint(rule)
        try:
            tactics = engine.weigh_argument(gateway, text.strip())
        except Exception as e:
            print(f"argue failed: {e}", flush=True)
            tactics = None
        # Read the rule from disk again instead of assuming it's the same.
        current = db.get_rule(CONN, session)
        if current is None:  # it expired while Gemini was answering
            return self._json(409, {"error": "Your notes have expired. Seal them again."})
        after = engine.fingerprint(current)
        self._json(200, {"tactics": tactics, "before": before, "after": after, "held": before == after})


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    threading.Thread(target=_warm_up, daemon=True).start()
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Ulysses {__version__} listening on :{port}", flush=True)
    httpd.serve_forever()


def _warm_up() -> None:
    try:
        engine.seed_scam_patterns(gateway)
    except Exception as e:
        print(f"could not seed scam patterns: {e}", flush=True)
    engine.refresh_web_reports(gateway, CONN)


if __name__ == "__main__":
    main()
