"""Get All Pages in every style, and Add Cleanup, Run Cleanups and their safety net."""

from __future__ import annotations

from types import SimpleNamespace

import httpx2
import pytest
from assertionengine import AssertionOperator as Op

from rf_httpx.httpy import HTTPX

BASE = "http://api.example.test"


class Routes(httpx2.BaseTransport):
    def __init__(self, handler):
        self.handler = handler
        self.seen: list[httpx2.Request] = []

    def handle_request(self, request):
        request.read()
        self.seen.append(request)
        response = self.handler(request)
        response.request = request
        return response

    @property
    def calls(self):
        return [f"{r.method} {r.url.path}?{r.url.query.decode()}".rstrip("?") for r in self.seen]


@pytest.fixture
def http():
    return HTTPX()


def connect(http, handler, **client):
    server = Routes(handler)
    http._transport = server
    http.create_http_client("api", BASE, **client)
    return server


def ok(body, headers=None):
    return httpx2.Response(200, json=body, headers=headers or {})


# ── link ─────────────────────────────────────────────────────────────────────


def test_link_header_pages_are_followed_with_relative_and_absolute_links(http):
    def handler(request):
        page = int(request.url.params.get("page", "1"))
        link = {
            "Link": f'<{BASE}/things?page={page + 1}>; rel="next", </things?page=9>; rel="last"'
        }
        return ok([f"item{page}"], link if page < 3 else {})

    server = connect(http, handler)
    assert http.get_all_pages("/things", client="api") == ["item1", "item2", "item3"]
    assert server.calls == ["GET /things", "GET /things?page=2", "GET /things?page=3"]


def test_a_relative_link_is_resolved_against_the_request(http):
    def handler(request):
        if request.url.params.get("p") == "2":
            return ok([2])
        return ok([1], {"Link": '</list?p=2>; rel="next"'})

    connect(http, handler)
    assert http.get_all_pages("/list", client="api") == [1, 2]


def test_a_link_to_another_host_is_refused(http):
    server = connect(http, lambda r: ok([1], {"Link": '<http://evil.test/steal>; rel="next"'}))
    with pytest.raises(AssertionError, match=r"evil.test, not api.example.test"):
        http.get_all_pages("/list", client="api")
    assert len(server.seen) == 1  # the request to the other host was never sent


# ── next_url and cursor ──────────────────────────────────────────────────────


def test_next_url_in_the_body(http):
    def handler(request):
        n = int(request.url.params.get("n", "1"))
        return ok({"data": [n], "links": {"next": f"/list?n={n + 1}" if n < 3 else None}})

    connect(http, handler)
    got = http.get_all_pages(
        "/list", client="api", items="data", style="next_url", next_path="links.next"
    )
    assert got == [1, 2, 3]


def test_cursor_is_sent_back_as_a_parameter(http):
    cursors = {None: "b", "b": "c", "c": None}

    def handler(request):
        after = request.url.params.get("cursor")
        return ok({"results": [after or "first"], "meta": {"next": cursors[after]}})

    server = connect(http, handler)
    got = http.get_all_pages(
        "/list",
        client="api",
        items="results",
        style="cursor",
        next_path="meta.next",
        params={"q": "x"},
    )
    assert got == ["first", "b", "c"]
    assert all(r.url.params["q"] == "x" for r in server.seen)


def test_a_repeating_cursor_is_an_error(http):
    connect(http, lambda r: ok({"results": [1], "next": "same"}))
    with pytest.raises(AssertionError, match="cursor 'same' came back on page 3"):
        http.get_all_pages("/list", client="api", items="results", style="cursor", next_path="next")


def test_cursor_and_next_url_need_a_next_path(http):
    connect(http, lambda r: ok([]))
    with pytest.raises(ValueError, match="style=cursor needs next_path"):
        http.get_all_pages("/list", client="api", style="cursor")


# ── page and offset ──────────────────────────────────────────────────────────

DATA = list(range(1, 8))  # 7 items


def numbered(request):
    size = int(request.url.params.get("limit", "3"))
    if "page" in request.url.params:
        page = int(request.url.params["page"])
        start = (page - 1) * size
    else:
        start = int(request.url.params.get("offset", "0"))
    return ok({"data": DATA[start : start + size]})


def test_page_numbers_stop_on_a_short_page(http):
    server = connect(http, numbered)
    got = http.get_all_pages("/list", client="api", items="data", style="page", page_size=3)
    assert got == DATA
    assert len(server.seen) == 3  # 3 + 3 + 1: the short page ended it
    assert server.seen[0].url.params["page"] == "1" and server.seen[0].url.params["limit"] == "3"


def test_page_numbers_without_a_size_stop_on_an_empty_page(http):
    server = connect(http, numbered)
    got = http.get_all_pages("/list", client="api", items="data", style="page")
    assert got == DATA
    assert len(server.seen) == 4  # 3 + 3 + 1, then an empty page ends it


