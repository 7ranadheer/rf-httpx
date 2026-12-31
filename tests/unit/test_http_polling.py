"""Retry policy (backoff, jitter, Retry-After) and Wait Until Response."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from assertionengine import AssertionOperator as Op

from rf_httpx._retry import RetryPolicy, next_delay, retry_after_seconds
from rf_httpx.httpy import HTTPX

from .test_http_requests import connect


@pytest.fixture
def http():
    return HTTPX()


@pytest.fixture
def clock(monkeypatch):
    """A fake clock: sleeping moves time on, and every wait is recorded."""
    state = {"now": 1000.0, "waits": []}

    def sleep(seconds):
        state["waits"].append(seconds)
        state["now"] += seconds

    for module in ("_request", "_polling"):
        monkeypatch.setattr(f"rf_httpx.{module}.time.sleep", sleep)
    monkeypatch.setattr("rf_httpx._polling.time.monotonic", lambda: state["now"])
    return state


def job(status, **headers):
    return httpx2.Response(200, json={"status": status}, headers=headers)


# ── Retry-After and the wait formula ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("header", "expected"),
    [("7", 7.0), ("  12 ", 12.0), ("", None), ("soon", None), ("-3", None)],
)
def test_retry_after_in_seconds(header, expected):
    headers = {"Retry-After": header} if header else {}
    assert retry_after_seconds(httpx2.Response(429, headers=headers)) == expected


def test_retry_after_as_an_http_date():
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=UTC)
    response = httpx2.Response(503, headers={"Retry-After": "Sun, 20 Dec 2026 10:00:30 GMT"})
    assert retry_after_seconds(response, now) == 30.0
    past = httpx2.Response(503, headers={"Retry-After": "Sun, 20 Dec 2026 09:00:00 GMT"})
    assert retry_after_seconds(past, now) == 0.0


def test_the_default_policy_waits_a_fixed_time():
    assert [next_delay(RetryPolicy(), 2.0, n)[0] for n in (1, 2, 3)] == [2.0, 2.0, 2.0]


def test_backoff_grows_each_wait_up_to_the_limit():
    policy = RetryPolicy(backoff=2.0, max_interval=5.0)
    assert [next_delay(policy, 1.0, n)[0] for n in (1, 2, 3, 4)] == [1.0, 2.0, 4.0, 5.0]
    assert "backoff" in next_delay(policy, 1.0, 2)[1]


def test_jitter_keeps_each_wait_between_half_and_all_of_it():
    policy = RetryPolicy(jitter=True)
    rng = random.Random(7)
    delays = [next_delay(policy, 10.0, 1, rng=rng)[0] for _ in range(50)]
    assert all(5.0 <= d <= 10.0 for d in delays) and len(set(delays)) > 1


def test_a_retry_after_header_replaces_the_computed_wait():
    policy = RetryPolicy(backoff=2.0)
    delay, note = next_delay(policy, 1.0, 3, httpx2.Response(429, headers={"Retry-After": "9"}))
    assert delay == 9.0 and "Retry-After" in note


def test_a_long_retry_after_is_limited_and_can_be_ignored():
    long = httpx2.Response(429, headers={"Retry-After": "600"})
    delay, note = next_delay(RetryPolicy(max_interval=30.0), 1.0, 1, long)
    assert delay == 30.0 and "limited" in note
    assert next_delay(RetryPolicy(retry_after=False), 1.0, 1, long)[0] == 1.0


# ── Set Retry Policy ──────────────────────────────────────────────────────────


def test_retries_follow_retry_after(http, clock):
    connect(http, httpx2.Response(429, headers={"Retry-After": "3"}), 200)
    http.http_get("/x", client="api", expected_status="2xx", retries=1)
    assert clock["waits"] == [3.0]


def test_retries_back_off_when_the_policy_says_so(http, clock):
    connect(http, 503, 503, 503, 200)
    http.set_retry_policy(backoff=2, max_interval=timedelta(seconds=30))
    http.http_get(
        "/x", client="api", expected_status="2xx", retries=3, retry_interval=timedelta(seconds=1)
    )
    assert clock["waits"] == [1.0, 2.0, 4.0]


def test_the_default_policy_keeps_the_fixed_interval(http, clock):
    connect(http, 503, 503, 200)
    http.http_get(
        "/x", client="api", expected_status="2xx", retries=2, retry_interval=timedelta(seconds=2)
    )
    assert clock["waits"] == [2.0, 2.0]


def test_calling_the_policy_again_resets_it(http, clock):
    connect(http, 503, 503, 200)
    http.set_retry_policy(backoff=3)
    http.set_retry_policy()
    http.http_get(
        "/x", client="api", expected_status="2xx", retries=2, retry_interval=timedelta(seconds=1)
    )
    assert clock["waits"] == [1.0, 1.0]


@pytest.mark.parametrize("backoff", [0.5, 0, -1, True, "2"])
def test_a_bad_backoff_is_rejected(http, backoff):
    with pytest.raises(ValueError, match="backoff must be a number of 1 or more"):
        http.set_retry_policy(backoff=backoff)


def test_a_bad_max_interval_is_rejected(http):
    with pytest.raises(ValueError, match="max_interval"):
        http.set_retry_policy(max_interval=timedelta(seconds=0))


# ── Wait Until Response ───────────────────────────────────────────────────────


def wait(http, **kwargs):
    arguments = {
        "method": "GET",
        "url": "/jobs/1",
        "what": "json",
        "assertion_operator": Op.equal,
        "assertion_expected": "DONE",
        "path": "status",
        "client": "api",
    }
    arguments.update(kwargs)
    return http.wait_until_response(**arguments)


def test_it_returns_the_response_that_satisfied_the_check(http, clock):
    server = connect(http, job("PENDING"), job("RUNNING"), job("DONE"))
    response = wait(http, every=timedelta(seconds=2))
    assert response.json() == {"status": "DONE"}
    assert len(server.sent) == 3 and clock["waits"] == [2.0, 2.0]


def test_it_checks_at_once_and_does_not_wait_when_already_true(http, clock):
    server = connect(http, job("DONE"))
    wait(http)
    assert len(server.sent) == 1 and clock["waits"] == []


def test_it_gives_up_with_what_it_waited_for_and_the_last_response(http, clock):
    connect(http, job("PENDING"))
    with pytest.raises(AssertionError) as raised:
        wait(http, within=timedelta(seconds=5), every=timedelta(seconds=2))
    text = str(raised.value)
    assert "did not become true within 5s (4 attempts)" in text
    assert "Waiting for: json status == DONE" in text
    assert "Last problem:" in text and "PENDING" in text and "200 OK" in text


def test_the_last_wait_is_cut_to_the_time_left(http, clock):
    connect(http, job("PENDING"))
    with pytest.raises(AssertionError):
        wait(http, within=timedelta(seconds=5), every=timedelta(seconds=3))
    assert clock["waits"] == [3.0, 2.0]


def test_waits_follow_the_retry_policy(http, clock):
    connect(http, job("A"), job("A"), job("A"), job("DONE"))
    http.set_retry_policy(backoff=2)
    wait(http, every=timedelta(seconds=1))
    assert clock["waits"] == [1.0, 2.0, 4.0]


def test_a_retry_after_header_sets_the_wait(http, clock):
    connect(http, httpx2.Response(429, headers={"Retry-After": "4"}), job("DONE"))
    wait(http, every=timedelta(seconds=1))
    assert clock["waits"] == [4.0]


def test_a_wrong_status_connection_error_and_timeout_are_not_yet(http, clock):
    connect(
        http,
        404,
        httpx2.ConnectError("refused"),
        httpx2.ReadTimeout("slow"),
        job("DONE"),
    )
    response = wait(http, expected_status=200)
    assert response.json()["status"] == "DONE" and len(clock["waits"]) == 3


def test_a_body_that_is_not_json_yet_is_not_yet(http, clock):
    connect(http, httpx2.Response(200, text="starting"), job("DONE"))
    assert wait(http).json()["status"] == "DONE"


@pytest.mark.parametrize(
    ("what", "path", "operator", "expected", "ready"),
    [
        ("status", "", Op.equal, 200, httpx2.Response(200, json={})),
        (
            "header",
            "X-State",
            Op.contains,
            "ready",
            httpx2.Response(200, headers={"X-State": "is-ready"}),
        ),
        (
            "cookie",
            "job",
            Op.equal,
            "done",
            httpx2.Response(200, headers={"Set-Cookie": "job=done"}),
        ),
        ("body", "", Op.contains, "finished", httpx2.Response(200, text="all finished")),
        (
            "json",
            "items",
            Op.validate,
            "len(value) == 2",
            httpx2.Response(200, json={"items": [1, 2]}),
        ),
        ("json", "", Op.equal, {"ok": True}, httpx2.Response(200, json={"ok": True})),
    ],
)
def test_every_kind_of_check_can_be_waited_for(
    http, clock, monkeypatch, what, path, operator, expected, ready
):
    from assertionengine import assertion_engine

    class FakeBuiltIn:
        def evaluate(self, expression, namespace):
            return eval(expression, {}, namespace)

    monkeypatch.setattr(assertion_engine, "BuiltIn", FakeBuiltIn)
    server = connect(http, httpx2.Response(202, json={"items": [], "ok": False}), ready)
    wait(
        http,
        what=what,
        path=path,
        assertion_operator=operator,
        assertion_expected=expected,
    )
    assert len(server.sent) == 2


def test_it_can_poll_with_a_body_and_other_verbs(http, clock):
    server = connect(http, job("DONE"))
    wait(http, method="post", url="/search", json={"q": "x"}, headers={"X-A": "1"})
    sent = server.sent[0]
    assert sent.method == "POST" and sent.headers["x-a"] == "1" and b'"q"' in sent.content


def test_a_mistake_in_the_request_fails_at_once(http, clock):
    server = connect(http, job("DONE"))
    with pytest.raises(ValueError, match="method must be one of"):
        wait(http, method="FETCH")
    with pytest.raises(ValueError, match="what must be one of"):
        wait(http, what="size")
    with pytest.raises(ValueError, match="what=header needs path"):
        wait(http, what="header", path="")
    with pytest.raises(ValueError, match="within"):
        wait(http, within=timedelta(seconds=0))
    with pytest.raises(ValueError, match="every"):
        wait(http, every=timedelta(seconds=0))
    with pytest.raises(ValueError, match="GET does not take json"):
        wait(http, json={"a": 1})
    assert server.sent == []


def test_a_json_null_body_is_still_sent(http, clock):
    server = connect(http, job("DONE"))
    wait(http, method="POST", json=None)
    assert server.sent[0].content == b"null"


def test_an_unknown_client_fails_at_once(http, clock):
    with pytest.raises(RuntimeError, match="nobody"):
        http.wait_until_response("GET", "/x", "status", Op.equal, 200, client="nobody")
    assert clock["waits"] == []
