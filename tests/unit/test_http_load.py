"""Send Concurrently, request pacing, rate-limit headers and response summaries."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from email.utils import format_datetime

import httpx2
import pytest
from assertionengine import AssertionOperator as Op

from rf_httpx import _concurrency as load
from rf_httpx.httpy import HTTPX

BASE = "http://api.example.test"


class Busy(httpx2.BaseTransport):
    """Answers after a short pause and records how many requests were in flight at once."""

    def __init__(self, handler=None, pause=0.05):
        self.handler = handler or (lambda request: httpx2.Response(200, json={"ok": True}))
        self.pause = pause
        self.lock = threading.Lock()
        self.inflight = 0
        self.peak = 0
        self.seen: list[httpx2.Request] = []

    def handle_request(self, request):
        request.read()
        with self.lock:
            self.inflight += 1
            self.peak = max(self.peak, self.inflight)
            self.seen.append(request)
        time.sleep(self.pause)
        with self.lock:
            self.inflight -= 1
        response = self.handler(request)
        if isinstance(response, Exception):
            raise response
        response.request = request
        return response


@pytest.fixture
def http():
    return HTTPX()


def connect(http, transport=None, **client):
    server = transport or Busy()
    http._transport = server
    http.create_http_client("api", BASE, **client)
    return server


# ── together ─────────────────────────────────────────────────────────────────


def test_every_request_is_in_flight_at_once_and_results_keep_their_order(http):
    server = connect(http, Busy(lambda r: httpx2.Response(200, json={"n": r.url.params["n"]})))
    resps = [None]
    resps = http.send_requests_concurrently(
        [{"method": "GET", "url": "/x", "client": "api", "params": {"n": i}} for i in range(8)]
    )
    assert server.peak == 8
    assert [r.json()["n"] for r in resps] == [str(i) for i in range(8)]


def test_send_concurrently_repeats_one_request(http):
    server = connect(http)
    resps = http.send_concurrently("POST", "/pay", count=6, client="api", json={"amount": 5})
    assert len(resps) == 6 and server.peak == 6
    assert {r.request.content for r in resps} == {b'{"amount":5}'}
    assert {r.request.method for r in resps} == {"POST"}


def test_fewer_workers_limit_how_many_run_at_once(http):
    server = connect(http)
    http.send_concurrently("GET", "/x", count=8, workers=2, client="api")
    assert server.peak <= 2


def test_a_failed_request_is_listed_after_all_have_finished(http):
    def handler(request):
        return (
            ConnectionError("refused") if request.url.params["n"] == "2" else httpx2.Response(200)
        )

    server = connect(http, Busy(handler))
    items = [{"method": "GET", "url": "/x", "client": "api", "params": {"n": i}} for i in range(4)]
    with pytest.raises(AssertionError, match=r"1 of 4 requests failed:\n  \[2\] GET /x:"):
        http.send_requests_concurrently(items)
    assert len(server.seen) == 4  # the others still ran


def test_expected_status_failures_are_collected_too(http):
    connect(http, Busy(lambda r: httpx2.Response(500, text="boom")))
    with pytest.raises(AssertionError, match=r"3 of 3 requests failed"):
        http.send_concurrently("GET", "/x", count=3, client="api", expected_status=200)


def test_mixed_requests_keep_their_own_options(http):
    server = connect(http)
    resps = http.send_requests_concurrently(
        [
            {"method": "post", "url": "/a", "client": "api", "json": {"a": 1}},
            {"method": "DELETE", "url": "/b", "client": "api", "headers": {"X-Id": "7"}},
        ]
    )
    methods = {r.request.method: r for r in resps}
    assert methods["POST"].request.url.path == "/a"
    assert methods["DELETE"].request.headers["X-Id"] == "7"
    assert server.peak == 2


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (
            lambda h: h.send_concurrently("GET", "/x", count=0),
            "count must be a whole number from 1 to 1000",
        ),
        (lambda h: h.send_concurrently("GET", "/x", count=2000), "count must be"),
        (lambda h: h.send_concurrently("GET", "/x", workers=-1), "workers must be 0 or a positive"),
        (lambda h: h.send_concurrently("GET", "/x", client="nope"), "nope"),
        (lambda h: h.send_concurrently("GET", "/x", json={"a": 1}, client="api"), "json"),
        (lambda h: h.send_concurrently("FETCH", "/x", client="api"), "method must be one of"),
        (lambda h: h.send_requests_concurrently([]), "non-empty list"),
        (lambda h: h.send_requests_concurrently([{"method": "GET"}]), "has no url"),
        (
            lambda h: h.send_requests_concurrently([{"method": "GET", "url": "/x", "bogus": 1}]),
            "unknown keys bogus",
        ),
        (lambda h: h.send_requests_concurrently(["GET /x"]), "must be a dictionary"),
    ],
)
def test_bad_input_is_rejected_before_anything_is_sent(http, call, message):
    server = connect(http)
    with pytest.raises((ValueError, AssertionError, RuntimeError), match=message):
        call(http)
    assert server.seen == []


def test_the_oauth_token_is_fetched_once_for_many_threads(http):
    tokens = []

    def handler(request):
        if request.url.path == "/token":
            tokens.append(1)
            return httpx2.Response(200, json={"access_token": "tok", "expires_in": 3600})
        ok = request.headers.get("authorization") == "Bearer tok"
        return httpx2.Response(200 if ok else 401)

    connect(http, Busy(handler, pause=0.03))
    http.set_oauth2_auth("api", "/token", "cid", "secret")
    resps = http.send_concurrently("GET", "/data", count=10, client="api")
    assert {r.status_code for r in resps} == {200}
    assert len(tokens) == 1


def test_a_revoked_token_is_replaced_once_for_many_threads(http):
    state = {"good": "t1", "issued": 0}
    lock = threading.Lock()

    def handler(request):
        if request.url.path == "/token":
            with lock:
                state["issued"] += 1
                return httpx2.Response(
                    200, json={"access_token": f"t{state['issued']}", "expires_in": 3600}
                )
        return httpx2.Response(
            200 if request.headers.get("authorization") == f"Bearer {state['good']}" else 401
        )

    connect(http, Busy(handler, pause=0.03))
    http.set_oauth2_auth("api", "/token", "cid", "secret")
    http.http_get("/data", client="api")  # token t1 is now held
    state["good"] = "t2"  # the server forgets t1
    resps = http.send_concurrently("GET", "/data", count=10, client="api")
    assert {r.status_code for r in resps} == {200}
    assert state["issued"] == 2


# ── pacing ───────────────────────────────────────────────────────────────────


def test_throttle_spaces_calls_evenly():
    now = [0.0]
    slept: list[float] = []

    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds

    gate = load.Throttle(2, clock=lambda: now[0], sleep=sleep)
    for _ in range(4):
        gate.wait()
    assert slept == pytest.approx([0.5, 0.5, 0.5])  # the first call starts at once


def test_throttle_does_not_wait_when_calls_are_already_slow():
    now = [0.0]
    gate = load.Throttle(10, clock=lambda: now[0], sleep=lambda s: pytest.fail("slept"))
    for step in range(3):
        now[0] = step * 5.0
        assert gate.wait() == 0.0


@pytest.mark.parametrize("bad", [-1, "fast", True])
def test_rate_must_be_a_non_negative_number(bad):
    with pytest.raises(ValueError, match="per_second"):
        load.check_rate("Set Request Rate", bad)


def test_set_request_rate_paces_a_client_and_zero_removes_it(http):
    connect(http)
    http.set_request_rate("api", 4)
    assert http._rates["api"].interval == 0.25
    http.set_request_rate("api", 0)
    assert "api" not in http._rates
    http.set_request_rate("api", 2)
    http.close_http_client("api")
    assert http._rates == {}
    with pytest.raises(RuntimeError, match="api"):
        http.set_request_rate("api", 1)


def test_a_paced_client_waits_before_each_call(http, monkeypatch):
    waits = []
    connect(http)
    http.set_request_rate("api", 1000)
    monkeypatch.setattr(http._rates["api"], "wait", lambda: waits.append(1) or 0.0)
    http.http_get("/x", client="api")
    http.http_get("/x", client="api")
    assert len(waits) == 2


# ── rate-limit headers ───────────────────────────────────────────────────────


def reply(headers):
    return httpx2.Response(200, headers=headers, request=httpx2.Request("GET", BASE))


def test_x_ratelimit_headers(http):
    resp = reply(
        {"X-RateLimit-Limit": "100", "X-RateLimit-Remaining": "97", "X-RateLimit-Reset": "30"}
    )
    assert http.get_rate_limit(resp) == {
        "limit": 100,
        "remaining": 97,
        "used": 3,
        "reset_seconds": 30,
        "retry_after": None,
    }


def test_ietf_headers_and_structured_header(http):
    one = reply({"RateLimit-Limit": "10", "RateLimit-Remaining": "0", "RateLimit-Reset": "5"})
    assert http.get_rate_limit(one, "remaining") == 0
    two = reply({"RateLimit": "limit=50, remaining=20, reset=12"})
    assert http.get_rate_limit(two)["limit"] == 50
    assert http.get_rate_limit(two, "reset_seconds") == 12


def test_a_clock_time_reset_is_seconds_from_the_servers_date(http):
    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
    resp = reply(
        {
            "Date": format_datetime(now, usegmt=True),
            "X-RateLimit-Reset": str(int(now.timestamp()) + 42),
        }
    )
    assert http.get_rate_limit(resp, "reset_seconds") == 42


def test_retry_after_and_missing_values(http):
    resp = reply({"Retry-After": "7"})
    assert http.get_rate_limit(resp, "retry_after") == 7
    assert http.get_rate_limit(resp, "limit") is None
    assert http.get_rate_limit(reply({"X-RateLimit-Limit": "lots"}), "limit") is None


def test_rate_limit_assertions_and_bad_field(http):
    resp = reply({"X-RateLimit-Limit": "100", "X-RateLimit-Remaining": "5"})
    http.get_rate_limit(resp, "remaining", Op["<"], "10")
    with pytest.raises(AssertionError, match="Rate limit remaining"):
        http.get_rate_limit(resp, "remaining", Op[">"], 50)
    with pytest.raises(ValueError, match="field must be one of limit, remaining, used"):
        http.get_rate_limit(resp, "left")
    with pytest.raises(TypeError, match="Get Rate Limit"):
        http.get_rate_limit("x")


# ── summaries ────────────────────────────────────────────────────────────────


def timed(status, ms):
    response = httpx2.Response(status, request=httpx2.Request("GET", BASE))
    response.elapsed_ms = ms
    return response


def test_summary_counts_statuses_classes_and_times(http):
    resps = [timed(200, 10), timed(200, 20), timed(429, 30), timed(500, 40)]
    summary = http.summarize_responses(resps)
    assert summary["count"] == 4
    assert summary["statuses"] == {"200": 2, "429": 1, "500": 1}
    assert summary["by_class"] == {"2xx": 2, "4xx": 1, "5xx": 1}
    assert (summary["min_ms"], summary["p50_ms"], summary["p95_ms"], summary["max_ms"]) == (
        10,
        20,
        40,
        40,
    )
    assert summary["mean_ms"] == 25


def test_summary_assertions_by_path(http):
    resps = [timed(200, 10), timed(429, 12)]
    http.summarize_responses(resps, 'statuses."429"', Op["=="], "1")
    http.summarize_responses(resps, 'by_class."2xx"', Op[">="], 1)
    with pytest.raises(AssertionError, match=r"Responses by_class"):
        http.summarize_responses(resps, 'by_class."2xx"', Op["=="], 2)
    with pytest.raises(ValueError, match="Summarize Responses: 'a b' is not a valid path"):
        http.summarize_responses(resps, "a b")


def test_summary_of_nothing_and_bad_input(http):
    assert http.summarize_responses([])["count"] == 0
    assert http.summarize_responses([])["p95_ms"] is None
    with pytest.raises(TypeError, match="item 1 is str"):
        http.summarize_responses([timed(200, 1), "x"])
    with pytest.raises(TypeError, match="needs a list"):
        http.summarize_responses(timed(200, 1))


@pytest.mark.parametrize("rate", [0, -1, float("inf"), float("nan"), True])
def test_a_throttle_rejects_a_rate_it_cannot_pace(rate):
    with pytest.raises(ValueError, match=r"Throttle needs a rate above 0"):
        load.Throttle(rate)


def test_concurrent_requests_say_why_retries_are_not_accepted(http):
    connect(http)
    with pytest.raises(ValueError, match=r"retries.*not supported.*sent once"):
        http.send_requests_concurrently(
            [{"method": "GET", "url": "/x", "client": "api", "retries": 2}]
        )
