"""The private Ulysses: one person's agent, on their own Sprite.

Only three things can wake it: Telegram, the email bell and the timer. The email
bell and the timer are just doorbells. What they send is ignored, and Ulysses
reads what's new through its own connectors, so a fake one can't slip in a fake event.

    python3 -m ulysses.home setup --url https://... [--inbox a@agentmail.to] [--bank] [--calendar] [--timezone ...]
    python3 -m ulysses.home            # run the service on port 8080
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

from . import __version__, db
from .agent import Agent, new_secret
from .gateway import gateway

MAX_BODY = 200_000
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
        self._reply(404, {"error": "This Ulysses is private."})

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

        if self.path.startswith("/bell/") and same(self.path[len("/bell/"):], AGENT.get("bell_secret")):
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


def setup(args) -> None:
    ZoneInfo(args.timezone)  # fail now if it isn't a real time zone
    if not args.url.startswith("https://"):
        raise SystemExit("--url must start with https://")
    for key in ("telegram_secret", "bell_secret"):
        if AGENT.get(key) is None:
            AGENT.set(key, new_secret())
    AGENT.set("timezone", args.timezone)
    AGENT.set("inbox", args.inbox)
    AGENT.set("watch_bank", args.bank)
    AGENT.set("watch_calendar", args.calendar)
    if args.owner_stdin:
        AGENT.set("owner", int(sys.stdin.read().strip()))
    AGENT.baseline()
    gateway.request("custom_api", "setWebhook", "POST", name="telegram", json_body={
        "url": args.url.rstrip("/") + "/telegram", "secret_token": AGENT.get("telegram_secret"),
        "allowed_updates": ["message", "callback_query"], "drop_pending_updates": True, "max_connections": 1,
    })
    print("Telegram can now wake Ulysses.")
    print(f"Email: {args.inbox or 'not connected'} | Bank: {'on, read-only' if args.bank else 'not connected'} | "
          f"Calendar: {'on, read-only' if args.calendar else 'not connected'}")
    if AGENT.get("owner") is None:
        if AGENT.get("pairing_code") is None:
            AGENT.set("pairing_code", new_secret()[:16])
        print(f"To make it yours, send your bot: /start {AGENT.get('pairing_code')}")
    else:
        print("Its owner is already set.")


def main() -> None:
    global AGENT
    AGENT = Agent(gateway, db.connect())
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser(prog="ulysses.home")
        command = parser.add_subparsers(dest="command", required=True).add_parser("setup")
        command.add_argument("--url", required=True)
        command.add_argument("--inbox")
        command.add_argument("--bank", action="store_true")
        command.add_argument("--calendar", action="store_true", help="a Custom API connector named calendar")
        command.add_argument("--timezone", default="UTC")
        command.add_argument("--owner-stdin", action="store_true", help="read the owner's chat ID from stdin")
        return setup(parser.parse_args())
    port = int(os.environ.get("PORT", "8080"))
    threading.Thread(target=AGENT.watch, daemon=True).start()  # catch up after a cold start
    print(f"Ulysses {__version__} (private) listening on :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
