"""Private setup: connect one person's Ulysses, one step at a time.

The setup link ends in #key. Browsers never send that part when loading a page,
so it stays out of server logs. The page sends the key in a header, and it expires.
Every step checks the real connection before turning anything on.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from . import ics
from .agent import new_secret
from .gateway import GatewayError, find

LINK_SECONDS = 24 * 3600


class SetupError(Exception):
    """A problem the person can fix. The message is shown to them."""


def new_link(agent) -> str:
    url = agent.get("url")
    if not url:
        raise SetupError("Ulysses doesn't know its own address yet. Run install.sh again.")
    key = new_secret()
    agent.set("setup_key", {"key": key, "until": agent.now() + LINK_SECONDS})
    return f"{url}/setup#{key}"


def key_for(agent) -> str | None:
    saved = agent.get("setup_key")
    return saved["key"] if saved and agent.now() < saved["until"] else None


def state(agent) -> dict:
    connections = agent.gw.connections(refresh=True)

    def has(provider, name=None):
        return find(connections, provider, name) is not None
    secret = agent.get("bell_secret")
    return {
        "sprite": agent.get("sprite_name"), "timezone": agent.get("timezone"),
        "found": {"gemini": has("gemini"), "telegram": has("custom_api", "telegram"), "agentmail": has("agentmail"),
                  "calendar": has("custom_api", "calendar"), "era": has("era")},
        "gemini": bool(agent.get("gemini_ok")),
        "telegram": bool(agent.get("bot")), "owner": agent.get("owner") is not None,
        "start_link": start_link(agent),
        "inbox": agent.get("inbox"),
        "bell": bell(agent) if agent.get("inbox") and secret else None,
        "bell_rang": agent.get("bell_rang") is not None,
        "calendar": bool(agent.get("watch_calendar")), "bank": bool(agent.get("watch_bank")),
        "rules": len(agent.pacts("sealed")),
    }


def done(agent) -> list[str]:
    """The parts of setup that are finished, so the installer can skip them."""
    parts = {"telegram": agent.get("bot"), "gemini": agent.get("gemini_ok"), "email": agent.get("inbox")}
    return [name for name, value in parts.items() if value]


def bell(agent) -> str:
    return f"{agent.get('url')}/bell/{agent.get('bell_secret')}"


def use_inbox(agent, inbox: str) -> None:
    """Use the inbox the installer just made, once it can really be read."""
    with agent.lock:
        if agent.get("inbox"):
            return
        agent.gw.connections(refresh=True)
        agent.gw.request("agentmail", f"v0/inboxes/{inbox}/messages?limit=1")
        agent.set("inbox", inbox)


def start_link(agent) -> str | None:
    if agent.get("owner") is not None or not agent.get("bot"):
        return None
    return f"https://t.me/{agent.get('bot')}?start={agent.get('pairing_code')}"


def connect(agent, step: str, body: dict) -> dict:
    steps = {"timezone": _timezone, "gemini": _gemini, "telegram": _telegram, "email": _email,
             "gmail": _gmail, "calendar": _calendar, "bank": _bank}
    if step not in steps:
        raise SetupError("That step doesn't exist.")
    agent.gw.connections(refresh=True)  # notice a connector added a moment ago
    with agent.lock:
        try:
            return steps[step](agent, body) or {}
        except LookupError:
            raise SetupError("Ulysses can't see that connector yet. Check that it's saved, and that its "
                             "name prefix matches your Sprite's name.") from None
        except GatewayError as e:
            print(f"setup {step} failed: HTTP {e.status}", flush=True)
            raise SetupError(f"The connector was found, but the service didn't accept the request (error {e.status}). "
                             "Check each box in Fly, then try again.") from None


def _timezone(agent, body):
    name = body.get("name")
    try:
        ZoneInfo(name)
    except Exception:
        raise SetupError("That time zone wasn't recognized.") from None
    agent.set("timezone", name)


def _gemini(agent, body):
    agent.gw.request("gemini", "v1beta/decisions", "POST", json_body={
        "input": "The sky is blue.", "model": "gemini-decision-1",
        "questions": {"q": {"type": "noul", "instructions": "Is a color mentioned?"}}}, timeout=30)
    agent.set("gemini_ok", True)


def _telegram(agent, body):
    me = agent.gw.request("custom_api", "getMe", name="telegram").json()["result"]
    if agent.get("owner") is None and agent.get("pairing_code") is None:
        agent.set("pairing_code", new_secret()[:24])
    hook = agent.get("url") + "/telegram"
    info = agent.gw.request("custom_api", "getWebhookInfo", name="telegram").json()["result"]
    if info.get("url") and info["url"] != hook:
        raise SetupError("This bot is already used by something else. Make a new one with @BotFather.")
    agent.gw.request("custom_api", "setWebhook", "POST", name="telegram", json_body={
        "url": hook, "secret_token": agent.get("telegram_secret"), "max_connections": 1,
        "allowed_updates": ["message", "callback_query"]})
    agent.set("bot", me["username"])


def _email(agent, body):
    if agent.get("inbox"):
        return
    # Always a new inbox, so Ulysses never starts reading one that's used for something else.
    made = agent.gw.request("agentmail", "v0/inboxes", "POST", json_body={"display_name": "Ulysses"}, retries=0).json()
    agent.set("inbox", made["inbox_id"])


def _gmail(agent, body):
    """Show only the digits of Gmail's forwarding code, never the email's words or links."""
    if not agent.get("inbox"):
        raise SetupError("Connect email first.")
    for m in agent.email_list():
        # "name <address>": the name can be anything, so only the address counts.
        sender = (m.get("from") or "").rpartition("<")[2].strip(" >").lower()
        trusted = sender == "forwarding-noreply@google.com" and \
            not {"unauthenticated", "spam", "blocked"} & set(m.get("labels") or [])
        code = trusted and re.search(r"\b(\d{6,12})\b", f"{m.get('subject')} {m.get('preview')}")
        if code:
            return {"code": code[1]}
    raise SetupError("No code yet. Gmail can take a minute to send it, so try again soon.")


def _calendar(agent, body):
    feed = agent.gw.request("custom_api", "basic.ics", name="calendar").body.decode("utf-8", "replace")
    tz = ZoneInfo(agent.get("timezone", "UTC"))
    try:
        found = ics.upcoming(feed, datetime.fromtimestamp(agent.now(), tz), tz)
    except ValueError:
        raise SetupError("That link worked, but it isn't a calendar. Check each box in Fly.") from None
    agent.set("watch_calendar", True)
    return {"upcoming": len(found)}


def _bank(agent, body):
    if not agent.get("watch_bank"):
        agent.baseline("bank")  # what's already there won't set off alerts
        agent.set("watch_bank", True)
