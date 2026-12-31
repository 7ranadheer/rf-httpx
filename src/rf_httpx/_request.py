"""Sending one request: retries, the status check and readable transport errors.

httpx2 builds the URL (against the client's ``base_url``), the body and its headers. This
module adds what it does not have: retries on a status, an ``expected_status`` guard, and
errors that name the call.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx2
from robot.api import logger

from ._body import Prepared
from ._client import seconds, to_timeout
from ._diagnostics import log_reproduction
from ._har import HarRecorder
from ._redaction import redact_json_text, safe_url
from ._retry import RetryPolicy, next_delay
from ._secrets import resolve_secret, reveal
from ._status import StatusSpec

_PREVIEW = 400


def check_retries(where: str, retries: Any, interval: Any) -> float:
    """Validate ``retries`` and ``retry_interval`` before anything is sent; the interval in seconds."""
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
        raise ValueError(f"{where}: retries must be a whole number, 0 or more, got {retries!r}.")
    try:
        return seconds(interval, "retry_interval", allow_zero=True)
    except ValueError as exc:
        raise ValueError(
            f"{where}: retry_interval must not be negative, got {interval!r}."
        ) from exc


def check_url(client: httpx2.Client, url: Any, method: str) -> None:
    """A path needs a client with a base URL; a full URL needs nothing."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError(
            f"[Http] {method}: the url is empty. Give a path such as /users, or a full URL."
        )
    try:
        relative = httpx2.URL(url.strip()).is_relative_url
    except httpx2.InvalidURL as exc:
        raise ValueError(f"[Http] {method} {safe_url(url)}: the URL is not valid ({exc}).") from exc
    if relative and not str(client.base_url):
        raise ValueError(
            f"[Http] {method} {safe_url(url)}: this is a path, not a full URL. "
            "Write the full URL (https://...), or create a client with Create HTTP Client "
            "and pass client=<name>."
        )


@dataclass
class Call:
    """Everything one request needs. The body is prepared per attempt, so a retry resends it."""

    method: str
    url: str
    prepare_body: Callable[[], Prepared]
    params: Mapping | None = None
    headers: Mapping | None = None
    cookies: Mapping | None = None
    auth: Any = None
    timeout: Any = None
    follow_redirects: bool | None = None
    expected: StatusSpec | None = None
    retries: int = 0
    retry_interval: float = 1.0
    trace: str = ""
    policy: RetryPolicy = field(default_factory=RetryPolicy)


def send(
    client: httpx2.Client, call: Call, har: Callable[[], HarRecorder | None]
) -> httpx2.Response:
    attempts = call.retries + 1
    expected = call.expected or StatusSpec("ANY")
    for attempt in range(1, attempts + 1):
        final = attempt == attempts
        t0 = time.monotonic()
        started = HarRecorder.now()
        url = call.url
        prepared = call.prepare_body()
        try:
            with _call_cookies(client, call.cookies, client.base_url.join(call.url.strip())):
                request = _build(client, call, prepared)
                url = str(request.url)
                response = client.send(request, **_send_options(call))
        except (httpx2.HTTPError, httpx2.InvalidURL) as exc:
            recorder = har()
            if recorder:
                recorder.failure(call.method, url, started, t0, exc)
            error = translate(
                exc,
                f"[Http] {call.method} {safe_url(url)}",
                call.timeout,
                attempt if attempts > 1 else 0,
            )
            if final:
                raise error from exc
            _wait(call, url, attempt, attempts, error)
            continue
        finally:
            prepared.close()
        response.elapsed_ms = (time.monotonic() - t0) * 1000  # type: ignore[attr-defined]
        where = f"[Http] {call.method} {safe_url(url)}"
        trace = f" [{call.trace}]" if call.trace else ""
        logger.info(f"{where} → {response.status_code} ({response.elapsed_ms:.0f} ms){trace}")  # type: ignore[attr-defined]
        if response.status_code in expected:
            return response
        if final:
            log_reproduction(request)
            raise AssertionError(_unexpected(where, response, expected, attempt, attempts))
        _wait(call, url, attempt, attempts, response.status_code, response)
    raise AssertionError("[Http] no attempt was made.")  # pragma: no cover