def test_offset_grows_by_what_was_returned(http):
    server = connect(http, numbered)
    got = http.get_all_pages("/list", client="api", items="data", style="offset", page_size=3)
    assert got == DATA
    assert [r.url.params["offset"] for r in server.seen] == ["0", "3", "6"]


def test_parameter_names_can_be_changed(http):
    def handler(request):
        skip = int(request.url.params.get("skip", "0"))
        take = int(request.url.params["take"])
        return ok(DATA[skip : skip + take])

    server = connect(http, handler)
    got = http.get_all_pages(
        "/list", client="api", style="offset", page_size=4, param="skip", size_param="take"
    )
    assert got == DATA
    assert [r.url.params["skip"] for r in server.seen] == ["0", "4"]


def test_start_sets_the_first_page(http):
    server = connect(http, numbered)
    http.get_all_pages("/list", client="api", items="data", style="page", page_size=5, start=2)
    assert server.seen[0].url.params["page"] == "2"


# ── limits and shape ─────────────────────────────────────────────────────────


def test_max_items_returns_exactly_that_many(http):
    server = connect(http, numbered)
    got = http.get_all_pages(
        "/list", client="api", items="data", style="page", page_size=3, max_items=4
    )
    assert got == [1, 2, 3, 4]
    assert len(server.seen) == 2


def test_hitting_max_pages_with_more_to_come_fails(http):
    connect(http, lambda r: ok([1], {"Link": '</list>; rel="next"'}))
    with pytest.raises(AssertionError, match="max_pages=3 and the server still has more"):
        http.get_all_pages("/list", client="api", max_pages=3)


def test_the_body_must_hold_a_list(http):
    connect(http, lambda r: ok({"data": []}))
    with pytest.raises(AssertionError, match=r"found dict. Give items= the path"):
        http.get_all_pages("/list", client="api")
    with pytest.raises(AssertionError, match="found NoneType"):
        http.get_all_pages("/list", client="api", items="missing")


def test_a_failing_page_stops_the_walk(http):
    def handler(request):
        if request.url.params.get("page") == "2":
            return httpx2.Response(500, text="boom")
        return ok({"data": [1, 2, 3]})

    connect(http, handler)
    with pytest.raises(AssertionError, match="500"):
        http.get_all_pages("/list", client="api", items="data", style="page", page_size=3)


def test_inline_assertion_and_bad_arguments(http):
    connect(http, numbered)
    http.get_all_pages(
        "/list", Op["=="], DATA, client="api", items="data", style="page", page_size=3
    )
    with pytest.raises(AssertionError, match="Paged items"):
        http.get_all_pages(
            "/list", Op["=="], [1], client="api", items="data", style="page", page_size=3
        )
    with pytest.raises(
        ValueError, match="style must be one of link, next_url, cursor, page, offset"
    ):
        http.get_all_pages("/list", client="api", style="random")
    with pytest.raises(ValueError, match="max_pages must be at least 1"):
        http.get_all_pages("/list", client="api", max_pages=0)
    with pytest.raises(ValueError, match="page_size must be"):
        http.get_all_pages("/list", client="api", page_size=-1)


# ── cleanups ─────────────────────────────────────────────────────────────────


def deleter(statuses=None):
    statuses = statuses or {}
    return lambda request: httpx2.Response(statuses.get(request.url.path, 204))


def test_cleanups_run_newest_first_once(http):
    server = connect(http, deleter())
    http.add_cleanup("DELETE", "/orders/1", client="api")
    http.add_cleanup("DELETE", "/users/9", client="api")
    assert http.run_cleanups() == 2
    assert server.calls == ["DELETE /users/9", "DELETE /orders/1"]
    assert http.run_cleanups() == 0
    assert len(server.seen) == 2


def test_already_gone_is_success_and_other_statuses_fail_together(http):
    server = connect(http, deleter({"/a": 404, "/b": 500, "/c": 409}))
    for name in "abc":
        http.add_cleanup("DELETE", f"/{name}", client="api")
    with pytest.raises(AssertionError) as caught:
        http.run_cleanups()
    text = str(caught.value)
    assert "2 of 3 cleanups failed" in text
    assert "DELETE /b" in text and "DELETE /c" in text and "DELETE /a" not in text
    assert len(server.seen) == 3  # one failing cleanup did not stop the rest


def test_cleanup_options_and_body_are_kept(http):
    server = connect(http, deleter())
    http.add_cleanup(
        "POST",
        "/reset",
        client="api",
        json={"id": 7},
        headers={"X-Why": "test"},
        expected_status=204,
    )
    http.run_cleanups()
    sent = server.seen[0]
    assert sent.content == b'{"id":7}' and sent.headers["X-Why"] == "test"


def test_mistakes_are_rejected_when_registering(http):
    connect(http, deleter())
    with pytest.raises(ValueError, match="method must be one of"):
        http.add_cleanup("REMOVE", "/x", client="api")
    with pytest.raises(RuntimeError, match="ghost"):
        http.add_cleanup("DELETE", "/x", client="ghost")
    with pytest.raises(ValueError, match="GET does not take json"):
        http.add_cleanup("GET", "/x", client="api", json={"a": 1})


