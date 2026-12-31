"""Signing a request: AWS Signature Version 4, and a configurable HMAC signature header.

Both are ``httpx2.Auth`` objects, so they see the finished request (URL, headers and body) and
add what the service checks. Neither keeps the secret anywhere but in memory.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import string
import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import quote, unquote

import httpx2

ALGORITHMS = ("sha1", "sha256", "sha384", "sha512")
ENCODINGS = ("hex", "base64", "base64url")
FIELDS = {"method", "path", "query", "url", "host", "body", "timestamp", "nonce"}
UNSIGNED = "UNSIGNED-PAYLOAD"


def _body(request: httpx2.Request) -> bytes | None:
    """The body bytes, or ``None`` for a stream (a file upload) that must not be read."""
    try:
        return request.content
    except httpx2.RequestNotRead:
        return None


# ── AWS Signature Version 4 ───────────────────────────────────────────────────


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def _encode(value: str) -> str:
    return quote(value, safe="-_.~")


class SigV4Auth(httpx2.Auth):
    requires_request_body = True

    def __init__(
        self,
        access_key: str,
        secret_key: str,
        region: str,
        service: str,
        session_token: str | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._access_key = access_key
        self._secret_key = secret_key
        self._region = region
        self._service = service
        self._token = session_token
        self._now = now

    def _canonical_path(self, request: httpx2.Request) -> str:
        path = unquote(request.url.raw_path.decode().split("?", 1)[0]) or "/"
        once = quote(path, safe="/~")
        return once if self._service == "s3" else quote(once, safe="/~")

    def _canonical_query(self, request: httpx2.Request) -> str:
        pairs = sorted((_encode(k), _encode(v)) for k, v in request.url.params.multi_items())
        return "&".join(f"{k}={v}" for k, v in pairs)

    def auth_flow(self, request: httpx2.Request):
        moment = self._now().astimezone(UTC)
        stamp = moment.strftime("%Y%m%dT%H%M%SZ")
        day = stamp[:8]
        body = _body(request)
        payload = hashlib.sha256(body).hexdigest() if body is not None else UNSIGNED

        request.headers["x-amz-date"] = stamp
        if self._token:
            request.headers["x-amz-security-token"] = self._token
        if self._service == "s3" or body is None:
            request.headers["x-amz-content-sha256"] = payload

        signed = {
            name: " ".join(value.split())
            for name, value in ((k.lower(), v) for k, v in request.headers.items())
            if name in ("host", "content-type", "content-md5") or name.startswith("x-amz-")
        }
        names = ";".join(sorted(signed))
        canonical = "\n".join(
            [
                request.method,
                self._canonical_path(request),
                self._canonical_query(request),
                "".join(f"{k}:{signed[k]}\n" for k in sorted(signed)),
                names,
                payload,
            ]
        )
        scope = f"{day}/{self._region}/{self._service}/aws4_request"
        to_sign = "\n".join(
            ["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()]
        )
        key = _hmac(
            _hmac(
                _hmac(_hmac(f"AWS4{self._secret_key}".encode(), day), self._region), self._service
            ),
            "aws4_request",
        )
        signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
        request.headers["Authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self._access_key}/{scope}, "
            f"SignedHeaders={names}, Signature={signature}"
        )
        yield request


# ── HMAC signature header ─────────────────────────────────────────────────────


def check_template(
    where: str, name: str, text: str, allowed: frozenset[str] | set[str] = frozenset(FIELDS)
) -> None:
    """Every ``{field}`` in a template must be one this library knows."""
    try:
        used = {field for _, field, _, _ in string.Formatter().parse(text) if field is not None}
    except ValueError as exc:
        raise ValueError(f"{where}: {name} is not a valid template ({exc}).") from exc
    unknown = sorted(used - set(allowed))
    if unknown:
        raise ValueError(
            f"{where}: {name} uses {{{'}, {'.join(unknown)}}}, which is not a field. "
            f"Use: {', '.join('{' + f + '}' for f in sorted(allowed))}."
        )


class HmacAuth(httpx2.Auth):
    requires_request_body = True

    def __init__(
        self,
        secret: str,
        header: str = "X-Signature",
        algorithm: str = "sha256",
        message: str = "{body}",
        encoding: str = "hex",
        header_format: str = "{signature}",
        timestamp_header: str | None = None,
        nonce_header: str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._secret = secret.encode()
        self._header = header
        self._algorithm = algorithm
        self._message = message
        self._encoding = encoding
        self._header_format = header_format
        self._timestamp_header = timestamp_header
        self._nonce_header = nonce_header
        self._clock = clock

    def _encode(self, digest: bytes) -> str:
        if self._encoding == "hex":
            return digest.hex()
        if self._encoding == "base64":
            return base64.b64encode(digest).decode()
        return base64.urlsafe_b64encode(digest).decode()

    def auth_flow(self, request: httpx2.Request):
        body = _body(request)
        if body is None:
            raise ValueError(
                "HMAC signing needs the whole body, and this request's body is a stream."
            )
        timestamp = str(int(self._clock()))
        nonce = secrets.token_hex(8)
        url = request.url
        fields = {
            "method": request.method,
            "path": url.path,
            "query": url.query.decode(),
            "url": url.raw_path.decode(),
            "host": request.headers.get("host", url.netloc.decode()),
            "body": body.decode("utf-8", "surrogateescape"),
            "timestamp": timestamp,
            "nonce": nonce,
        }
        text = self._message.format(**fields)
        digest = hmac.new(
            self._secret, text.encode("utf-8", "surrogateescape"), getattr(hashlib, self._algorithm)
        ).digest()
        if self._timestamp_header:
            request.headers[self._timestamp_header] = timestamp
        if self._nonce_header:
            request.headers[self._nonce_header] = nonce
        request.headers[self._header] = self._header_format.format(
            signature=self._encode(digest), timestamp=timestamp, nonce=nonce
        )
        yield request
