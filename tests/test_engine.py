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


class FakeGemini:
    """Answers the note questions with fixed scores."""

    def __init__(self, *scores):
        self.scores = scores

    def request(self, provider, path, *a, **k):
        assert (provider, path) == ("gemini", "v1beta/decisions")
        answers = {f"n{i}": {"noul": s} for i, s in enumerate(self.scores)}
        return type("R", (), {"json": lambda self: {"answers": answers}})()


class NoteTests(unittest.TestCase):
    def test_any_note_can_be_sealed_without_ai(self):
        for example in engine.EXAMPLES:
            promise = engine.parse_promise(DownGateway(), "\n".join(example["notes"]))
            self.assertEqual(promise["notes"], example["notes"])

    def test_a_note_with_a_number_stays_a_note_if_it_is_not_a_number_rule(self):
        promise = engine.parse_promise(DownGateway(), "I take my blue pill at 8 every morning.")
        self.assertEqual(promise, {"kind": "note", "notes": ["I take my blue pill at 8 every morning."]})

    def test_rejects_empty_and_too_many_notes(self):
        for text in ("", " \n ", "ok", "\n".join(["a note"] * (engine.MAX_NOTES + 1)), "x" * 241):
            with self.assertRaises(engine.RuleError):
                engine.parse_promise(DownGateway(), text)

    def test_reminder_is_always_the_persons_exact_words(self):
        promise = {"kind": "note", "notes": ["one", "two", "three"]}
        verdict = list(engine.run_moment(FakeGemini(0.2, 0.95, 0.8), promise, "now"))[-1]
        self.assertIs(verdict["fires"], True)
        self.assertEqual(verdict["words"], "two")

    def test_stays_quiet_below_the_threshold(self):
        promise = {"kind": "note", "notes": ["one"]}
        verdict = list(engine.run_moment(FakeGemini(engine.REMIND_AT - 0.01), promise, "now"))[-1]
        self.assertIs(verdict["fires"], False)
        self.assertIsNone(verdict["words"])

    def test_says_it_cannot_tell_when_gemini_is_down(self):
        verdict = list(engine.run_moment(DownGateway(), {"kind": "note", "notes": ["one"]}, "now"))[-1]
        self.assertIsNone(verdict["fires"])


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
