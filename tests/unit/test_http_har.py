"""HAR recording through httpx2 event hooks: one entry per request sent, credentials masked."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx2
import pytest

from rf_httpx import _redaction
from rf_httpx.httpy import HTTPX

from .test_http_requests import BASE, FakeServer, get


@pytest.fixture
def http(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # outside a Robot run the recording goes under the working folder
    return HTTPX()


def record(http, *answers, **start):
    server = FakeServer(*(answers or (200,)))
    http._transport = server
    http.create_http_client("api", BASE)
    path = http.start_har_recording("t.har", **start)
    return server, path


def entries(http, path):
    http.stop_har_recording()
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)["log"]["entries"]


def test_each_request_is_one_entry_with_its_status_and_timings(http):
    _, path = record(http, httpx2.Response(201, json={"ok": 1}))

    get(http, "/orders", params={"page": "2"})

    (entry,) = entries(http, path)
    assert entry["request"]["method"] == "GET"
    assert entry["request"]["url"] == f"{BASE}/orders?page=2"
    assert entry["request"]["queryString"] == [{"name": "page", "value": "2"}]
    assert entry["response"]["status"] == 201
    assert entry["response"]["httpVersion"] == "HTTP/1.1"
    assert entry["response"]["content"]["size"] == len(b'{"ok":1}')
    assert {"dns", "connect", "ssl", "send", "wait", "receive"} <= set(entry["timings"])
    assert entry["time"] >= 0


def test_a_redirect_followed_is_two_entries(http):
    server = FakeServer(
        httpx2.Response(302, headers={"Location": "/new"}), httpx2.Response(200, json={})
    )
    http._transport = server
    http.create_http_client("api", BASE)
    path = http.start_har_recording("t.har")

    get(http, "/old", follow_redirects=True)

    first, second = entries(http, path)
    assert first["response"]["status"] == 302
    assert first["response"]["redirectURL"] == "/new"
    assert second["request"]["url"] == f"{BASE}/new" and second["response"]["status"] == 200


def test_every_retry_is_recorded(http, monkeypatch):
    monkeypatch.setattr("rf_httpx._request.time.sleep", lambda _: None)
    _, path = record(http, 503, 503, 200)

    get(http, expected_status="2xx", retries=2)

    assert [e["response"]["status"] for e in entries(http, path)] == [503, 503, 200]


def test_a_failed_connection_is_an_entry_with_status_zero(http):
    _, path = record(http, httpx2.ConnectError("refused"))

    with pytest.raises(ConnectionError):
        get(http)

    (entry,) = entries(http, path)
    assert entry["response"]["status"] == 0 and entry["_error"] == "ConnectError"


def test_credentials_are_masked_in_headers_urls_and_bodies(http):
    _, path = record(
        http, httpx2.Response(200, json={"token": "t-9", "name": "x"}), include_bodies=True
    )

    http.http_post(
        f"{BASE}/login?api_key=k-1&page=1",
        headers={"Authorization": "Bearer abc", "X-Plain": "ok"},
        json={"user": "ada", "password": "pw-1"},
    )

    (entry,) = entries(http, path)
    text = json.dumps(entry)
    for secret in ("Bearer abc", "k-1", "pw-1", "t-9"):
        assert secret not in text
    sent = {h["name"].lower(): h["value"] for h in entry["request"]["headers"]}
    assert sent["authorization"] == "***redacted***" and sent["x-plain"] == "ok"
    assert "page=1" in entry["request"]["url"]
    assert '"user": "ada"' in entry["request"]["postData"]["text"]
    assert '"name": "x"' in entry["response"]["content"]["text"]


def test_bodies_are_left_out_unless_asked_for(http):
    _, path = record(http)

    http.http_post(f"{BASE}/p", json={"a": 1})

    (entry,) = entries(http, path)
    assert "postData" not in entry["request"] and "text" not in entry["response"]["content"]


def test_a_body_over_the_limit_is_omitted(http):
    _, path = record(http, include_bodies=True, max_body_bytes=5)

    http.http_post(f"{BASE}/p", json={"a": "long enough to pass five bytes"})

    (entry,) = entries(http, path)
    assert "exceeds configured capture limit" in entry["request"]["postData"]["text"]


def test_an_upload_is_never_read_for_the_recording(http, tmp_path):
    _, path = record(http, include_bodies=True)
    report = tmp_path / "r.txt"
    report.write_text("file-bytes-not-recorded")

    http.http_post(f"{BASE}/up", files={"f": str(report)})

    (entry,) = entries(http, path)
    assert "file-bytes-not-recorded" not in json.dumps(entry)
    assert entry["request"]["postData"]["mimeType"].startswith("multipart/form-data")


def test_a_second_recording_needs_the_first_to_stop(http):
    record(http)

    with pytest.raises(RuntimeError, match="Stop the active HAR recording"):
        http.start_har_recording("again.har")


def test_stopping_without_a_recording_says_so(http):
    with pytest.raises(RuntimeError, match="No HAR recording is active"):
        http.stop_har_recording()


def test_a_client_made_before_the_recording_is_recorded_too(http):
    http._transport = FakeServer(200)
    http.create_http_client("early", BASE)
    path = http.start_har_recording("t.har")

    http.http_get("/x", client="early")

    assert len(entries(http, path)) == 1


def test_requests_after_stopping_are_not_recorded(http):
    _, path = record(http)
    get(http)
    http.stop_har_recording()

    get(http)

    with Path(path).open(encoding="utf-8") as handle:
        assert len(json.load(handle)["log"]["entries"]) == 1


class Echo(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_timings_come_from_the_connection_on_a_real_socket(http):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Echo)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        http.create_http_client("live", f"http://127.0.0.1:{server.server_port}")
        path = http.start_har_recording("live.har")

        http.http_get("/a", client="live")
        http.http_get("/b", client="live")

        first, second = entries(http, path)
    finally:
        server.shutdown()
        server.server_close()
        http.close_all_http_clients()
    assert first["timings"]["connect"] >= 0, "the first call opens the connection"
    assert second["timings"]["connect"] == -1, "the second reuses it"
    assert first["timings"]["ssl"] == -1  # plain http
    for entry in (first, second):
        timings = entry["timings"]
        assert timings["send"] >= 0 and timings["wait"] >= 0 and timings["receive"] >= 0
        assert entry["time"] == pytest.approx(
            max(timings["connect"], 0) + timings["send"] + timings["wait"] + timings["receive"]
        )


def test_a_recording_masks_credentials_unless_asked_not_to(http):
    _, path = record(http, httpx2.Response(200, json={"token": "abc123"}))
    get(http, "/x", headers={"Authorization": "Bearer top-secret"})
    text = json.dumps(entries(http, path))
    assert "top-secret" not in text and "abc123" not in text

    _, path = record(http, httpx2.Response(200, json={"token": "abc123"}), unmask_secrets=True)
    get(http, "/x", headers={"Authorization": "Bearer top-secret"})
    text = json.dumps(entries(http, path))
    assert "Bearer top-secret" in text and "NOT masked" in text
    assert not _redaction.is_unmasked()  # the recording does not leave unmasking on


def test_a_recording_can_stay_masked_when_the_library_is_unmasked(http):
    _redaction.set_unmasked(True)
    _, path = record(http, httpx2.Response(200, json={"ok": 1}), unmask_secrets=False)
    get(http, "/x", headers={"Authorization": "Bearer top-secret"})
    assert "top-secret" not in json.dumps(entries(http, path))
    _, path = record(http, httpx2.Response(200, json={"ok": 1}))
    get(http, "/x", headers={"Authorization": "Bearer top-secret"})
    assert "Bearer top-secret" in json.dumps(entries(http, path))


def test_a_repeated_header_is_one_entry_each_in_the_recording(http):
    reply = httpx2.Response(
        200,
        headers=[("Set-Cookie", "a=1; Path=/"), ("Set-Cookie", "b=2; Path=/"), ("X-One", "x")],
        json={},
    )
    _, path = record(http, reply)
    get(http, "/x", headers={"Accept": "application/json"})
    response_headers = entries(http, path)[0]["response"]["headers"]
    cookies = [h["value"] for h in response_headers if h["name"].lower() == "set-cookie"]
    assert cookies == ["***redacted***", "***redacted***"]  # two entries, both masked
