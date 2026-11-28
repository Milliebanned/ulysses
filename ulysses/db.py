"""Ulysses's memory on the Sprite's persistent disk.

The database lives outside the code directory, so redeploying the code never
touches it. Sprites keep this disk across sleep and restarts, and checkpoints
capture it.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("ULYSSES_DATA", "/home/sprite/ulysses-data"))
DB_PATH = DATA_DIR / "ulysses.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         REAL    NOT NULL,
    kind       TEXT    NOT NULL,          -- e.g. transaction, email, system
    source     TEXT    NOT NULL,          -- e.g. era, agentmail, demo
    external_id TEXT,                     -- provider's id, to avoid duplicates
    payload    TEXT    NOT NULL,          -- JSON
    UNIQUE (source, external_id)
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sealed_rules (   -- one per visitor session, never updated
    session   TEXT PRIMARY KEY,
    rule      TEXT NOT NULL,               -- JSON
    sealed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (          -- on disk, so limits survive a cold start
    bucket TEXT PRIMARY KEY,
    day    TEXT NOT NULL,
    count  INTEGER NOT NULL
);
"""

RULE_LIFETIME = 24 * 3600  # visitors' rules expire after a day, like their session cookie

_lock = threading.Lock()


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def record_event(conn, kind: str, source: str, payload: dict, external_id: str | None = None) -> bool:
    """Store an event. Returns False if it was already stored."""
    with _lock:
        cur = conn.execute(
            "INSERT OR IGNORE INTO events (at, kind, source, external_id, payload) VALUES (?, ?, ?, ?, ?)",
            (time.time(), kind, source, external_id, json.dumps(payload)),
        )
        conn.commit()
        return cur.rowcount == 1


def count_events(conn) -> int:
    with _lock:
        return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def seal_rule(conn, session: str, rule: dict) -> bool:
    """Seal a session's rule. Returns False if it already has one: there is
    deliberately no function that edits a sealed rule. Expired ones are deleted."""
    with _lock:
        conn.execute("DELETE FROM sealed_rules WHERE sealed_at < ?", (time.time() - RULE_LIFETIME,))
        cur = conn.execute(
            "INSERT OR IGNORE INTO sealed_rules (session, rule, sealed_at) VALUES (?, ?, ?)",
            (session, json.dumps(rule), time.time()),
        )
        conn.commit()
        return cur.rowcount == 1


def get_rule(conn, session: str) -> dict | None:
    with _lock:
        row = conn.execute("SELECT rule FROM sealed_rules WHERE session = ? AND sealed_at >= ?",
                           (session, time.time() - RULE_LIFETIME)).fetchone()
    return json.loads(row["rule"]) if row else None


def take(conn, limits: dict[str, int]) -> bool:
    """Use one unit from every bucket, or from none if any is spent for the day."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with _lock:
        conn.execute("DELETE FROM usage WHERE day <> ?", (day,))
        for bucket, limit in limits.items():
            row = conn.execute("SELECT count FROM usage WHERE bucket = ?", (bucket,)).fetchone()
            if row and row["count"] >= limit:
                conn.commit()
                return False
        for bucket in limits:
            conn.execute(
                "INSERT INTO usage (bucket, day, count) VALUES (?, ?, 1) "
                "ON CONFLICT(bucket) DO UPDATE SET count = count + 1",
                (bucket, day),
            )
        conn.commit()
        return True


def get_meta(conn, key: str, default=None):
    with _lock:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_meta(conn, key: str, value) -> None:
    with _lock:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        conn.commit()
