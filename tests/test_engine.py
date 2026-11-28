import tempfile
import unittest
from pathlib import Path

from ulysses import db, engine
from ulysses.gateway import GatewayError


class DownGateway:
    """Every connector is down."""

    def request(self, *a, **k):
        raise GatewayError(503, "down", "test")


def rule(kind, limit=None):
    return {"kind": kind, "limit": engine.SIRENS[kind]["limit"] if limit is None else limit, "sentence": "x"}


class RuleTests(unittest.TestCase):
    def test_every_ready_made_rule_stops_its_siren(self):
        for kind, siren in engine.SIRENS.items():
            parsed = engine.parse_rule(DownGateway(), siren["rule"])
            self.assertEqual(parsed["kind"], kind)
            self.assertIs(engine.rule_fires(parsed, siren["event"], payee_known=False), True, kind)

    def test_rule_stays_quiet_when_the_event_is_allowed(self):
        event = engine.SIRENS["new_payee"]["event"]
        self.assertIs(engine.rule_fires(rule("new_payee", 5000), event, False), False)
        self.assertIs(engine.rule_fires(rule("new_payee"), event, True), False)
        self.assertIs(engine.rule_fires(rule("betting", 3), engine.SIRENS["betting"]["event"], False), False)

    def test_unknown_history_is_never_reported_as_safe(self):
        event = engine.SIRENS["new_payee"]["event"]
        self.assertIsNone(engine.rule_fires(rule("new_payee"), event, None))

    def test_rejects_rules_it_cannot_enforce(self):
        for raw in (None, [], {"kind": "unsupported", "limit": 1}, {"kind": "betting", "limit": None},
                    {"kind": "betting", "limit": True}, {"kind": "betting", "limit": -1},
                    {"kind": "betting", "limit": float("nan")}):
            with self.assertRaises(engine.RuleError):
                engine.validate_rule(raw, "x")

    def test_verdict_survives_every_connector_being_down(self):
        conn = db.connect(Path(tempfile.mkdtemp()) / "t.db")
        for kind in engine.SIRENS:
            items = list(engine.run_siren(DownGateway(), conn, rule(kind)))
            self.assertTrue(all(not i["ok"] for i in items if i["type"] == "step"))
            expected = None if kind == "new_payee" else True
            self.assertIs(items[-1]["fires"], expected, kind)


    def test_old_search_is_shown_without_waiting(self):
        conn = db.connect(Path(tempfile.mkdtemp()) / "t.db")
        old = {"at": 1, "links": []}
        db.set_meta(conn, "web_reports", old)
        self.assertEqual(engine.web_reports(DownGateway(), conn), old)

    def test_failed_searches_stop_at_the_daily_limit(self):
        conn = db.connect(Path(tempfile.mkdtemp()) / "t.db")
        for _ in range(engine.MAX_SEARCHES_PER_DAY + 3):
            engine.refresh_web_reports(DownGateway(), conn)
        used = conn.execute("SELECT count FROM usage WHERE bucket = 'apify'").fetchone()[0]
        self.assertEqual(used, engine.MAX_SEARCHES_PER_DAY)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(Path(tempfile.mkdtemp()) / "t.db")

    def test_sealed_rule_cannot_be_replaced(self):
        self.assertTrue(db.seal_rule(self.conn, "a", rule("betting")))
        before = engine.fingerprint(db.get_rule(self.conn, "a"))
        self.assertFalse(db.seal_rule(self.conn, "a", rule("betting", 99)))
        self.assertEqual(before, engine.fingerprint(db.get_rule(self.conn, "a")))

    def test_rules_expire_after_a_day_and_are_deleted(self):
        db.seal_rule(self.conn, "old", rule("betting"))
        self.conn.execute("UPDATE sealed_rules SET sealed_at = sealed_at - ?", (db.RULE_LIFETIME + 1,))
        self.assertIsNone(db.get_rule(self.conn, "old"))
        db.seal_rule(self.conn, "new", rule("betting"))
        left = [r["session"] for r in self.conn.execute("SELECT session FROM sealed_rules")]
        self.assertEqual(left, ["new"])

    def test_sessions_do_not_share_rules(self):
        db.seal_rule(self.conn, "a", rule("betting"))
        self.assertIsNone(db.get_rule(self.conn, "b"))

    def test_limits_take_from_every_bucket_or_none(self):
        self.assertTrue(db.take(self.conn, {"one": 1, "all": 5}))
        self.assertFalse(db.take(self.conn, {"one": 1, "all": 5}))
        used = self.conn.execute("SELECT count FROM usage WHERE bucket = 'all'").fetchone()[0]
        self.assertEqual(used, 1)


if __name__ == "__main__":
    unittest.main()
