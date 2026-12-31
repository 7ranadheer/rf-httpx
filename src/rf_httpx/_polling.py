"""Send a request again until what comes back is what the test waits for."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx2
import jmespath
from robot.api import logger

from ._request import body_preview
from ._response import check, response_json
from ._retry import RetryPolicy, next_delay

WHAT = ("status", "header", "cookie", "body", "json")
# What a failed attempt can raise: a wrong status or assertion, a timeout, a refused connection.
PENDING = (AssertionError, TimeoutError, ConnectionError, RuntimeError)


def read(response: httpx2.Response, what: str, path: str) -> tuple[Any, str]:
    """The value to check, and the name to give it in a message."""
    if what == "status":
        return response.status_code, "Response status"
    if what == "header":
        return response.headers.get(path), f"Response header {path}"
    if what == "cookie":
        return response.cookies.get(path), f"Response cookie {path}"
    if what == "body":
        return response.text, "Response body"
    body = response_json(response)
    return (jmespath.search(path, body) if path else body), (
        f"Response JSON {path}" if path else "Response JSON"
    )


def needs_path(what: str, path: str, where: str) -> None:
    if what in ("header", "cookie") and not path:
        raise ValueError(f"{where}: what={what} needs path=<the {what} name>.")


def wait_until(
    *,
    where: str,
    condition: str,
    send_once: Callable[[], httpx2.Response],
    satisfied: Callable[[httpx2.Response], None],
    within: float,
    every: float,
    policy: RetryPolicy,
) -> httpx2.Response:
    """Repeat ``send_once`` until ``satisfied`` stops raising, or ``within`` seconds have passed."""
    started = time.monotonic()
    attempt = 0
    while True:
        attempt += 1
        response: httpx2.Response | None = None
        try:
            response = send_once()
            satisfied(response)
            logger.info(
                f"{where}: {condition} after {attempt} attempt(s), {time.monotonic() - started:.1f}s."
            )
            return response
        except PENDING as exc:
            problem = str(exc).split("\n", 1)[0][:300]
        remaining = within - (time.monotonic() - started)
        if remaining <= 0:
            last = (
                f"\nLast response: {response.status_code} {response.reason_phrase}\n"
                f"Body: {body_preview(response)}"
                if response is not None
                else ""
            )
            raise AssertionError(
                f"{where} did not become true within {within:g}s ({attempt} attempts).\n"
                f"Waiting for: {condition}\nLast problem: {problem}{last}"
            )
        delay, note = next_delay(policy, every, attempt, response)
        delay = min(delay, remaining)
        extra = f" ({note})" if note else ""
        logger.info(f"{where}: attempt {attempt} not yet: {problem}. Next in {delay:.1f}s{extra}.")
        time.sleep(delay)


def evaluate(response: httpx2.Response, what: str, path: str, operator: Any, expected: Any) -> None:
    value, label = read(response, what, path)
    try:
        check(value, operator, expected, label, None)
    except (
        TypeError
    ) as exc:  # a missing header, cookie or JSON value is None, so it is not there yet
        raise AssertionError(
            f"{label} is {value!r}, which {getattr(operator, 'value', operator)} {expected!r} cannot test ({exc})."
        ) from exc
