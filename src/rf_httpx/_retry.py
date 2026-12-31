"""How long to wait before the next attempt: backoff, jitter and a server's ``Retry-After``."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx2


@dataclass(frozen=True)
class RetryPolicy:
    """The waiting rules for retries and polling. The defaults wait a fixed time, as before."""

    backoff: float = 1.0  # each wait is this many times the one before; 1 keeps it fixed
    max_interval: float = 60.0  # no wait is longer than this many seconds
    jitter: bool = False  # wait a random 50 to 100 percent of the time, so clients spread out
    retry_after: bool = True  # follow a Retry-After header on a response


def retry_after_seconds(response: httpx2.Response, now: datetime | None = None) -> float | None:
    """Seconds a ``Retry-After`` header asks for (a number, or an HTTP date), else ``None``."""
    value = response.headers.get("retry-after", "").strip()
    if not value:
        return None
    if value.isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0.0, (moment - (now or datetime.now(UTC))).total_seconds())


def next_delay(
    policy: RetryPolicy,
    base: float,
    attempt: int,
    response: httpx2.Response | None = None,
    rng: random.Random | None = None,
) -> tuple[float, str]:
    """``(seconds, note)`` to wait after ``attempt`` (1 for the first). The note explains a change."""
    asked = retry_after_seconds(response) if policy.retry_after and response is not None else None
    if asked is not None:
        if asked > policy.max_interval:
            return policy.max_interval, (
                f"server asked for {asked:g}s, limited to {policy.max_interval:g}s"
            )
        return asked, f"server asked for {asked:g}s (Retry-After)"
    delay = min(policy.max_interval, base * policy.backoff ** (attempt - 1))
    note = f"backoff x{policy.backoff:g}" if policy.backoff != 1 and attempt > 1 else ""
    if policy.jitter and delay > 0:
        delay = delay / 2 + (rng or random).random() * delay / 2
        note = f"{note}, jitter".lstrip(", ")
    return delay, note
