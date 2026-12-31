"""A small deterministic HTTP server for offline RFHTTPX acceptance tests.

Routes (all answer on 127.0.0.1 and nothing leaves the machine):

- ``/json``           a fixed JSON document with nested objects and a list
- ``/text``           plain text ``hello world``
- ``/xml``            a small XML document
- ``/soap``           POST; a SOAP 1.1 reply for ``GetUser``, a 1.1 fault for ``Boom``, a 1.2 fault for ``Boom12``
- ``/empty``          204 with no body
- ``/status/<n>``     answers with status ``n``
- ``/headers``        sets ``X-Trace``, ``Content-Language`` and two cookies
- ``/redirect``       302 to ``/json``
- ``/hop/<n>``        301 to ``/hop/<n-1>``, then 302 to ``/json`` at ``/hop/0``
- ``/cookies/attrs``  two cookies with Path, Max-Age, HttpOnly, Secure, SameSite, Domain and Expires
- ``/links``          two ``Link`` headers
- ``/blob``           256 binary bytes, ``0x00`` to ``0xff``
- ``/slow?ms=<n>``    waits ``n`` milliseconds, then answers 200
- ``/flaky/<key>?fail=<n>``  503 for the first ``n`` calls with that key, then 200
- ``/limited/<key>?fail=<n>``  429 with ``Retry-After: 1`` for the first ``n`` calls, then 200
- ``/job/<key>?after=<n>``  JSON ``{"status": "PENDING"}`` for ``n`` calls, then ``{"status": "DONE"}``
- ``/race/<key>/claim?stock=<n>``  200 for the first ``n`` claims, 409 after (safe under concurrency)
- ``/race/<key>/naive``  POST; reads, pauses, then writes a counter (loses updates under concurrency); ``/race/<key>/count`` reads it
- ``/limit/<key>?max=<n>``  200 with ``X-RateLimit-*`` for ``n`` calls, then 429 with ``Retry-After: 2``
- ``/pages/<style>``  seven items in pages of three: ``link``, ``next``, ``cursor``, ``page``, ``offset``; plus
  ``loop`` (repeats a cursor), ``host`` (links to another host) and ``endless`` (never ends)
- ``/things``         POST creates, ``/things/<id>`` GET and DELETE, ``/things/stuck`` DELETE fails; ``GET /things`` lists
- ``/oauth/token[?ttl=<s>]``  OAuth 2.0 token endpoint: client ``cid`` / ``csecret`` (Basic or form); grants
  ``client_credentials``, ``password`` (``ann`` / ``pw``) and ``refresh_token`` (``seed-refresh``, then rotated)
- ``/oauth/protected``  200 only with a bearer token this server issued and has not revoked
- ``/oauth/revoke``     forgets every issued token; ``/oauth/stats`` counts tokens issued so far
- ``/hmac``             POST; 200 only if ``X-Signature`` is the hex HMAC-SHA256 of the body with ``hook-secret``
- ``/hmac/v2``          POST; ``X-Hub-Signature: t=<ts>,v1=<hmac of "<ts>.<body>">``
- ``/sigv4``            echoes the AWS SigV4 ``Authorization``, ``x-amz-date`` and security token headers
- ``/shop/...``       a small shop API described by ``fixtures/shop_openapi.yaml`` (``/shop/drift`` and
  ``/shop/rogue`` break the description on purpose)
- ``/echo``           any method; returns method, path, query, headers and body as JSON
- ``/basic``          200 only with ``Authorization: Basic dXNlcjpzZWNyZXQ=`` (user / secret)
- ``/bearer``         200 only with ``Authorization: Bearer good-token``
- ``/apikey``         200 only with ``X-API-Key: good-key``
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from robot.api.deco import keyword, library

DOCUMENT = {
    "id": 7,
    "name": "Ada",
    "active": True,
    "score": 4.5,
    "nothing": None,
    "tags": ["red", "green"],
    "address": {"city": "Ottawa", "zip": "K1A 0B1"},
    "items": [{"sku": "A1", "price": 10}, {"sku": "B2", "price": 25}],
}
SOAP_OK = """<?xml version="1.0"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" xmlns:u="urn:users">
  <soap:Body><u:GetUserResponse><u:Name>Alice</u:Name><u:Age>30</u:Age>
    <u:Role id="r1">admin</u:Role><u:Role id="r2">auditor</u:Role></u:GetUserResponse></soap:Body>
