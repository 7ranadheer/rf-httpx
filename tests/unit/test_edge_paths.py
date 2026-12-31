"""Less common paths: OPTIONS, closing clients, header removal, suite cleanup, limits and HAR guards."""

import httpx2
import pytest

from rf_httpx.httpy import HTTPX

from .test_http_requests import BASE, FakeServer, connect


@pytest.fixture
def http():
    return HTTPX()


def test_options_sends_an_options_request_and_returns_the_response(http):
    server = connect(http, httpx2.Response(204, headers={"Allow": "GET, POST"}))

    resp = http.http_options("/users", client="api", expected_status=204)

    assert server.sent[0].method == "OPTIONS"
    assert str(server.sent[0].url) == f"{BASE}/users"
    assert http.get_response_header(resp, "Allow") == "GET, POST"


def test_options_takes_query_parameters_and_headers(http):
    server = connect(http)

    http.http_options("/users", client="api", params={"a": "1"}, headers={"X-Id": "7"})

    assert server.sent[0].url.query == b"a=1"
    assert server.sent[0].headers["X-Id"] == "7"


def test_closing_a_client_that_does_not_exist_only_warns(http, monkeypatch):
    warned = []
    monkeypatch.setattr("rf_httpx.httpy.logger.warn", warned.append)

    http.close_http_client("ghost")

    assert "not found" in warned[0]


def test_a_client_that_fails_to_close_is_forgotten_and_reported(http):
    connect(http)

    def broken():
        raise OSError("socket gone")

    http._clients["api"].close = broken

    with pytest.raises(AssertionError, match="client 'api' did not close: socket gone"):
        http.close_http_client("api")
    assert "api" not in http._clients


def test_removing_a_header_removes_it_from_later_requests(http):
    server = connect(http, headers={"X-Tenant": "acme", "Accept": "application/json"})

    http.remove_client_header("api", "X-Tenant")
    http.http_get("/x", client="api")

    assert "X-Tenant" not in server.sent[0].headers
    assert server.sent[0].headers["Accept"] == "application/json"


def test_removing_a_header_that_was_never_set_is_not_an_error(http):
    connect(http)
    http.remove_client_header("api", "X-Missing")


def test_a_response_with_no_request_cannot_be_logged_as_a_request(http):
    with pytest.raises(ValueError, match="no request to show"):
        http.log_request(httpx2.Response(200))


def test_more_than_a_thousand_concurrent_requests_are_refused(http):
    connect(http)
    requests = [{"method": "GET", "url": "/x", "client": "api"}] * 1001

    with pytest.raises(ValueError, match="at most 1000 requests"):
        http.send_requests_concurrently(requests)


def test_a_cleanup_that_fails_at_the_end_of_a_suite_fails_the_suite(http):
    server = FakeServer(httpx2.Response(500, text="boom"))
    http._transport = server
    http.create_http_client("api", BASE)
    http.add_cleanup("DELETE", "/orders/1", client="api", expected_status=204)

    class Result:
        passed = True
        status = "PASS"
        message = ""

    result = Result()
    http.end_suite(None, result)

    assert result.status == "FAIL"
    assert "500" in result.message or "expected" in result.message


def test_a_suite_whose_cleanups_all_succeed_still_passes(http):
    http._transport = FakeServer(204)
    http.create_http_client("api", BASE)
    http.add_cleanup("DELETE", "/orders/1", client="api", expected_status=204)

    class Result:
        passed = True
        status = "PASS"
        message = ""

    result = Result()
    http.end_suite(None, result)

    assert result.status == "PASS"


def test_a_har_filename_that_climbs_out_of_the_output_folder_is_refused(
    http, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    http._transport = FakeServer(200)
    http.create_http_client("api", BASE)

    with pytest.raises(ValueError, match="relative .har path within the output directory"):
        http.start_har_recording("../../escape.har")
    assert not (tmp_path.parent / "escape.har").exists()


def test_a_multipart_upload_is_recorded_without_reading_the_stream(http, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    http._transport = FakeServer(200)
    http.create_http_client("api", BASE)
    path = http.start_har_recording("up.har", include_bodies=True)
    upload = tmp_path / "a.txt"
    upload.write_text("hello", encoding="utf-8")

    http.http_post("/up", client="api", files={"file": str(upload)})

    assert http.stop_har_recording() == path
