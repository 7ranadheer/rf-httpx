"""Log Request, Get cURL Command, trace headers, name masking and the hint written on failure."""

from __future__ import annotations

import json
import re

import httpx2
import pytest
from assertionengine import AssertionOperator as Op

from rf_httpx import _redaction, httpy
from rf_httpx.httpy import HTTPX

from .test_http_requests import BASE, connect


@pytest.fixture(autouse=True)
def fresh_masking():
    _redaction.mask_names([], reset=True)
    yield
    _redaction.mask_names([], reset=True)


@pytest.fixture(autouse=True)
def unmask_off():
    _redaction.set_unmasked(False)
    yield
    _redaction.set_unmasked(False)


@pytest.fixture
def http():
    return HTTPX()


@pytest.fixture
def warned(monkeypatch):
    lines: list[str] = []
    monkeypatch.setattr(httpy.logger, "warn", lines.append)
    return lines


@pytest.fixture
def logged(monkeypatch):
    lines: list[str] = []
    monkeypatch.setattr(httpy.logger, "info", lines.append)
    monkeypatch.setattr("rf_httpx._request.logger.info", lines.append)
    monkeypatch.setattr("rf_httpx._diagnostics.logger.info", lines.append)
    return lines


# ── cURL ──────────────────────────────────────────────────────────────────────


def test_a_get_becomes_a_plain_curl(http):
    connect(http)
    resp = http.http_get("/orders/7", client="api", params={"expand": "items"})
    command = http.get_curl_command(resp)
    assert f"'{BASE}/orders/7?expand=items'" in command and "-X" not in command
    assert "user-agent" not in command.lower() and "accept" not in command.lower()


def test_a_post_carries_its_method_headers_and_json_body(http):
    connect(http)
    resp = http.http_post("/orders", client="api", json={"sku": "A1", "qty": 2})
    command = http.get_curl_command(resp)
    assert "-X POST" in command
    assert "-H 'Content-Type: application/json'" in command
    assert """--data-raw '{"sku":"A1","qty":2}'""" in command


def test_head_uses_the_head_flag(http):
    connect(http)
    assert " -I " in http.get_curl_command(http.http_head("/x", client="api")).replace("\\\n ", " ")


def test_credentials_are_masked_unless_asked_for(http):
    connect(http)
    resp = http.http_post(
        "/login?api_key=k-1&page=2",
        client="api",
        headers={"Authorization": "Bearer top-secret", "X-Plain": "ok"},
        json={"user": "ada", "password": "hunter2"},
    )
    masked = http.get_curl_command(resp)
    assert "top-secret" not in masked and "hunter2" not in masked and "k-1" not in masked
    assert "***redacted***" in masked and "X-Plain: ok" in masked and "page=2" in masked
    revealed = http.get_curl_command(resp, unmask_secrets=True)
    assert "Bearer top-secret" in revealed and "hunter2" in revealed and "api_key=k-1" in revealed


def test_form_fields_are_masked_in_the_command(http):
    connect(http)
    resp = http.http_post("/login", client="api", data={"user": "ada", "password": "hunter2"})
    command = http.get_curl_command(resp)
    assert "hunter2" not in command and "user=ada" in command


def test_a_multipart_upload_is_noted_not_reproduced(http, tmp_path):
    connect(http)
    path = tmp_path / "a.txt"
    path.write_text("file text")
    resp = http.http_post("/up", client="api", files={"doc": str(path)})
    command = http.get_curl_command(resp)
    assert "file text" not in command and "--data-raw" not in command
    assert "# multipart upload" in command


def test_the_command_is_shell_safe(http):
    connect(http)
    resp = http.http_post("/x", client="api", content="it's a 'test'; rm -rf /")
    command = http.get_curl_command(resp)
    assert "it'\"'\"'s" in command  # shlex quoting keeps the single quotes inside one argument


def test_a_response_without_a_request_is_reported(http):
    with pytest.raises(ValueError, match="no request"):
        http.get_curl_command(httpx2.Response(200))


# ── Log Request ───────────────────────────────────────────────────────────────