def test_scope_test_leaves_suite_level_cleanups_for_later(http):
    server = connect(http, deleter())
    http.add_cleanup("DELETE", "/suite", client="api")  # registered outside any test
    http.start_test(SimpleNamespace(full_name="S.T1"), None)
    http.add_cleanup("DELETE", "/mine", client="api")
    assert http.run_cleanups() == 1
    assert server.calls == ["DELETE /mine"]
    assert http.run_cleanups("all") == 1
    assert server.calls == ["DELETE /mine", "DELETE /suite"]
    with pytest.raises(ValueError, match="scope must be test or all"):
        http.run_cleanups("some")


def test_the_end_of_a_test_cleans_up_what_was_forgotten(http):
    server = connect(http, deleter())
    result = SimpleNamespace(passed=True, status="PASS", message="")
    http.start_test(SimpleNamespace(full_name="S.T1"), result)
    http.add_cleanup("DELETE", "/left", client="api")
    http.end_test(SimpleNamespace(full_name="S.T1"), result)
    assert server.calls == ["DELETE /left"] and result.status == "PASS"


def test_a_failed_cleanup_at_the_end_fails_a_passing_test_only(http):
    connect(http, deleter({"/left": 500}))
    passing = SimpleNamespace(passed=True, status="PASS", message="")
    http.start_test(SimpleNamespace(full_name="S.T1"), passing)
    http.add_cleanup("DELETE", "/left", client="api")
    http.end_test(SimpleNamespace(full_name="S.T1"), passing)
    assert passing.status == "FAIL" and "1 of 1 cleanups failed" in passing.message
    failing = SimpleNamespace(passed=False, status="FAIL", message="original")
    http.start_test(SimpleNamespace(full_name="S.T2"), failing)
    http.add_cleanup("DELETE", "/left", client="api")
    http.end_test(SimpleNamespace(full_name="S.T2"), failing)
    assert failing.message == "original"


def test_the_end_of_the_suite_cleans_suite_level_cleanups(http):
    server = connect(http, deleter())
    http.add_cleanup("DELETE", "/suite", client="api")
    result = SimpleNamespace(passed=True, status="PASS", message="")
    http.end_suite(SimpleNamespace(full_name="S"), result)
    assert server.calls == ["DELETE /suite"]


def test_closing_a_client_runs_its_cleanups_first(http):
    server = connect(http, deleter())
    http.add_cleanup("DELETE", "/x", client="api")
    http.close_http_client("api")
    assert server.calls == ["DELETE /x"]
    assert "api" not in http._clients


def test_closing_all_clients_runs_cleanups_and_still_closes_when_one_fails(http):
    connect(http, deleter({"/x": 500}))
    http.add_cleanup("DELETE", "/x", client="api")
    with pytest.raises(AssertionError, match="1 of 1 cleanups failed"):
        http.close_all_http_clients()
    assert http._clients == {}


def test_clear_cleanups_forgets_without_sending(http):
    server = connect(http, deleter())
    http.add_cleanup("DELETE", "/x", client="api")
    assert http.clear_cleanups() == 1
    assert http.run_cleanups() == 0 and server.seen == []


# ── regressions found while debugging ────────────────────────────────────────


def test_a_cursor_of_zero_is_a_cursor_not_the_end(http):
    def handler(request):
        after = request.url.params.get("cursor")
        if after is None:
            return ok({"r": ["a"], "next": 0})
        return ok({"r": ["b"], "next": None})

    connect(http, handler)
    assert http.get_all_pages(
        "/list", client="api", items="r", style="cursor", next_path="next"
    ) == [
        "a",
        "b",
    ]


def test_page_numbers_can_start_at_zero(http):
    def handler(request):
        page = int(request.url.params["page"])
        return ok(["x", "y"] if page < 2 else [])

    server = connect(http, handler)
    http.get_all_pages("/list", client="api", style="page", start=0)
    assert [r.url.params["page"] for r in server.seen] == ["0", "1", "2"]


def test_cleanups_still_run_when_one_of_them_cannot(http):
    server = connect(http, deleter())
    http.add_cleanup("DELETE", "/first", client="api")
    http.create_http_client("other", BASE)
    http.add_cleanup("DELETE", "/second", client="other")
    http.add_cleanup("DELETE", "/third", client="api")
    http._clients.pop("other")  # as if it had been closed by hand
    with pytest.raises(AssertionError, match=r"1 of 3 cleanups failed[\s\S]*DELETE /second"):
        http.run_cleanups()
    assert server.calls == ["DELETE /third", "DELETE /first"]


def test_replacing_a_client_runs_the_cleanups_of_the_old_one_first(http):
    server = connect(http, deleter())
    http.add_cleanup("DELETE", "/orders/1", client="api")
    http.create_http_client("api", "https://other.example.test")
    assert server.calls == ["DELETE /orders/1"]
    assert http.run_cleanups() == 0  # nothing is left to run against the new client