def _build(client: httpx2.Client, call: Call, prepared: Prepared) -> httpx2.Request:
    headers = dict(call.headers or {})
    options: dict[str, Any] = {"params": call.params, "headers": headers or None}
    if call.timeout is not None:
        options["timeout"] = to_timeout(call.timeout)
    request = client.build_request(
        call.method,
        call.url.strip(),
        **{k: v for k, v in options.items() if v is not None},
        **prepared.kwargs,
    )
    if prepared.default_type and "content-type" not in request.headers:
        request.headers["Content-Type"] = prepared.default_type
    return request


@contextmanager
def _call_cookies(
    client: httpx2.Client, cookies: Mapping | None, url: httpx2.URL
) -> Iterator[None]:
    """Add the call's ``cookies=`` to the client's own for this call only.

    They go in the client's jar for the host, so the session cookies are still sent and the
    cookies follow a redirect on the same host. The jar is put back as it was afterwards.
    """
    if not cookies:
        yield
        return
    host = url.host
    jar = client.cookies.jar
    before = {
        name: [c for c in jar if c.name == name and c.domain == host and c.path == "/"]
        for name in cookies
    }
    for name, value in cookies.items():
        client.cookies.set(name, str(reveal(value)), domain=host)
    try:
        yield
    finally:
        for name in cookies:
            client.cookies.delete(name, domain=host, path="/")
            for cookie in before[name]:
                jar.set_cookie(cookie)


def _send_options(call: Call) -> dict[str, Any]:
    options: dict[str, Any] = {}
    auth = as_auth(call.auth)
    if auth is not None:
        options["auth"] = auth
    if call.follow_redirects is not None:
        options["follow_redirects"] = call.follow_redirects
    return options


def _wait(
    call: Call,
    url: str,
    attempt: int,
    attempts: int,
    reason: Any,
    response: httpx2.Response | None = None,
) -> None:
    delay, note = next_delay(call.policy, call.retry_interval, attempt, response)
    extra = f" ({note})" if note else ""
    logger.warn(
        f"[Http] {call.method} {safe_url(url)}: attempt {attempt}/{attempts} → {reason}. "
        f"Retrying in {delay * 1000:.0f} ms{extra}…"
    )
    time.sleep(delay)


def translate(exc: Exception, where: str, timeout: Any, attempt: int = 0) -> Exception:
    """The error a test should see: a built-in type and a message that says what to check."""
    tries = f" (attempt {attempt})" if attempt else ""
    if isinstance(exc, httpx2.InvalidURL):
        return ValueError(f"{where}: the URL is not valid ({exc}).")
    if isinstance(exc, httpx2.TimeoutException):
        limit = "" if timeout is None else f" after {_describe_timeout(timeout)}"
        return TimeoutError(
            f"{where} timed out{limit}{tries}.\n"
            "Increase 'timeout=' on the request or the client, or check the server is responsive."
        )
    if isinstance(exc, (httpx2.ConnectError, httpx2.ProxyError)):
        return ConnectionError(
            f"{where} failed to connect{tries}.\n"
            "Check the host, port, DNS, and TLS/proxy setup, and that the server is reachable.\n"
            f"Underlying error: {exc}"
        )
    if isinstance(exc, httpx2.TooManyRedirects):
        return RuntimeError(f"{where}: too many redirects{tries}. {exc}")
    return RuntimeError(f"{where} failed{tries}: {exc}")


def _describe_timeout(value: Any) -> str:
    timeout = to_timeout(value)
    return f"{timeout.read:g}s" if timeout.read is not None else "the timeout"


def _unexpected(
    where: str, response: httpx2.Response, expected: StatusSpec, attempt: int, attempts: int
) -> str:
    tries = f" on attempt {attempt}" if attempts > 1 else ""
    return (
        f"{where} returned {response.status_code} {response.reason_phrase}{tries}, "
        f"expected {expected}.\nBody: {body_preview(response)}"
    )


def body_preview(response: httpx2.Response, limit: int = _PREVIEW) -> str:
    """The start of a response body for an error message, with credential fields masked."""
    text = response.text
    text = redact_json_text(text) or text
    return text if len(text) <= limit else f"{text[:limit]}… [truncated]"


def as_auth(value: Any) -> Any:
    """An httpx2 auth object from ``(user, password)``, or the object itself."""
    if value is None or isinstance(value, httpx2.Auth):
        return value
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return httpx2.BasicAuth(str(value[0]), str(resolve_secret(value[1])))
    raise ValueError(
        f"auth must be (username, password) or an httpx2 auth object, got {type(value).__name__}."
    )
