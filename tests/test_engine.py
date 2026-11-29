import json
import tempfile
import unittest
from pathlib import Path

from ulysses import db, engine
from ulysses.gateway import GatewayError


class Gemini:
    def __init__(self, answer=None):
        self.answer = answer

    def request(self, *a, **k):
        if self.answer is None:
            raise GatewayError(503, "down", "test")
        data = {"candidates": [{"content": {"parts": [{"text": json.dumps(self.answer)}]}}]}
        return type("R", (), {"json": lambda self: data})()


class RuleTests(unittest.TestCase):
    def test_any_sentence_can_be_a_rule_without_ai(self):
        for words in ("I don't eat granola.", "I don't send angry messages at night."):
            self.assertEqual(engine.parse_promise(Gemini(), words), {"kind": "note", "notes": [words]})

    def test_a_number_rule_is_read_into_a_limit(self):
        rule = engine.parse_promise(Gemini({"kind": "night_spend", "limit": 200}), "Nothing over $200 after midnight.")
        self.assertEqual((rule["kind"], rule["limit"]), ("night_spend", 200))

    def test_a_number_that_is_not_a_limit_stays_in_the_persons_words(self):
        for answer in ({"kind": "unsupported", "limit": None}, None):
            rule = engine.parse_promise(Gemini(answer), "Sarah picks me up at 10.")
            self.assertEqual(rule, {"kind": "note", "notes": ["Sarah picks me up at 10."]})

    def test_rejects_unusable_limits(self):
        for raw in (None, [], {"kind": "unsupported", "limit": 1}, {"kind": "betting", "limit": None},
                    {"kind": "betting", "limit": True}, {"kind": "betting", "limit": -1},
                    {"kind": "betting", "limit": float("nan")}):
            with self.assertRaises(engine.RuleError):
                engine.validate_rule(raw, "x")

    def test_limits_take_from_every_bucket_or_none(self):
        conn = db.connect(Path(tempfile.mkdtemp()) / "t.db")
        self.assertTrue(db.take(conn, {"one": 1, "all": 5}))
        self.assertFalse(db.take(conn, {"one": 1, "all": 5}))
        self.assertEqual(conn.execute("SELECT count FROM usage WHERE bucket = 'all'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