def test_log_request_shows_the_request_as_sent_and_masked(http, logged):
    connect(http, headers={"X-Team": "qa"})
    resp = http.http_post(
        "/orders?token=t-1",
        client="api",
        headers={"Authorization": "Bearer top-secret"},
        json={"sku": "A1", "password": "hunter2"},
    )
    http.log_request(resp)
    text = logged[-1]
    assert text.startswith("━━━ Request ━━━") and "Method  : POST" in text
    assert "/orders?token=%2A%2A%2Aredacted%2A%2A%2A" in text or "***redacted***" in text
    assert "x-team: qa" in text.lower()
    assert "top-secret" not in text and "hunter2" not in text and "t-1" not in text
    assert '"sku": "A1"' in text or '"sku":"A1"' in text


def test_log_request_can_leave_out_or_cut_the_body(http, logged):
    connect(http)
    resp = http.http_post("/x", client="api", content="x" * 100)
    http.log_request(resp, log_body=False)
    assert "Body" not in logged[-1]
    http.log_request(resp, max_body_length=10)
    assert "truncated at 10 chars" in logged[-1]


def test_log_request_names_a_multipart_body_without_showing_it(http, logged, tmp_path):
    connect(http)
    path = tmp_path / "a.txt"
    path.write_text("file text")
    http.log_request(http.http_post("/up", client="api", files={"doc": str(path)}))
    assert "multipart upload" in logged[-1] and "file text" not in logged[-1]


def test_log_response_masks_the_url_and_the_same_headers_as_the_har(http, logged):
    connect(http, httpx2.Response(200, headers={"X-Api-Key": "k-9", "X-Plain": "ok"}, json={}))
    http.log_response(http.http_get("/x?token=t-1", client="api"))
    text = logged[-1]
    assert "k-9" not in text and "t-1" not in text and "x-plain: ok" in text.lower()


# ── Trace headers ─────────────────────────────────────────────────────────────


def test_trace_headers_are_new_for_every_call(http, logged):
    server = connect(http)
    http.set_trace_headers()
    first_response = http.http_get("/a", client="api")
    http.http_get("/b", client="api")
    first, second = server.sent
    for sent in (first, second):
        assert re.fullmatch(r"[0-9a-f]{32}", sent.headers["x-request-id"])
        assert re.fullmatch(r"00-[0-9a-f]{32}-[0-9a-f]{16}-01", sent.headers["traceparent"])
    assert first.headers["x-request-id"] != second.headers["x-request-id"]
    assert first.headers["traceparent"] != second.headers["traceparent"]
    assert first_response.request.headers["x-request-id"] in " ".join(logged)


def test_a_header_set_on_the_call_is_not_replaced(http):
    server = connect(http)
    http.set_trace_headers()
    http.http_get("/a", client="api", headers={"x-request-id": "mine", "traceparent": "tp"})
    assert server.sent[0].headers["x-request-id"] == "mine"
    assert server.sent[0].headers["traceparent"] == "tp"


def test_the_header_name_and_traceparent_can_be_chosen(http):
    server = connect(http)
    http.set_trace_headers(request_id_header="X-Correlation-ID", traceparent=False)
    http.http_get("/a", client="api")
    assert "x-correlation-id" in server.sent[0].headers
    assert (
        "traceparent" not in server.sent[0].headers and "x-request-id" not in server.sent[0].headers
    )


def test_traceparent_alone_is_allowed(http):
    server = connect(http)
    http.set_trace_headers(request_id_header=None)
    http.http_get("/a", client="api")
    assert "traceparent" in server.sent[0].headers and "x-request-id" not in server.sent[0].headers


def test_trace_headers_need_something_to_send(http):
    with pytest.raises(ValueError, match="nothing to send"):
        http.set_trace_headers(request_id_header=None, traceparent=False)


def test_clearing_stops_trace_headers(http):
    server = connect(http)
    http.set_trace_headers()
    http.clear_trace_headers()
    http.http_get("/a", client="api")
    assert "x-request-id" not in server.sent[0].headers


def test_a_retry_keeps_the_ids_of_its_call(http, no_sleep_patch):
    server = connect(http, 503, 200)
    http.set_trace_headers()
    http.http_get("/a", client="api", expected_status="2xx", retries=1)
    ids = {sent.headers["x-request-id"] for sent in server.sent}
    assert len(server.sent) == 2 and len(ids) == 1


