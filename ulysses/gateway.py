"""Talk to outside services through the Fly Sprites connector gateway.

Ulysses never holds an API key. Every outside call goes to
https://api.sprites.dev/v1/gateway/<provider>/<connection-id>/<path>, and the
gateway attaches the real credential on the way out. The gateway only accepts
calls that come from inside a Sprite the connector's access policy allows.

Connection IDs are discovered at runtime from GET /v1/gateway/list, so nothing
about the connectors is hard-coded either.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass

GATEWAY_ROOT = "https://api.sprites.dev/v1/gateway"

# Headers that would carry a credential. Ulysses refuses to send any of them:
# if one ever appears, something is wrong and the call must fail loudly.
FORBIDDEN_HEADERS = {
    "authorization",
    "proxy-authorization",
    "x-api-key",
    "api-key",
    "x-goog-api-key",
    "cookie",
}

RETRY_STATUSES = {429, 500, 502, 503, 504}


class GatewayError(Exception):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"gateway call failed: HTTP {status} for {url}: {body[:300]}")
        self.status = status
        self.body = body
        self.url = url


@dataclass
class Response:
    status: int
    body: bytes
    content_type: str

    def json(self):
        return json.loads(self.body) if self.body else None


def check_headers(headers: dict | None) -> dict:
    """Return a copy of headers, refusing any that would carry a credential."""
    headers = dict(headers or {})
    for name in headers:
        if name.lower() in FORBIDDEN_HEADERS:
            raise ValueError(
                f"refusing to send credential header {name!r}: "
                "Ulysses holds no keys; the Sprites gateway adds credentials"
            )
    return headers


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    """Build a multipart/form-data body. Fields are sent before files, in order
    (Box requires its `attributes` field to come before the file)."""
    boundary = "ulysses-" + uuid.uuid4().hex
    out = bytearray()
    for name, value in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode()
        out += str(value).encode() + b"\r\n"
    for name, (filename, data, ctype) in files.items():
        out += (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; "
            f"filename=\"{filename}\"\r\nContent-Type: {ctype}\r\n\r\n"
        ).encode()
        out += data + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


class Gateway:
    def __init__(self, root: str = GATEWAY_ROOT, opener=urllib.request.urlopen, list_ttl: float = 60.0):
        self.root = root.rstrip("/")
        self._open = opener
        self._list_ttl = list_ttl
        self._list_cache: dict | None = None
        self._list_at = 0.0

    # ---- discovery -------------------------------------------------------
    def connections(self, refresh: bool = False) -> list[dict]:
        if refresh or self._list_cache is None or time.time() - self._list_at > self._list_ttl:
            resp = self._send("GET", f"{self.root}/list", None, {}, timeout=30, retries=2)
            self._list_cache = resp.json() or {}
            self._list_at = time.time()
        return self._list_cache.get("connections", [])

    def base_url(self, provider: str, name: str | None = None) -> str:
        """Gateway base URL for a provider. `name` picks a Custom API connector
        by its display name (e.g. "telegram")."""
        for conn in self.connections():
            if conn.get("provider") != provider:
                continue
            if name is not None and (conn.get("display_name") or "").lower() != name.lower():
                continue
            return conn["gateway_base_url"].rstrip("/")
        label = f"{provider}:{name}" if name else provider
        raise LookupError(f"no connector {label!r} is available to this Sprite")

    def status(self) -> dict[str, bool]:
        """Which connectors Ulysses needs, and whether each is available."""
        wanted = {
            "gemini": ("gemini", None),
            "era": ("era", None),
            "agentmail": ("agentmail", None),
            "pinecone": ("pinecone", None),
            "box": ("box", None),
            "apify": ("apify", None),
            "deepgram": ("deepgram", None),
            "telegram": ("custom_api", "telegram"),
        }
        out = {}
        for label, (provider, name) in wanted.items():
            try:
                self.base_url(provider, name)
                out[label] = True
            except LookupError:
                out[label] = False
        return out

    # ---- requests --------------------------------------------------------
    def request(
        self,
        provider: str,
        path: str,
        method: str = "GET",
        *,
        name: str | None = None,
        json_body=None,
        data: bytes | None = None,
        headers: dict | None = None,
        timeout: float = 60,
        retries: int = 2,
    ) -> Response:
        headers = check_headers(headers)
        if json_body is not None:
            data = json.dumps(json_body).encode()
            headers.setdefault("Content-Type", "application/json")
        url = f"{self.base_url(provider, name)}/{path.lstrip('/')}"
        return self._send(method, url, data, headers, timeout=timeout, retries=retries)

    def _send(self, method, url, data, headers, *, timeout, retries) -> Response:
        check_headers(headers)
        attempt = 0
        while True:
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with self._open(req, timeout=timeout) as r:
                    return Response(r.status, r.read(), r.headers.get("Content-Type", ""))
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                if e.code in RETRY_STATUSES and attempt < retries:
                    attempt += 1
                    time.sleep(1.5 * attempt)
                    continue
                raise GatewayError(e.code, body, url) from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < retries:
                    attempt += 1
                    time.sleep(1.5 * attempt)
                    continue
                raise GatewayError(0, str(e), url) from None


gateway = Gateway()
