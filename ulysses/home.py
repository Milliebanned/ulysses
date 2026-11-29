"""The private Ulysses: one person's agent, on their own Sprite.

Telegram, the email bell and the timer can wake it. The email bell and the timer
are just doorbells. What they send is ignored, and Ulysses reads what's new through
its own connectors, so a fake one can't slip in a fake event. The setup page holds
nothing private, and its data needs the key from a private link.

    python3 -m ulysses.home        # runs the service

install.sh uses the other commands: start, done, bell, connect and link.
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from zoneinfo import ZoneInfo

from . import __version__, db, setup
from .agent import Agent, new_secret
from .gateway import GatewayError, gateway

MAX_BODY = 200_000
STATIC = Path(__file__).parent / "static"
PAGES = {"/setup": ("setup.html", "text/html; charset=utf-8"), "/setup.css": ("setup.css", "text/css"),
         "/setup.js": ("setup.js", "text/javascript")}
PAGE_HEADERS = {
    "Content-Security-Policy": ("default-src 'none'; script-src 'self'; connect-src 'self'; "
                                "style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
                                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
    "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
}
AGENT = None
BELLS = threading.BoundedSemaphore(2)  # one check running, and one waiting to catch anything newer


class Handler(BaseHTTPRequestHandler):
    server_version = "Ulysses"
    timeout = 60

    def _reply(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        for name, value in (("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        # Addresses can contain the doorbell secret, so only log the kind of request.
        sys.stderr.write(f"{self.command} /{self.path.lstrip('/').split('/')[0][:12]}\n")

    def do_GET(self):
        if self.path == "/health":
            return self._reply(200, {"ok": True, "version": __version__})
        if self.path in PAGES:
            name, ctype = PAGES[self.path]
            body = (STATIC / name).read_bytes()
            self.send_response(200)
            for header, value in {**PAGE_HEADERS, "Content-Type": ctype, "Content-Length": str(len(body))}.items():
                self.send_header(header, value)
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/api/setup" and self._may_setup():
            return self._reply(200, setup.state(AGENT))
        self._reply(404, {"error": "This Ulysses is private."})

    def _may_setup(self) -> bool:
        return same(self.headers.get("X-Setup-Key"), setup.key_for(AGENT))

    def _setup_step(self, step: str, raw: bytes) -> None:
        try:
            body = json.loads(raw or b"{}")
            if not isinstance(body, dict):
                raise ValueError
            self._reply(200, {"result": setup.connect(AGENT, step, body), "state": setup.state(AGENT)})
        except ValueError:
            self._reply(400, {"error": "That request wasn't valid."})
        except setup.SetupError as e:
            self._reply(422, {"error": str(e)})
        except Exception as e:
            print(f"setup {step[:12]} failed: {type(e).__name__}", flush=True)
            self._reply(500, {"error": "Something went wrong. Please try again."})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = -1
        if not 0 <= size <= MAX_BODY:
            self.close_connection = True
            return self._reply(413, {"error": "too large"})
        body = self.rfile.read(size)

        if self.path == "/telegram":
            if not same(self.headers.get("X-Telegram-Bot-Api-Secret-Token"), AGENT.get("telegram_secret")):
                return self._reply(404, {"error": "not found"})
            try:
                update = json.loads(body)
                if not isinstance(update, dict):
                    raise ValueError
            except ValueError:
                return self._reply(400, {"error": "bad request"})
            try:
                AGENT.on_telegram(update)
            except Exception as e:  # Telegram sends it again after an error
                print(f"telegram update failed: {type(e).__name__}", flush=True)
                return self._reply(500, {"error": "try again"})
            return self._reply(200, {"ok": True})

        if self.path.startswith("/api/setup/") and self._may_setup():
            return self._setup_step(self.path[len("/api/setup/"):], body)

        kind, _, secret = self.path.lstrip("/").partition("/")  # email rings /bell, a timer rings /tick
        if kind in ("bell", "tick") and same(secret, AGENT.get("bell_secret")):
            if kind == "bell":
                AGENT.set("bell_rang", AGENT.now())
            if not BELLS.acquire(blocking=False):
                return self._reply(202, {"ok": True})  # a check that hasn't started yet will pick it up
            try:
                result = AGENT.watch()
            finally:
                BELLS.release()
            ok = all(v == "ok" for v in result.values())
            return self._reply(200 if ok else 503, {"ok": ok})
        self._reply(404, {"error": "not found"})


def same(given: str | None, expected: str | None) -> bool:
    return bool(given and expected) and hmac.compare_digest(given.encode(), expected.encode())


def start(args) -> None:
    """Get a new Ulysses ready, or refresh an existing one, and print its setup link."""
    if not args.url.startswith("https://"):
        raise SystemExit("--url must start with https://")
    AGENT.set("url", args.url.rstrip("/"))
    AGENT.set("sprite_name", args.name)
    for key in ("telegram_secret", "bell_secret"):
        if AGENT.get(key) is None:
            AGENT.set(key, new_secret())
    if AGENT.get("timezone") is None:
        try:
            ZoneInfo(args.timezone)
            AGENT.set("timezone", args.timezone)
        except Exception:
            pass  # the setup page can set it later
    print(setup.new_link(AGENT))


def connect(args) -> int:
    """Check a connection the installer just added. Prints what's wrong, if anything."""
    for attempt in range(4):  # a new connector can take a few seconds to appear
        try:
            if args.part == "email":
                setup.use_inbox(AGENT, args.inbox)
            else:
                setup.connect(AGENT, args.part, {})
            print("ok")
            return 0
        except (setup.SetupError, LookupError, GatewayError) as e:
            problem = str(e) if isinstance(e, setup.SetupError) else "That connection isn't working yet."
            time.sleep(3 if attempt < 3 else 0)
    print(problem)
    return 1


def main() -> None:
    global AGENT
    AGENT = Agent(gateway, db.connect())
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser(prog="ulysses.home")
        commands = parser.add_subparsers(dest="command", required=True)
        command = commands.add_parser("start")
        command.add_argument("--url", required=True)
        command.add_argument("--name", required=True, help="this Sprite's name")
        command.add_argument("--timezone", default="UTC")
        command = commands.add_parser("connect")
        command.add_argument("part", choices=["telegram", "gemini", "email"])
        command.add_argument("inbox", nargs="?")
        for name in ("done", "bell", "link"):
            commands.add_parser(name)
        args = parser.parse_args()
        if args.command == "start":
            return start(args)
        if args.command == "connect":
            sys.exit(connect(args))
        print({"done": lambda: " ".join(setup.done(AGENT)), "bell": lambda: setup.bell(AGENT),
               "link": lambda: setup.start_link(AGENT) or ""}[args.command]())
        return
    port = int(os.environ.get("PORT", "8080"))
    threading.Thread(target=AGENT.watch, daemon=True).start()  # catch up after a cold start
    print(f"Ulysses {__version__} (private) listening on :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