@pytest.fixture
def no_sleep_patch(monkeypatch):
    monkeypatch.setattr("rf_httpx._request.time.sleep", lambda _s: None)


# ── Mask Sensitive Names ──────────────────────────────────────────────────────


def test_added_names_are_masked_everywhere(http, logged):
    connect(http)
    http.mask_sensitive_names("X-Tenant-Key", "national_id")
    resp = http.http_post(
        "/p?x_tenant_key=q-1",
        client="api",
        headers={"X-Tenant-Key": "tk-1"},
        json={"nationalId": "n-1", "name": "Ada"},
    )
    http.log_request(resp)
    command = http.get_curl_command(resp)
    for text in (logged[-1], command):
        assert "tk-1" not in text and "n-1" not in text and "q-1" not in text
        assert "Ada" in text


def test_names_are_compared_without_case_dashes_or_underscores(http):
    _redaction.mask_names(["Tenant Key"])
    assert _redaction.sensitive("x-tenant-key") is False  # whole name, not a fragment
    assert _redaction.sensitive("TENANT_KEY") and _redaction.sensitive("tenant-key")


def test_reset_forgets_added_names(http):
    http.mask_sensitive_names("ssn2")
    http.mask_sensitive_names(reset=True)
    assert not _redaction.sensitive("ssn2")


def test_an_empty_name_is_rejected(http):
    with pytest.raises(ValueError, match="letter or a digit"):
        http.mask_sensitive_names("--")


def test_error_bodies_use_the_added_names(http):
    connect(http, httpx2.Response(500, json={"nationalId": "n-1", "detail": "boom"}))
    http.mask_sensitive_names("national_id")
    with pytest.raises(AssertionError) as raised:
        http.http_get("/x", client="api", expected_status="2xx")
    assert "n-1" not in str(raised.value) and "boom" in str(raised.value)


# ── The hint on failure ───────────────────────────────────────────────────────


def test_a_wrong_status_logs_a_masked_command(http, logged):
    connect(http, 500)
    with pytest.raises(AssertionError):
        http.http_get(
            "/x", client="api", headers={"Authorization": "Bearer top-secret"}, expected_status=200
        )
    hint = next(line for line in logged if line.startswith("Reproduce with"))
    assert "curl " in hint and "top-secret" not in hint


@pytest.mark.parametrize(
    "call",
    [
        lambda h, r: h.get_response_status(r, Op.equal, 404),
        lambda h, r: h.get_response_header(r, "X-Missing", Op.equal, "x"),
        lambda h, r: h.get_response_cookie(r, "nope", Op.equal, "x"),
        lambda h, r: h.get_response_time(r, Op["<"], -1),
        lambda h, r: h.get_response_body(r, Op.contains, "zzz"),
        lambda h, r: h.get_response_json(r, "ok", Op.equal, False),
        lambda h, r: h.assert_json_schema(r, {"type": "array"}),
    ],
)
def test_a_failed_assertion_logs_a_masked_command(http, logged, call):
    connect(http)
    resp = http.http_get("/x", client="api", headers={"Authorization": "Bearer top-secret"})
    with pytest.raises(AssertionError):
        call(http, resp)
    hint = next(line for line in logged if line.startswith("Reproduce with"))
    assert "curl " in hint and "top-secret" not in hint


def test_a_passing_assertion_logs_no_command(http, logged):
    connect(http)
    http.get_response_status(http.http_get("/x", client="api"), Op.equal, 200)
    assert not any(line.startswith("Reproduce with") for line in logged)


def test_a_failure_on_a_hand_made_response_still_raises_the_assertion(http, logged):
    with pytest.raises(AssertionError):
        http.get_response_status(httpx2.Response(200), Op.equal, 404)
    assert not any(line.startswith("Reproduce with") for line in logged)


def test_the_response_json_in_the_log_is_still_valid_json():
    assert json.loads(_redaction.redact_json_text('{"a": 1, "token": "t"}')) == {
        "a": 1,
        "token": _redaction.MASK,
    }


# ── unmasking for debugging ───────────────────────────────────────────────────


