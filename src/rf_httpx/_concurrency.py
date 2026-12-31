"""Send requests at the same moment, pace calls, and read rate-limit headers and result summaries."""

from __future__ import annotations

import contextlib
import math
import re
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx2

from ._retry import retry_after_seconds

MAX_WORKERS = 100
RATE_FIELDS = ("limit", "remaining", "used", "reset_seconds", "retry_after")
_EPOCH = 1_000_000_000


class Throttle:
    """Spreads calls evenly: at most ``per_second`` start in any second."""

    def __init__(
        self,
        per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if isinstance(per_second, bool) or not (per_second > 0 and math.isfinite(per_second)):
            raise ValueError(f"Throttle needs a rate above 0 and finite, got {per_second!r}.")
        self.interval = 1.0 / per_second
        self._clock = clock
        self._sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> float:
        """Block until this call may start; returns the seconds waited."""
        with self._lock:
            now = self._clock()
            slot = max(now, self._next)
            self._next = slot + self.interval
        delay = slot - now
        if delay > 0:
            self._sleep(delay)
        return max(delay, 0.0)


def check_rate(where: str, per_second: Any) -> float:
    if isinstance(per_second, bool) or not isinstance(per_second, (int, float)):
        raise ValueError(f"{where}: per_second must be a number, got {per_second!r}.")
    if per_second < 0 or math.isnan(per_second):
        raise ValueError(f"{where}: per_second cannot be negative, got {per_second!r}.")
    return float(per_second)


def run_together(
    jobs: Sequence[Callable[[], httpx2.Response]], workers: int
) -> list[httpx2.Response | Exception]:
    """Run every job in its own thread and return each outcome in order.

    With every job in flight (the default) they all wait at a gate and are released together, which
    is what a race needs. With fewer ``workers`` they run through a pool as slots free up.
    """
    total = len(jobs)
    pool = total if workers <= 0 else min(workers, total)
    pool = max(1, min(pool, MAX_WORKERS))
    gate = threading.Barrier(total) if pool == total and total > 1 else None

    def run(job: Callable[[], httpx2.Response]) -> httpx2.Response | Exception:
        try:
            if gate is not None:
                with contextlib.suppress(threading.BrokenBarrierError):
                    gate.wait(timeout=30)
            return job()
        except Exception as exc:  # noqa: BLE001 - every failure is reported with the others
            return exc

    if total == 0:
        return []
    with ThreadPoolExecutor(max_workers=pool) as executor:
        return list(executor.map(run, jobs))


def collect(
    where: str, outcomes: list[httpx2.Response | Exception], labels: list[str]
) -> list[httpx2.Response]:
    """The responses, or one error that lists every request that failed."""
    failed = [(i, o) for i, o in enumerate(outcomes) if isinstance(o, Exception)]
    if failed:
        lines = "\n".join(
            f"  [{i}] {labels[i]}: {str(o).splitlines()[0] if str(o) else type(o).__name__}"
            for i, o in failed[:10]
        )
        more = f"\n  ... and {len(failed) - 10} more" if len(failed) > 10 else ""
        raise AssertionError(
            f"{where}: {len(failed)} of {len(outcomes)} requests failed:\n{lines}{more}"
        )
    return [o for o in outcomes if isinstance(o, httpx2.Response)]


# ── rate-limit headers ───────────────────────────────────────────────────────


def _number(text: str | None) -> float | None:
    if text is None:
        return None
    try:
        value = float(text.strip())
    except ValueError:
        return None
    return int(value) if value.is_integer() else value


def _first(response: httpx2.Response, *names: str) -> str | None:
    for name in names:
        value = response.headers.get(name)
        if value:
            return value
    return None


def _structured(response: httpx2.Response) -> dict[str, str]:
    """``RateLimit: limit=100, remaining=50, reset=30`` (the IETF draft form)."""
    found: dict[str, str] = {}
    for line in response.headers.get_list("ratelimit"):
        for key, value in re.findall(r"(\w+)\s*=\s*\"?([^,;\"]+)\"?", line):
            found.setdefault(key.lower(), value)
    return found


def _server_now(response: httpx2.Response) -> float:
    try:
        return parsedate_to_datetime(response.headers["date"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return datetime.now(UTC).timestamp()


def rate_limit(response: httpx2.Response) -> dict[str, Any]:
    """Limit, remaining, used, seconds until reset and ``Retry-After``; ``None`` where absent.

    Reads ``X-RateLimit-*``, ``RateLimit-*`` and the ``RateLimit`` header. A reset that is a
    timestamp (after 2001) is turned into seconds from the server's own ``Date``.
    """
    draft = _structured(response)
    limit = _number(_first(response, "x-ratelimit-limit", "ratelimit-limit") or draft.get("limit"))
    remaining = _number(
        _first(response, "x-ratelimit-remaining", "ratelimit-remaining") or draft.get("remaining")
    )
    reset = _number(_first(response, "x-ratelimit-reset", "ratelimit-reset") or draft.get("reset"))
    if reset is not None and reset > _EPOCH:
        reset = max(0, reset - _server_now(response))
    asked = retry_after_seconds(response)
    return {
        "limit": limit,
        "remaining": remaining,
        "used": limit - remaining if limit is not None and remaining is not None else None,
        "reset_seconds": reset,
        "retry_after": asked,
    }


# ── summary of many responses ────────────────────────────────────────────────


def _percentile(sorted_values: list[float], p: float) -> float:
    rank = max(1, math.ceil(p / 100 * len(sorted_values)))
    return sorted_values[rank - 1]


def _ms(response: httpx2.Response) -> float:
    measured = getattr(response, "elapsed_ms", None)
    return float(measured) if measured is not None else response.elapsed.total_seconds() * 1000


def summarize(responses: Sequence[Any]) -> dict[str, Any]:
    for index, response in enumerate(responses):
        if not isinstance(response, httpx2.Response):
            raise TypeError(
                f"Summarize Responses needs a list of responses; item {index} is "
                f"{type(response).__name__}."
            )
    statuses = Counter(str(r.status_code) for r in responses)
    classes = Counter(f"{r.status_code // 100}xx" for r in responses)
    times = sorted(_ms(r) for r in responses)
    summary: dict[str, Any] = {
        "count": len(responses),
        "statuses": dict(sorted(statuses.items())),
        "by_class": dict(sorted(classes.items())),
    }
    if times:
        summary.update(
            min_ms=round(times[0], 1),
            mean_ms=round(sum(times) / len(times), 1),
            p50_ms=round(_percentile(times, 50), 1),
            p95_ms=round(_percentile(times, 95), 1),
            max_ms=round(times[-1], 1),
        )
    else:
        summary.update(min_ms=None, mean_ms=None, p50_ms=None, p95_ms=None, max_ms=None)
    return summary
