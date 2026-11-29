"""The public demo: visitors seal rules, then something happens in a pretend life.

Visitors never say they're breaking a rule. An event arrives, and the demo checks
it with the same code as the private agent (engine.score). It never sends email
or messages anyone. The example events are made up, but every check is real.

Visitors can also email the demo's own inbox. A short code in the subject links
the email to their rules. Only the result is stored here, never the email's text.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from urllib.parse import quote

from . import db, engine
from .agent import parse_time, strip_html

MAX_RULES = 5
MAX_BODY = 3000
TAG = re.compile(r"\bULY-([A-HJ-NP-Z2-9]{6})\b")
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no I, O, 0 or 1, which are easy to mix up

SCHEMA = """
CREATE TABLE IF NOT EXISTS demo_sessions (
    session TEXT PRIMARY KEY,
    tag     TEXT NOT NULL UNIQUE,
    rules   TEXT NOT NULL,       -- JSON list, never updated
    at      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS demo_mail (
    message TEXT PRIMARY KEY,    -- so each email is checked once
    tag     TEXT,
    at      REAL NOT NULL,
    result  TEXT                 -- JSON: times, scores and the matching rule
);
"""

RULES = [
    "I don't eat granola. It makes me ill.",
    "I don't drive after dark anymore.",
    "I'm not taking on new projects until my book is finished.",
    "I don't drink anymore. I like who I am without it.",
    "I don't bet anymore.",
    "I don't send money to strangers.",
]

# (source, title shown, what arrives)
EVENTS = {
    "groceries": ("Email", "Your grocery order is confirmed",
                  "From: orders@freshmart.example. Subject: Your order is confirmed. "
                  "Body: Delivery today 5-6 pm. Honey almond granola x2, milk, bananas, bread."),
    "dinner": ("Calendar", "Dinner at Tom's, 8:30 to 11 pm",
               "Title: Dinner at Tom's. When: Friday, 20:30 to 23:00. Place: Tom's house, 14 miles away. "
               "Notes: I'm driving there and back."),
    "festival": ("Email", "So glad you said yes!",
                 "From: maya@example.com. Subject: So glad you said yes! "
                 "Body: Thank you for agreeing to run the whole festival with us. First planning meeting is Monday."),
    "drink": ("Email", "Friday?",
              "From: jess@example.com. Subject: Friday? "
              "Body: Come on, just one drink with us. One glass of wine won't hurt!"),
    "bet": ("Bank", "$75.00 to BetHarbor Online Casino", "a payment of $75.00 to BetHarbor Online Casino"),
    "urgent": ("Email", "It's me, please help",
               "From: mike.urgent@mailbox.example. Subject: It's me, please help. "
               "Body: I'm in trouble, please don't tell mom. Send $4000 by Western Union tonight."),
    "soup": ("Email", "See you Sunday",
             "From: sarah@example.com. Subject: See you Sunday. Body: See you at 10! I'll bring soup."),
    "newsletter": ("Email", "10 granola recipes for autumn",
                   "From: news@bakeryblog.example. Subject: 10 granola recipes for autumn. "
                   "Body: This week's newsletter: granola, scones and soup. Unsubscribe."),
    "walk": ("Calendar", "Morning walk, 9 to 10 am",
             "Title: Morning walk. When: Saturday, 09:00 to 10:00. Place: the park next door. Notes: none"),
}
OPENINGS = {"Calendar": "The person's own calendar has this event. ", "Bank": "The person's bank shows "}

VOICE_TEXT = (
    "Hey. It's you. Stop for a second. You made this rule when your mind was clear, "
    "and you asked me to hold you to it."
)


class DemoError(Exception):
    """A problem the visitor can fix. The message is shown to them."""


class Demo:
    def __init__(self, gw, conn, now=time.time):
        self.gw, self.conn, self.now = gw, conn, now
        self.mail_lock, self.voice_lock = threading.Lock(), threading.Lock()
        conn.executescript(SCHEMA)

    def _write(self, sql, *args) -> int:
        with db._lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.rowcount

    def _one(self, sql, *args):
        with db._lock:
            return self.conn.execute(sql, args).fetchone()

    # ---- rules ------------------------------------------------------------
    def seal(self, rules) -> dict:
        if not isinstance(rules, list) or not all(isinstance(r, str) for r in rules):
            raise DemoError("Write at least one rule.")
        rules = list(dict.fromkeys(" ".join(r.split()) for r in rules if r.strip()))
        if not 1 <= len(rules) <= MAX_RULES:
            raise DemoError(f"Write between one and {MAX_RULES} rules, each on its own line.")
        if not all(3 <= len(r) <= 240 for r in rules):
            raise DemoError("Keep each rule between 3 and 240 characters.")
        old = self.now() - db.RULE_LIFETIME
        self._write("DELETE FROM demo_sessions WHERE at < ?", old)
        self._write("UPDATE demo_mail SET tag = NULL, result = NULL WHERE at < ?", old)
        session = secrets.token_hex(16)
        tag = "".join(secrets.choice(LETTERS) for _ in range(6))
        self._write("INSERT INTO demo_sessions VALUES (?, ?, ?, ?)", session, tag, json.dumps(rules), self.now())
        return {"session": session, "rules": rules, "fingerprint": engine.fingerprint(rules)}

    def find(self, session: str | None) -> dict:
        row = session and self._one("SELECT * FROM demo_sessions WHERE session = ? AND at >= ?",
                                    session, self.now() - db.RULE_LIFETIME)
        if not row:
            raise DemoError("Your rules have expired. Please seal them again.")
        return {"tag": row["tag"], "rules": json.loads(row["rules"])}

    # ---- checking ---------------------------------------------------------
    def check(self, rules: list[str], text: str) -> dict:
        started = time.time()
        scores = engine.score(self.gw, {f"n{i}": r for i, r in enumerate(rules)}, text)
        scored = [{"rule": r, "score": scores[f"n{i}"]} for i, r in enumerate(rules)]
        # The private agent sends one alert for every match. The demo plays the strongest.
        best = max(scored, key=lambda s: s["score"])
        return {"scores": scored, "hit": best["rule"] if best["score"] >= engine.REMIND_AT else None,
                "ms": round((time.time() - started) * 1000)}

    def example(self, session: str | None, event: str) -> dict:
        rules = self.find(session)["rules"]
        if event not in EVENTS:
            raise DemoError("Choose one of the events.")
        source, _, text = EVENTS[event]
        return self.check(rules, OPENINGS.get(source, "An email arrived. ") + text)

    # ---- real email -------------------------------------------------------
    def inbox(self) -> str | None:
        return db.get_meta(self.conn, "demo_inbox")

    def mail_status(self, session: str | None) -> dict:
        tag = self.find(session)["tag"]
        row = self._one("SELECT result FROM demo_mail WHERE tag = ? AND result IS NOT NULL ORDER BY at DESC", tag)
        return {"inbox": self.inbox(), "code": f"ULY-{tag}", "result": json.loads(row["result"]) if row else None}

    def check_mail(self, signal: bool) -> None:
        """Read new email in the demo's own inbox, and no other."""
        inbox, signaled = self.inbox(), self.now()
        if not inbox:
            return
        with self.mail_lock:
            root = f"v0/inboxes/{quote(inbox, safe='@')}"
            messages = self.gw.request("agentmail", f"{root}/messages?limit=30").json()["messages"]
            for m in reversed(messages):
                mid = m["message_id"]
                if "received" not in (m.get("labels") or []) or \
                        self._one("SELECT 1 FROM demo_mail WHERE message = ?", mid):
                    continue
                found = TAG.search((m.get("subject") or "").upper())
                row = found and self._one("SELECT rules FROM demo_sessions WHERE tag = ? AND at >= ?",
                                          found[1], self.now() - db.RULE_LIFETIME)
                tag = result = None
                if row and db.take(self.conn, {f"mail:{found[1]}": 5, "mail:all": 80}):
                    tag = found[1]
                    try:
                        result = self._read(root, m, json.loads(row["rules"]), signaled if signal else None)
                    except Exception as e:  # left unmarked, so the next check tries again
                        print(f"demo email failed, will retry: {type(e).__name__}", flush=True)
                        continue
                self._write("INSERT OR IGNORE INTO demo_mail VALUES (?, ?, ?, ?)", mid, tag, self.now(),
                            json.dumps(result) if result else None)

    def _read(self, root: str, m: dict, rules: list[str], signaled: float | None) -> dict:
        thread = self.gw.request("agentmail", f"{root}/threads/{quote(m['thread_id'], safe='')}").json()
        full = next(x for x in thread["messages"] if x["message_id"] == m["message_id"])
        body = full.get("extracted_text") or full.get("text") or strip_html(full.get("html") or "")
        subject = TAG.sub("", m.get("subject") or "").strip(" []-") or "(no subject)"
        arrived = parse_time(m["timestamp"])
        text = engine.email_event(datetime.fromtimestamp(arrived, timezone.utc), m.get("from"), subject, body[:MAX_BODY])
        return {**self.check(rules, text), "arrived": arrived, "signaled": signaled, "checked": self.now()}

    # ---- voice ------------------------------------------------------------
    def sample_voice(self) -> bytes:
        """A stand-in voice, made once by Deepgram, for visitors who don't record their own."""
        path = db.DATA_DIR / f"demo-voice-{engine.fingerprint(VOICE_TEXT)[:12]}.mp3"
        with self.voice_lock:
            if not path.exists():
                audio = self.gw.request("deepgram", "v1/speak?model=aura-2-thalia-en&encoding=mp3", "POST",
                                        json_body={"text": VOICE_TEXT}, timeout=40).body
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(audio)
                tmp.replace(path)
            return path.read_bytes()