def _login(http):
    connect(http)
    return http.http_post(
        "/login?api_key=k-1",
        client="api",
        headers={"Authorization": "Bearer top-secret"},
        json={"user": "ada", "password": "hunter2"},
    )


def test_log_request_and_response_are_masked_by_default(http, logged, warned):
    resp = _login(http)
    http.log_request(resp)
    http.log_response(resp)
    text = "\n".join(logged)
    assert "top-secret" not in text and "hunter2" not in text and "k-1" not in text
    assert warned == []


def test_log_request_can_unmask_one_entry_and_warns(http, logged, warned):
    resp = _login(http)
    http.log_request(resp, unmask_secrets=True)
    assert "Bearer top-secret" in logged[-1] and "hunter2" in logged[-1] and "k-1" in logged[-1]
    assert any("NOT masked" in line for line in warned)
    http.log_request(resp)  # the next call is masked again
    assert "top-secret" not in logged[-1] and "hunter2" not in logged[-1]


def test_log_response_can_unmask_one_entry(http, logged, warned, monkeypatch):
    connect(http)
    resp = httpx2.Response(
        200, json={"token": "abc123", "ok": True}, request=httpx2.Request("GET", f"{BASE}/x")
    )
    http.log_response(resp)
    assert "abc123" not in logged[-1]
    http.log_response(resp, unmask_secrets=True)
    assert "abc123" in logged[-1] and warned


def test_the_failure_hint_follows_the_library_switch(http, logged, monkeypatch):
    resp = _login(http)
    _redaction.set_unmasked(True)
    assert "hunter2" in http.get_curl_command(resp)
    _redaction.set_unmasked(False)
    assert "hunter2" not in http.get_curl_command(resp)


def test_the_library_switch_comes_from_the_argument_or_the_environment(monkeypatch, warned):
    for name in ("CI", "GITLAB_CI", _redaction.CI_OVERRIDE_ENV, _redaction.SWITCH_ENV):
        monkeypatch.delenv(name, raising=False)
    HTTPX()
    assert not _redaction.is_unmasked() and warned == []
    HTTPX(unmask_secrets=True)
    assert _redaction.is_unmasked() and "ON" in warned[-1]
    HTTPX()
    assert not _redaction.is_unmasked()
    monkeypatch.setenv(_redaction.SWITCH_ENV, "true")
    HTTPX()
    assert _redaction.is_unmasked()


def test_the_library_switch_is_ignored_on_ci_unless_allowed(monkeypatch, warned):
    monkeypatch.setenv("GITLAB_CI", "true")
    monkeypatch.delenv(_redaction.CI_OVERRIDE_ENV, raising=False)
    HTTPX(unmask_secrets=True)
    assert not _redaction.is_unmasked() and "CI" in warned[-1]
    monkeypatch.setenv(_redaction.CI_OVERRIDE_ENV, "true")
    HTTPX(unmask_secrets=True)
    assert _redaction.is_unmasked()
    monkeypatch.setenv("CI", "false")
    monkeypatch.delenv("GITLAB_CI")
    monkeypatch.delenv(_redaction.CI_OVERRIDE_ENV)
    HTTPX(unmask_secrets=True)
    assert _redaction.is_unmasked()  # CI=false is not a CI run


def test_an_api_key_under_any_header_name_is_masked(http, logged):
    connect(http)
    http.set_api_key("api", "SECRET123", header="Ocp-Apim-Subscription-Key")
    resp = http.http_get("/x", client="api")
    http.log_request(resp)
    assert "SECRET123" not in logged[-1] and "SECRET123" not in http.get_curl_command(resp)


def test_a_schema_failure_does_not_print_a_credential(http):
    connect(http)
    resp = httpx2.Response(
        200, json={"api_key": "SECRET123"}, request=httpx2.Request("GET", f"{BASE}/x")
    )
    with pytest.raises(AssertionError) as raised:
        http.assert_json_schema(
            resp, {"type": "object", "properties": {"api_key": {"type": "integer"}}}
        )
    assert "SECRET123" not in str(raised.value)


def test_json_match_does_not_print_a_nested_credential():
    from rf_httpx._match import compare_json

    lines = compare_json({"user": {"password": "hunter2"}}, {"user": "x"})
    assert lines and all("hunter2" not in line for line in lines)


