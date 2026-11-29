import json
import unittest

from ulysses.gateway import Gateway, check_headers, find, multipart

LIST = {
    "connections": [
        {"provider": "gemini", "display_name": "Google Gemini",
         "gateway_base_url": "https://api.sprites.dev/v1/gateway/gemini/abc"},
        {"provider": "custom_api", "display_name": "telegram",
         "gateway_base_url": "https://api.sprites.dev/v1/gateway/custom_api/tg1"},
    ]
}


class FakeResp:
    def __init__(self, body, status=200):
        self._b = json.dumps(body).encode()
        self.status = status
        self.headers = {"Content-Type": "application/json"}

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Recorder:
    def __init__(self):
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        if req.full_url.endswith("/list"):
            return FakeResp(LIST)
        return FakeResp({"ok": True})


class GatewayTests(unittest.TestCase):
    def test_never_sends_an_authorization_header(self):
        rec = Recorder()
        gw = Gateway(opener=rec)
        gw.request("gemini", "v1beta/models", json_body={"x": 1})
        for req in rec.requests:
            sent = {name.lower() for name, _ in req.header_items()}
            self.assertNotIn("authorization", sent)
            self.assertNotIn("x-api-key", sent)

    def test_refuses_credential_headers(self):
        for h in ("Authorization", "x-api-key", "X-Goog-Api-Key", "Cookie"):
            with self.assertRaises(ValueError):
                check_headers({h: "secret"})

    def test_finds_custom_api_by_name(self):
        gw = Gateway(opener=Recorder())
        self.assertTrue(gw.base_url("custom_api", "telegram").endswith("/custom_api/tg1"))
        with self.assertRaises(LookupError):
            gw.base_url("custom_api", "nope")

    def test_prefers_this_ulysses_own_connector(self):
        def conn(name):
            return {"provider": "custom_api", "display_name": name}
        both = [conn("telegram"), conn("calendar"), conn("telegram-my-ulysses")]
        self.assertEqual(find(both, "custom_api", "telegram")["display_name"], "telegram-my-ulysses")
        self.assertEqual(find(both[:2], "custom_api", "telegram")["display_name"], "telegram")
        self.assertIsNone(find([conn("telegrams")], "custom_api", "telegram"))

    def test_url_is_built_from_discovered_base(self):
        rec = Recorder()
        Gateway(opener=rec).request("gemini", "/v1beta/models")
        self.assertEqual(rec.requests[-1].full_url,
                         "https://api.sprites.dev/v1/gateway/gemini/abc/v1beta/models")

    def test_multipart_puts_fields_before_files(self):
        body, ctype = multipart({"attributes": "{}"}, {"file": ("a.txt", b"hi", "text/plain")})
        self.assertIn("multipart/form-data; boundary=", ctype)
        self.assertLess(body.index(b'name="attributes"'), body.index(b'name="file"'))


if __name__ == "__main__":
    unittest.main()
