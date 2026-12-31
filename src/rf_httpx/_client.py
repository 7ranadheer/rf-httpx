"""The one place that builds the httpx2 client every RFHTTPX call goes through."""

from __future__ import annotations

import ssl
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2

from ._redaction import is_credential_name

DEFAULT_TIMEOUT = 30.0
_TIMEOUT_PARTS = ("timeout", "connect", "read", "write", "pool")


def to_timeout(value: Any, default: float = DEFAULT_TIMEOUT) -> httpx2.Timeout:
    """A timeout from seconds, a Robot time such as ``5s``, or ``{connect: 2, read: 10}``.

    ``None`` means the library default. Every number must be above zero.
    """
    if value is None:
        return httpx2.Timeout(default)
    if isinstance(value, httpx2.Timeout):
        return value
    if isinstance(value, dict):
        unknown = sorted(set(value) - set(_TIMEOUT_PARTS))
        if unknown or not value:
            raise ValueError(
                f"timeout dictionary keys must be {', '.join(_TIMEOUT_PARTS)}; got {unknown or 'none'}."
            )
        parts = {name: seconds(part, f"timeout[{name}]") for name, part in value.items()}
        base = parts.pop("timeout", default)
        return httpx2.Timeout(base, **parts)
    return httpx2.Timeout(seconds(value, "timeout"))


def seconds(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """Seconds from a number or a ``timedelta`` (Robot time text arrives as one), or a ValueError."""
    if isinstance(value, timedelta):
        value = value.total_seconds()
    low = 0 if allow_zero else 1e-12
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < low:
        above = "0 or more" if allow_zero else "above zero"
        raise ValueError(f"{name} must be a number of seconds {above}, got {value!r}.")
    return float(value)


_FALSE_WORDS = {"false", "no", "off", "none", "0"}
_TRUE_WORDS = {"true", "yes", "on", "1"}


def tls_settings(verify: Any, cert: Any) -> bool | ssl.SSLContext:
    """What httpx2 wants for ``verify``: a bool, or a context built from a CA file and client cert.

    ``verify`` may be ``True`` (the system trust store), ``False``, or the path of a CA bundle.
    ``cert`` may be a combined PEM path or a ``(certificate, key)`` pair.
    """
    if isinstance(verify, str):
        # Robot passes `verify=False` as the text "False" when the type is `bool | str`.
        word = verify.strip().lower()
        if word in _FALSE_WORDS:
            verify = False
        elif word in _TRUE_WORDS:
            verify = True
    if isinstance(verify, bool) and cert is None:
        return verify
    if isinstance(verify, str):
        if not Path(verify).is_file():
            raise ValueError(
                f"verify={verify!r} is not a CA bundle file. "
                "Use True, False, or the path of a .pem file."
            )
        verify = ssl.create_default_context(cafile=verify)
    return httpx2.create_ssl_context(verify=verify, cert=cert)


def _upgrades_to_https(source: httpx2.URL, target: httpx2.URL) -> bool:
    """The same host moving from http to https, which keeps its credentials."""
    return (
        source.scheme == "http"
        and target.scheme == "https"
        and source.host == target.host
        and source.port in (None, 80)
        and target.port in (None, 443)
    )


class _Client(httpx2.Client):
    """An httpx2 client that does not carry credentials to another origin on a redirect.

    httpx2 drops only ``Authorization`` and ``Proxy-Authorization`` there. An API key header, an
    HMAC signature or any header the suite named with ``Mask Sensitive Names`` is dropped too.
    """

    def _redirect_headers(self, request: httpx2.Request, url: httpx2.URL, method: str):
        headers = super()._redirect_headers(request, url, method)
        if url.origin != request.url.origin and not _upgrades_to_https(request.url, url):
            for name in {key for key in headers if is_credential_name(key)}:
                del headers[name]
        return headers


def make_client(
    *,
    headers: dict | None = None,
    auth: Any = None,
    verify: Any = True,
    cert: Any = None,
    proxy: str | None = None,
    http2: bool = False,
    follow_redirects: bool = False,
    base_url: str = "",
    timeout: httpx2.Timeout | None = None,
    on_request: Callable[[httpx2.Request], None] | None = None,
    on_response: Callable[[httpx2.Response], None] | None = None,
    transport: httpx2.BaseTransport | None = None,
) -> httpx2.Client:
    """A client with the library's defaults: no redirects followed, a 30 s timeout, system CAs."""
    hooks: dict[str, list[Callable]] = {"request": [], "response": []}
    if on_request:
        hooks["request"].append(on_request)
    if on_response:
        hooks["response"].append(on_response)
    return _Client(
        base_url=base_url,
        headers=headers,
        auth=auth,
        verify=tls_settings(verify, cert),
        proxy=proxy,
        http2=http2,
        follow_redirects=follow_redirects,
        timeout=timeout or httpx2.Timeout(DEFAULT_TIMEOUT),
        event_hooks=hooks,
        transport=transport,
    )
