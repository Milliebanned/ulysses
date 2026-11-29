import tempfile
import unittest
from pathlib import Path

from ulysses import db, engine
from ulysses.demo import EVENTS, MAX_RULES, RULES, Demo, DemoError
from ulysses.gateway import GatewayError

INBOX = "demo@agentmail.to"


class Services:
    def __init__(self):
        self.messages, self.calls, self.down = [], [], False

    def add(self, n, subject, body="granola", labels=("received",)):
        self.messages.insert(0, {"message_id": f"<{n}@x>", "thread_id": f"t{n}", "subject": subject, "from": "a@b.c",
                                 "labels": list(labels), "timestamp": "2026-11-29T18:00:00Z", "text": body})

    def request(self, provider, path, method="GET", *, json_body=None, **k):
        self.calls.append((provider, method, path))
        if provider == "gemini":
            if self.down:
                raise GatewayError(503, "down", path)
            hit = "granola" in json_body["input"]
            data = {"answers": {k: {"noul": 0.95 if hit and "granola" in q["instructions"].split(" Their agent")[0] else 0.1}
                                for k, q in json_body["questions"].items()}}
        elif "/threads/" in path:
            data = {"messages": [m for m in self.messages if m["thread_id"] == path.rsplit("/", 1)[1]]}
        else:
            data = {"messages": [{k: v for k, v in m.items() if k != "text"} for m in self.messages]}
        return type("R", (), {"json": lambda self: data})()


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.services, self.clock = Services(), [1_800_000_000.0]
        self.demo = Demo(self.services, db.connect(Path(tempfile.mkdtemp()) / "t.db"), now=lambda: self.clock[0])
        db.set_meta(self.demo.conn, "demo_inbox", INBOX)

    def seal(self, *rules):
        session = self.demo.seal(list(rules) or RULES[:2])["session"]
        return session, self.demo.mail_status(session)["code"]

    def test_uses_the_private_agents_check_and_threshold(self):
        session, _ = self.seal()
        result = self.demo.example(session, "groceries")
        self.assertEqual(result["hit"], RULES[0])
        self.assertGreaterEqual(result["scores"][0]["score"], engine.REMIND_AT)
        self.assertIsNone(self.demo.example(session, "soup")["hit"])

    def test_a_failed_check_is_never_shown_as_fine(self):
        session, _ = self.seal()
        self.services.down = True
        with self.assertRaises(GatewayError):
            self.demo.example(session, "groceries")

    def test_rejects_bad_rules_and_events(self):
        for rules in (None, "x", [], [1], ["ok"], ["a" * 241], [f"rule {i}" for i in range(MAX_RULES + 1)]):
            with self.assertRaises(DemoError):
                self.demo.seal(rules)
        with self.assertRaises(DemoError):
            self.demo.example(self.seal()[0], "nope")

    def test_visitors_cannot_use_each_others_or_expired_rules(self):
        session, _ = self.seal()
        with self.assertRaises(DemoError):
            self.demo.find("0" * 32)
        self.clock[0] += db.RULE_LIFETIME + 1
        with self.assertRaises(DemoError):
            self.demo.find(session)

    def test_a_real_email_finds_its_visitor_once_and_its_text_is_not_stored(self):
        session, code = self.seal()
        other, _ = self.seal()
        self.services.add(1, f"My order {code.lower()}", "granola and my private news")
        self.demo.check_mail(signal=True)
        self.demo.check_mail(signal=False)
        result = self.demo.mail_status(session)["result"]
        self.assertEqual((result["hit"], result["signaled"]), (RULES[0], self.clock[0]))
        self.assertIsNone(self.demo.mail_status(other)["result"])
        self.assertEqual(sum(c[0] == "gemini" for c in self.services.calls), 1)
        stored = " ".join(str(tuple(r)) for r in self.demo.conn.execute("SELECT * FROM demo_mail"))
        self.assertNotIn("private", stored)

    def test_email_without_a_live_code_is_never_opened(self):
        self.services.add(1, "hello")
        self.services.add(2, "ULY-AAAAAA")
        self.demo.check_mail(signal=True)
        self.assertFalse(any("/threads/" in path for _, _, path in self.services.calls))

    def test_a_failed_email_check_is_tried_again(self):
        session, code = self.seal()
        self.services.add(1, code)
        self.services.down = True
        self.demo.check_mail(signal=True)
        self.assertIsNone(self.demo.mail_status(session)["result"])
        self.services.down = False
        self.demo.check_mail(signal=False)
        self.assertIsNotNone(self.demo.mail_status(session)["result"])

    def test_only_reads_the_demo_inbox_and_never_sends(self):
        _, code = self.seal()
        self.services.add(1, code)
        self.demo.check_mail(signal=True)
        mail = [(method, path) for provider, method, path in self.services.calls if provider == "agentmail"]
        self.assertTrue(mail and all(m == "GET" and p.startswith(f"v0/inboxes/{INBOX}/") for m, p in mail))

    def test_every_source_we_watch_has_an_example(self):
        self.assertEqual({source for source, _, _ in EVENTS.values()}, {"Email", "Calendar", "Bank"})


if __name__ == "__main__":
    unittest.main()