def test_a_keyword_can_override_the_library_setting_either_way(http, logged, warned):
    resp = _login(http)
    # Library masks (the default): one call can unmask, and the next is masked again.
    http.log_request(resp, unmask_secrets=True)
    assert "hunter2" in logged[-1]
    http.log_request(resp, unmask_secrets=None)
    assert "hunter2" not in logged[-1]
    # Library unmasks: one call can stay masked, and the next follows the library again.
    _redaction.set_unmasked(True)
    http.log_request(resp)
    assert "hunter2" in logged[-1]
    http.log_request(resp, unmask_secrets=False)
    assert "hunter2" not in logged[-1] and "top-secret" not in logged[-1]
    assert "hunter2" not in http.get_curl_command(resp, unmask_secrets=False)
    assert "hunter2" in http.get_curl_command(resp)
    http.log_request(resp)
    assert "hunter2" in logged[-1]


# ── a recording left open, and credentials on a redirect ──────────────────────


class _Data:
    full_name = "Suite.Test"


def test_a_test_that_ends_with_a_recording_open_does_not_block_the_next(
    http, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    connect(http)
    http.start_har_recording("a.har")
    http.end_test(_Data(), type("R", (), {"passed": True, "status": "PASS", "message": ""})())
    assert http._har is None
    http.start_har_recording("b.har")  # would have raised before
    http.stop_har_recording()


def _redirecting(http, *, location, **client):
    seen = []

    class Server(httpx2.BaseTransport):
        def handle_request(self, request):
            request.read()
            seen.append(request)
            if len(seen) == 1:
                return httpx2.Response(302, headers={"Location": location}, request=request)
            return httpx2.Response(200, json={}, request=request)

    http._transport = Server()
    http.create_http_client("api", "https://a.test", follow_redirects=True, **client)
    return seen


def test_credential_headers_do_not_follow_a_redirect_to_another_host(http):
    seen = _redirecting(http, location="https://b.test/x")
    http.set_api_key("api", "SECRET", header="Ocp-Apim-Subscription-Key")
    http.set_bearer_token("api", "tok")
    http.http_get("/r", client="api", headers={"X-Plain": "ok", "X-Service-Token": "t2"})
    first, second = seen
    assert first.headers["Ocp-Apim-Subscription-Key"] == "SECRET"
    assert "Ocp-Apim-Subscription-Key" not in second.headers
    assert "Authorization" not in second.headers and "X-Service-Token" not in second.headers
    assert second.headers["X-Plain"] == "ok"


def test_credential_headers_stay_on_the_same_host_and_on_an_https_upgrade(http):
    seen = _redirecting(http, location="https://a.test/next")
    http.set_api_key("api", "SECRET")
    http.http_get("/r", client="api")
    assert seen[1].headers["X-API-Key"] == "SECRET"


def test_an_hmac_signature_header_does_not_follow_a_redirect(http):
    seen = _redirecting(http, location="https://b.test/x")
    http.set_hmac_signing("api", "shh", header="X-Edge-Auth-Code")
    http.http_get("/r", client="api")
    assert "X-Edge-Auth-Code" in seen[0].headers and "X-Edge-Auth-Code" not in seen[1].headers


def test_log_response_lists_a_repeated_header_once_per_value(http, logged):
    connect(http)
    resp = httpx2.Response(
        200,
        headers=[("Set-Cookie", "a=1"), ("Set-Cookie", "b=2")],
        request=httpx2.Request("GET", f"{BASE}/x"),
    )
    http.log_response(resp, log_body=False)
    assert logged[-1].count("Set-Cookie") + logged[-1].count("set-cookie") == 2


def test_one_client_that_fails_to_close_does_not_leave_the_others_open(http):
    connect(http)
    http.create_http_client("second", BASE)
    closed = []
    first, second = http._clients["api"], http._clients["second"]

    def broken():
        raise OSError("socket gone")

    first.close = broken
    second.close = lambda: closed.append("second")
    with pytest.raises(AssertionError, match="client 'api' did not close: socket gone"):
        http.close_all_http_clients()
    assert closed == ["second"] and http._clients == {}
