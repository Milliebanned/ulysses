import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from ulysses import db, home, setup
from ulysses.agent import Agent
from ulysses.gateway import GatewayError

URL = "https://mine.example"


class Services:
    """Pretend connectors. `on` lists the ones the person has added."""

    def __init__(self):
        self.on, self.calls, self.hook, self.messages = set(), [], "", []
        self.feed = "BEGIN:VCALENDAR\r\nEND:VCALENDAR"
        self.refuse = False

    def connections(self, refresh=False):
        return [{"provider": "custom_api" if n in ("telegram", "calendar") else n, "display_name": n} for n in self.on]

    def request(self, provider, path, method="GET", *, name=None, json_body=None, **k):
        if (name or provider) not in self.on:
            raise LookupError
        if self.refuse:
            raise GatewayError(401, "secret details", path)
        self.calls.append((name or provider, path, json_body))
        data = {"getMe": {"result": {"username": "my_bot"}}, "getWebhookInfo": {"result": {"url": self.hook}},
                "v0/inboxes": {"inbox_id": "new@agentmail.to"}, "banking/transactions?limit=200": {"transactions": []},
                }.get(path, {"messages": self.messages})
        return type("R", (), {"json": lambda self: data, "body": self.feed.encode()})()


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.services, self.clock = Services(), [1_800_000_000.0]
        self.agent = Agent(self.services, db.connect(Path(tempfile.mkdtemp()) / "t.db"),
                           make_checkpoint=lambda c: "v1", now=lambda: self.clock[0])
        for key, value in {"url": URL, "sprite_name": "mine", "telegram_secret": "tg", "bell_secret": "bell"}.items():
            self.agent.set(key, value)

    def connect(self, step, **body):
        return setup.connect(self.agent, step, body)

    def test_a_missing_connector_is_explained_and_nothing_turns_on(self):
        for step in ("gemini", "telegram", "email", "calendar", "bank"):
            with self.assertRaisesRegex(setup.SetupError, "can't see that connector"):
                self.connect(step)
        s = setup.state(self.agent)
        self.assertFalse(any(s[k] for k in ("gemini", "telegram", "inbox", "calendar", "bank")))

    def test_a_service_error_is_explained_without_its_details(self):
        self.services.on, self.services.refuse = {"gemini"}, True
        with self.assertRaises(setup.SetupError) as caught:
            self.connect("gemini")
        self.assertIn("401", str(caught.exception))
        self.assertNotIn("secret details", str(caught.exception))

    def test_telegram_gives_a_link_that_only_its_new_owner_can_use_once(self):
        self.services.on = {"telegram"}
        self.connect("telegram")
        link = setup.state(self.agent)["start_link"]
        code = link.split("?start=")[1]
        self.assertTrue(link.startswith("https://t.me/my_bot?start="))
        self.agent.on_telegram({"update_id": 1, "message": {
            "text": f"/start {code}", "from": {"id": 5}, "chat": {"id": 5, "type": "private"}}})
        s = setup.state(self.agent)
        self.assertTrue(s["owner"])
        self.assertIsNone(s["start_link"])

    def test_will_not_take_over_a_bot_used_by_something_else(self):
        self.services.on, self.services.hook = {"telegram"}, "https://other.example/hook"
        with self.assertRaisesRegex(setup.SetupError, "already used"):
            self.connect("telegram")
        self.assertNotIn("setWebhook", [path for _, path, _ in self.services.calls])

    def test_email_always_gets_one_new_inbox(self):
        self.services.on = {"agentmail"}
        self.connect("email")
        self.connect("email")
        self.assertEqual([path for _, path, _ in self.services.calls], ["v0/inboxes"])
        self.assertEqual(setup.state(self.agent)["bell"], URL + "/bell/bell")

    def test_gmail_code_must_come_from_google_and_only_digits_are_shown(self):
        self.services.on = {"agentmail"}
        self.connect("email")
        fake = {"subject": "(#111111111) Gmail", "preview": "", "labels": ["received"]}
        self.services.messages = [{**fake, "from": "forwarding-noreply@google.com <x@evil.example>"},
                                  {**fake, "from": "x@evil.example"},
                                  {**fake, "from": "forwarding-noreply@google.com", "labels": ["unauthenticated"]}]
        with self.assertRaises(setup.SetupError):
            self.connect("gmail")
        self.services.messages.append({"from": "Gmail Team <forwarding-noreply@google.com>", "labels": ["received"],
                                       "subject": "(#123456789) Gmail Forwarding Confirmation", "preview": "click evil"})
        self.assertEqual(self.connect("gmail"), {"code": "123456789"})

    def test_calendar_turns_on_only_if_it_is_really_a_calendar(self):
        self.services.on, self.services.feed = {"calendar"}, "<html>Sign in</html>"
        with self.assertRaisesRegex(setup.SetupError, "isn't a calendar"):
            self.connect("calendar")
        self.assertFalse(setup.state(self.agent)["calendar"])
        self.services.feed = "BEGIN:VCALENDAR\r\nEND:VCALENDAR"
        self.assertEqual(self.connect("calendar"), {"upcoming": 0})

    def test_the_installers_inbox_is_used_only_if_it_can_be_read(self):
        with self.assertRaises(LookupError):
            setup.use_inbox(self.agent, "mine@agentmail.to")
        self.assertEqual(setup.done(self.agent), [])
        self.services.on = {"agentmail"}
        setup.use_inbox(self.agent, "mine@agentmail.to")
        setup.use_inbox(self.agent, "other@agentmail.to")  # never replaces one that's in use
        self.assertEqual((self.agent.get("inbox"), setup.done(self.agent)), ("mine@agentmail.to", ["email"]))

    def test_rejects_a_bad_time_zone(self):
        for name in (None, "Nowhere/Land", "../../etc/passwd"):
            with self.assertRaises(setup.SetupError):
                self.connect("timezone", name=name)

    def test_setup_data_needs_an_unexpired_key(self):
        old, home.AGENT = home.AGENT, self.agent
        server = ThreadingHTTPServer(("127.0.0.1", 0), type("Quiet", (home.Handler,), {"log_message": lambda *a: None}))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(setattr, home, "AGENT", old)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def call(path, key=None, data=None):
            req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", data=data,
                                         headers={"X-Setup-Key": key} if key else {})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, e.read()

        key = setup.new_link(self.agent).split("#")[1]
        self.assertEqual(call("/setup")[0], 200)
        self.assertEqual([call("/api/setup")[0], call("/api/setup", "wrong")[0]], [404, 404])
        self.assertEqual(call("/api/setup/timezone", "wrong", b'{"name": "UTC"}')[0], 404)
        status, body = call("/api/setup", key)
        self.assertEqual((status, json.loads(body)["sprite"]), (200, "mine"))
        self.assertEqual(call("/api/setup/timezone", key, b'{"name": "UTC"}')[0], 200)
        self.assertEqual([call("/bell/wrong", data=b"")[0], call("/tick/bell", data=b"")[0]], [404, 200])
        self.assertFalse(setup.state(self.agent)["bell_rang"])  # the timer isn't the email signal
        self.clock[0] += setup.LINK_SECONDS + 1
        self.assertEqual(call("/api/setup", key)[0], 404)


if __name__ == "__main__":
    unittest.main()
