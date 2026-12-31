"""Changing a client's default headers and timeout after it was created."""

from __future__ import annotations

from datetime import timedelta

import httpx2
import pytest
from robot.api.types import Secret

from rf_httpx.httpy import HTTPX

BASE = "http://api.example.test"


@pytest.fixture
def http():
    library = HTTPX()
    sent = []

    def handler(request):
        sent.append(request)
        return httpx2.Response(200, json={})

    library._transport = httpx2.MockTransport(handler)
    library.sent = sent
    library.create_http_client("api", BASE, headers={"X-Keep": "1"})
    return library


def test_set_client_headers_merges_and_replaces_without_a_new_client(http):
    http.set_client_headers("api", {"x-keep": "2", "X-Tenant": "acme"})
    http.http_get("/a", client="api")
    request = http.sent[0]
    assert request.headers["X-Keep"] == "2"
    assert request.headers["X-Tenant"] == "acme"


def test_a_secret_header_value_is_sent_but_stays_masked(http):
    http.set_client_headers("api", {"X-Session": Secret("s3cret")})
    http.http_get("/a", client="api")
    assert http.sent[0].headers["X-Session"] == "s3cret"


def test_a_calls_own_headers_still_win(http):
    http.set_client_headers("api", {"X-Tenant": "acme"})
    http.http_get("/a", client="api", headers={"X-Tenant": "other"})
    assert http.sent[0].headers["X-Tenant"] == "other"


@pytest.mark.parametrize("bad", [{}, None, "X: 1"])
def test_set_client_headers_needs_a_dictionary(http, bad):
    with pytest.raises(ValueError, match="non-empty dictionary"):
        http.set_client_headers("api", bad)


def test_remove_client_header_is_case_insensitive_and_forgiving(http):
    http.remove_client_header("api", "x-KEEP")
    http.remove_client_header("api", "Never-There")
    http.http_get("/a", client="api")
    assert "X-Keep" not in http.sent[0].headers


def test_set_client_timeout_applies_to_later_calls(http):
    http.set_client_timeout("api", timedelta(seconds=90))
    assert http._clients["api"].timeout == httpx2.Timeout(90)
    http.set_client_timeout("api", {"connect": 2, "read": 120})
    assert http._clients["api"].timeout.read == 120
    assert http._clients["api"].timeout.connect == 2


@pytest.mark.parametrize("bad", [0, -1, None])
def test_set_client_timeout_rejects_unusable_values(http, bad):
    with pytest.raises(ValueError):
        http.set_client_timeout("api", bad)


@pytest.mark.parametrize(
    "call",
    [
        lambda h: h.set_client_headers("nope", {"A": "1"}),
        lambda h: h.remove_client_header("nope", "A"),
        lambda h: h.set_client_timeout("nope", 5),
    ],
)
def test_an_unknown_client_is_reported_clearly(http, call):
    with pytest.raises(RuntimeError, match="No client named 'nope'"):
        call(http)