</soap:Envelope>"""
SOAP_FAULT_11 = """<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><s:Fault>
<faultcode>s:Client</faultcode><faultstring>Invalid account</faultstring>
<detail><code>E42</code></detail></s:Fault></s:Body></s:Envelope>"""
SOAP_FAULT_12 = """<env:Envelope xmlns:env="http://www.w3.org/2003/05/soap-envelope"><env:Body><env:Fault>
<env:Code><env:Value>env:Sender</env:Value></env:Code>
<env:Reason><env:Text xml:lang="en">Bad input</env:Text></env:Reason></env:Fault></env:Body></env:Envelope>"""
XML = "<order id='9'><line sku='A1'>2</line><line sku='B2'>5</line></order>"


class _Server(ThreadingHTTPServer):
    request_queue_size = 256  # a burst of simultaneous connections must not be refused
    daemon_threads = True


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    counts: dict[str, int] = {}
    guard = threading.Lock()
    things: dict[int, dict] = {}
    next_thing = 1
    tokens: set[str] = set()
    refresh_tokens: set[str] = {"seed-refresh"}
    issued = 0

    def log_message(self, *_args) -> None:  # keep test output quiet
        pass

    def _send(self, status: int, body: bytes = b"", kind: str = "text/plain", extra=()) -> None:
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(0 if status == 204 else len(body)))
        for name, value in extra:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD" and status != 204:
            self.wfile.write(body)

    def _json(self, status: int, payload, extra=()) -> None:
        self._send(status, json.dumps(payload).encode(), "application/json", extra)

    def _token(self, query, body: bytes, auth: str) -> None:
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        client = form.get("client_id", ""), form.get("client_secret", "")
        if auth.startswith("Basic "):
            user, _, password = base64.b64decode(auth[6:]).decode().partition(":")
            client = user, password
        grant = form.get("grant_type", "")
        cls = type(self)
        if client[0] != "cid" or (client[1] != "csecret" and grant == "client_credentials"):
            self._json(
                401,
                {"error": "invalid_client", "error_description": "client authentication failed"},
            )
            return
        if grant == "password" and (form.get("username"), form.get("password")) != ("ann", "pw"):
            self._json(400, {"error": "invalid_grant", "error_description": "bad user or password"})
            return
        if grant == "refresh_token":
            if form.get("refresh_token") not in cls.refresh_tokens:
                self._json(
                    400, {"error": "invalid_grant", "error_description": "unknown refresh token"}
                )
                return
            cls.refresh_tokens.discard(form["refresh_token"])
        elif grant not in ("client_credentials", "password"):
            self._json(400, {"error": "unsupported_grant_type"})
            return
        cls.issued += 1
        token = "tok-" + secrets.token_hex(6)
        refresh = "ref-" + secrets.token_hex(6)
        cls.tokens.add(token)
        cls.refresh_tokens.add(refresh)
        self._json(
            200,
            {
                "access_token": token,
                "token_type": "Bearer",
                "expires_in": int(query.get("ttl", ["3600"])[0]),
                "refresh_token": refresh,
            },
        )

    def _shop(self, path: str, body: bytes) -> None:
        items = [
            {"id": 1, "name": "Pen", "price": 1.5, "note": None},
            {"id": 2, "name": "Ink", "price": 7.25},
        ]
        if path == "/items" and self.command == "GET":
            self._json(200, items, [("X-Total", "2")])
        elif path == "/items" and self.command == "POST":
            made = json.loads(body or b"{}")
            self._json(201, {"id": 3, "price": 0, **made})
        elif path.startswith("/items/"):
            wanted = path.rsplit("/", 1)[1]
            found = next((i for i in items if str(i["id"]) == wanted), None)
            if found:
                self._json(200, found)
            else:
                self._send(
                    404,
                    json.dumps({"title": "Not found", "status": 404}).encode(),
                    "application/problem+json",
                )
        elif path == "/drift":
            self._json(200, [{"id": "1", "name": "Pen"}, {"id": 2, "name": 5, "price": 1}])
        elif path == "/rogue":
            self._json(200, {"surprise": True})
        else:
            self._send(404, b"no such shop route")

    def _pages(self, style: str, query) -> None:
        items = list(range(1, 8))
        size = int(query.get("limit", ["3"])[0])
        if style == "link":
            page = int(query.get("page", ["1"])[0])
            chunk = items[(page - 1) * 3 : page * 3]
            more = page * 3 < len(items)
            extra = [
                (
                    "Link",
                    f'</pages/link?page={page + 1}>; rel="next", </pages/link?page=3>; rel="last"',
                )
            ]
            self._json(200, chunk, extra if more else [])
        elif style == "next":
            page = int(query.get("page", ["1"])[0])
            more = page * 3 < len(items)
            self._json(
                200,
                {
                    "data": items[(page - 1) * 3 : page * 3],
                    "links": {"next": f"/pages/next?page={page + 1}" if more else None},
                },
            )
        elif style == "cursor":
            start = int(query.get("cursor", ["0"])[0])
            nxt = start + 3
            self._json(
                200,
                {
                    "results": items[start:nxt],
                    "meta": {"next": str(nxt) if nxt < len(items) else None},
                },
            )
        elif style == "page":
            page = int(query.get("page", ["1"])[0])
            self._json(200, {"data": items[(page - 1) * size : page * size]})
        elif style == "offset":
            start = int(query.get("offset", ["0"])[0])
            self._json(200, {"data": items[start : start + size]})
        elif style == "loop":
            self._json(200, {"results": [1], "next": "same"})
        elif style == "host":
            self._json(200, [1], [("Link", '<http://elsewhere.invalid/steal>; rel="next"')])
        elif style == "endless":
            self._json(200, [1], [("Link", '</pages/endless>; rel="next"')])
        else:
            self._send(404, b"no such pages route")

    def _things(self, path: str, body: bytes) -> None:
        cls = type(self)
        if path == "/things" and self.command == "POST":
            with self.guard:
                number = cls.next_thing
                cls.next_thing += 1
                cls.things[number] = json.loads(body or b"{}")
            self._json(201, {"id": number})
        elif path == "/things":
            self._json(200, [{"id": k, **v} for k, v in cls.things.items()])
        else:
            key = path.rsplit("/", 1)[1]
            if key == "stuck":
                self._send(500, b"cannot delete")
            elif not key.isdigit() or int(key) not in cls.things:
                self._send(404, b"gone")
            elif self.command == "DELETE":
                del cls.things[int(key)]
                self._send(204)
            else:
                self._json(200, {"id": int(key), **cls.things[int(key)]})

    def _handle(self) -> None:
        parts = urlsplit(self.path)
        query = parse_qs(parts.query)
        path = parts.path
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        auth = self.headers.get("Authorization", "")

        if path == "/json":
            self._json(200, DOCUMENT)
        elif path == "/text":
            self._send(200, b"hello world")
        elif path == "/xml":
            self._send(200, XML.encode(), "application/xml")
        elif path == "/soap" and self.command == "POST":
            if b"Boom12" in body:
                self._send(500, SOAP_FAULT_12.encode(), "application/soap+xml")
            elif b"Boom" in body:
                self._send(500, SOAP_FAULT_11.encode(), "text/xml")
            else:
                self._send(200, SOAP_OK.encode(), "text/xml; charset=utf-8")
        elif path == "/empty":
            self._send(204)
        elif path.startswith("/status/"):
            self._send(int(path.rsplit("/", 1)[1]), b"status")
        elif path == "/headers":
            self._send(
                200,
                b"ok",
                extra=[
                    ("X-Trace", "abc-123"),
                    ("Content-Language", "en"),
                    ("Set-Cookie", "session=s3cr3t; Path=/"),
                    ("Set-Cookie", "theme=dark; Path=/"),
                ],
            )
        elif path == "/redirect":
            self._send(302, extra=[("Location", "/json")])
        elif path.startswith("/hop/"):
            left = int(path.rsplit("/", 1)[1])
            where = f"/hop/{left - 1}" if left > 0 else "/json"
            self._send(301 if left > 0 else 302, extra=[("Location", where)])
        elif path == "/cookies/attrs":
            self._send(
                200,
                b"ok",
                extra=[
                    (
                        "Set-Cookie",
                        "sid=abc123; Path=/; Max-Age=3600; HttpOnly; Secure; SameSite=Strict",
                    ),
                    (
                        "Set-Cookie",
                        "pref=dark; Domain=example.com; Expires=Wed, 21 Oct 2026 07:28:00 GMT",
                    ),
                ],
            )
        elif path == "/links":
            self._send(200, b"ok", extra=[("Link", "</a>; rel=next"), ("Link", "</b>; rel=prev")])
        elif path == "/blob":
            self._send(200, bytes(range(256)), "application/octet-stream")
        elif path == "/slow":
            time.sleep(int(query.get("ms", ["0"])[0]) / 1000)
            self._send(200, b"slow")
        elif path.startswith("/flaky/"):
            key = path.rsplit("/", 1)[1]
            self.counts[key] = self.counts.get(key, 0) + 1
            fails = int(query.get("fail", ["1"])[0])
            self._send(
                503 if self.counts[key] <= fails else 200, f"call {self.counts[key]}".encode()
            )
        elif path.startswith("/pages/"):
            self._pages(path.rsplit("/", 1)[1], query)
        elif path == "/things" or path.startswith("/things/"):
            self._things(path, body)
        elif path.startswith("/race/"):
            _, _, key, action = path.split("/", 3)
            if action == "claim":
                with self.guard:
                    self.counts[key] = self.counts.get(key, 0) + 1
                    taken = self.counts[key]
                stock = int(query.get("stock", ["1"])[0])
                self._json(200 if taken <= stock else 409, {"claim": taken, "stock": stock})
            elif action == "naive":
                seen = self.counts.get(key, 0)
                time.sleep(0.02)
                self.counts[key] = seen + 1
                self._json(200, {"count": seen + 1})
            else:
                self._json(200, {"count": self.counts.get(key, 0)})
        elif path.startswith("/limit/"):
            key = path.rsplit("/", 1)[1]
            with self.guard:
                self.counts[key] = self.counts.get(key, 0) + 1
                used = self.counts[key]
            allowed = int(query.get("max", ["5"])[0])
            extra = [
                ("X-RateLimit-Limit", str(allowed)),
                ("X-RateLimit-Remaining", str(max(allowed - used, 0))),
                ("X-RateLimit-Reset", "30"),
            ]
            if used > allowed:
                extra.append(("Retry-After", "2"))
            self._send(
                200 if used <= allowed else 429,
                b"ok" if used <= allowed else b"slow down",
                extra=extra,
            )
        elif path.startswith("/limited/"):
            key = path.rsplit("/", 1)[1]
            self.counts[key] = self.counts.get(key, 0) + 1
            if self.counts[key] <= int(query.get("fail", ["1"])[0]):
                self._send(429, b"slow down", extra=[("Retry-After", "1")])
            else:
                self._send(200, b"ok")
        elif path.startswith("/job/"):
            key = path.rsplit("/", 1)[1]
            self.counts[key] = self.counts.get(key, 0) + 1
            done = self.counts[key] > int(query.get("after", ["2"])[0])
            self._json(200, {"status": "DONE" if done else "PENDING", "calls": self.counts[key]})
        elif path == "/oauth/token":
            self._token(query, body, auth)
        elif path == "/oauth/protected":
            ok = auth.startswith("Bearer ") and auth[7:] in self.tokens
            self._send(200 if ok else 401, b"protected")
        elif path == "/oauth/revoke":
            self.tokens.clear()
            self._send(200, b"revoked")
        elif path == "/oauth/stats":
            self._json(200, {"issued": type(self).issued})
        elif path == "/hmac":
            want = hmac.new(b"hook-secret", body, hashlib.sha256).hexdigest()
            self._send(200 if self.headers.get("X-Signature") == want else 401, b"hmac")
        elif path == "/hmac/v2":
            fields = dict(
                p.split("=", 1)
                for p in self.headers.get("X-Hub-Signature", "").split(",")
                if "=" in p
            )
            want = hmac.new(
                b"hook-secret", f"{fields.get('t', '')}.".encode() + body, hashlib.sha256
            ).hexdigest()
            self._send(200 if fields.get("v1") == want else 401, b"hmac2")
        elif path == "/sigv4":
            self._json(
                200,
                {
                    "authorization": auth,
                    "date": self.headers.get("x-amz-date", ""),
                    "token": self.headers.get("x-amz-security-token", ""),
                },
            )
        elif path == "/basic":
            self._send(200 if auth == "Basic dXNlcjpzZWNyZXQ=" else 401, b"basic")
        elif path == "/bearer":
            self._send(200 if auth == "Bearer good-token" else 401, b"bearer")
        elif path == "/apikey":
            self._send(200 if self.headers.get("X-API-Key") == "good-key" else 401, b"key")
        elif path.startswith("/shop/"):
            self._shop(path[len("/shop") :], body)
        elif path == "/echo":
            self._json(
                200,
                {
                    "method": self.command,
                    "path": path,
                    "query": {k: v if len(v) > 1 else v[0] for k, v in query.items()},
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body.decode("utf-8", "replace"),
                },
            )
        else:
            self._send(404, b"no such route")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle


@library(scope="GLOBAL")
class HttpFixtureServer:
    """Starts and stops the fixture server for a suite."""

    def __init__(self) -> None:
        self._server: _Server | None = None

    @keyword("Start Fixture Server")
    def start_fixture_server(self) -> str:
        """Start the server on a free local port and return its base URL."""
        if self._server is None:
            _Handler.counts = {}
            _Handler.things = {}
            _Handler.next_thing = 1
            _Handler.tokens = set()
            _Handler.refresh_tokens = {"seed-refresh"}
            _Handler.issued = 0
            self._server = _Server(("127.0.0.1", 0), _Handler)
            self._server.daemon_threads = True
            threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    @keyword("Stop Fixture Server")
    def stop_fixture_server(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
