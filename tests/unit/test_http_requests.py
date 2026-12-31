"""RFHTTPX on httpx2: URLs, bodies, status checks, retries, redirects, errors, getters and secrets.

Nothing leaves the process: every client is given a transport that records what it was asked to
send and replays canned answers.
"""

import base64
import json

import httpx2
import pytest
from assertionengine import AssertionOperator as Op

from rf_httpx import httpy
from rf_httpx._body import NOT_SET, build_body
from rf_httpx.httpy import HTTPX

BASE = "http://api.example.test"


class FakeServer(httpx2.BaseTransport):
    """Records requests and replays answers in order; the last one repeats. An Exception is raised."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent: list[httpx2.Request] = []

    def handle_request(self, request):
        request.read()
        self.sent.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx2.Response):
            answer.request = request
            return answer
        return httpx2.Response(answer, json={"ok": True}, request=request)


@pytest.fixture
def http():
    return HTTPX()


@pytest.fixture
def no_sleep(monkeypatch):
    waits = []
    monkeypatch.setattr("rf_httpx._request.time.sleep", waits.append)
    return waits


def connect(http, *answers, name="api", **client):
    server = FakeServer(*(answers or (200,)))
    http._transport = server
    http.create_http_client(name, BASE, **client)
    return server


def get(http, url="/x", **kwargs):
    return http.http_get(url, client="api", **kwargs)


# ── URL building ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/users", f"{BASE}/users"),
        ("users", f"{BASE}/users"),
        ("httpbin/get", f"{BASE}/httpbin/get"),  # starts with "http" but is relative
        ("http-status/200", f"{BASE}/http-status/200"),
        ("httpd", f"{BASE}/httpd"),
        ("http://other.example.test/x", "http://other.example.test/x"),
        ("HTTP://other.example.test/x", "http://other.example.test/x"),
    ],
)
def test_only_a_scheme_makes_a_path_absolute(http, path, expected):
    server = connect(http)

    get(http, path)

    assert str(server.sent[0].url) == expected


def test_the_base_url_trailing_slash_is_ignored(http):
    server = FakeServer(200)
    http._transport = server
    http.create_http_client("slash", BASE + "/")

    http.http_get("/users", client="slash")

    assert str(server.sent[0].url) == f"{BASE}/users"


def test_a_full_url_needs_no_client(http):
    server = FakeServer(200)
    http._transport = server

    http.http_get(f"{BASE}/ping", params={"a": "1"})

    assert str(server.sent[0].url) == f"{BASE}/ping?a=1"


def test_a_path_without_a_client_says_what_to_do(http):
    http._transport = FakeServer(200)

    with pytest.raises(ValueError, match=r"this is a path, not a full URL.*client=<name>"):
        http.http_get("/users")


@pytest.mark.parametrize("path", ["", "   ", None])
def test_an_empty_url_is_rejected(http, path):
    connect(http)

    with pytest.raises(ValueError, match="url is empty"):
        get(http, path)


def test_an_unknown_alias_lists_the_available_ones(http):
    connect(http)

    with pytest.raises(RuntimeError, match=r"(?s)No client named 'nope'.*\['api'\]"):
        http.http_get("/x", client="nope")


# ── timeouts, headers, cookies, auth ──────────────────────────────────────────


def test_the_library_default_timeout_is_thirty_seconds(http):
    server = connect(http)

    get(http)

    assert server.sent[0].extensions["timeout"]["read"] == 30.0


def test_client_timeout_is_the_default_and_a_call_can_override_it(http):
    server = connect(http, timeout=7)

    get(http)
    get(http, timeout=2)
    get(http, timeout={"connect": 1, "read": 9})

    first, second, third = (r.extensions["timeout"] for r in server.sent)
    assert first["read"] == 7 and second["read"] == 2
    assert third["connect"] == 1 and third["read"] == 9


@pytest.mark.parametrize("bad", [0, -1, True, "fast", {"idle": 3}, {}])
def test_a_timeout_that_cannot_work_is_rejected_before_sending(http, bad):
    server = connect(http)

    with pytest.raises(ValueError, match="timeout"):
        get(http, timeout=bad)

    assert not server.sent


def test_client_headers_apply_and_a_call_header_overrides_them(http):
    server = connect(http, headers={"X-A": "client", "X-B": "client"})

    get(http, headers={"X-B": "call"})

    assert server.sent[0].headers["X-A"] == "client"
    assert server.sent[0].headers["X-B"] == "call"


def test_cookies_are_sent_as_a_cookie_header(http):
    server = connect(http)

    get(http, cookies={"sid": "abc", "theme": "dark"})

    assert server.sent[0].headers["Cookie"] == "sid=abc; theme=dark"


def test_call_cookies_are_added_to_the_session_cookies_for_that_call_only(http):
    server = connect(http)
    http._clients["api"].cookies.set("session", "s1", domain=httpx2.URL(BASE).host)

    get(http, cookies={"a": "1"})
    get(http)

    first, second = server.sent[0].headers["Cookie"], server.sent[1].headers["Cookie"]
    assert set(first.split("; ")) == {"session=s1", "a=1"}
    assert second == "session=s1"


def test_call_cookies_follow_a_redirect_on_the_same_host(http):
    server = connect(
        http,
        httpx2.Response(302, headers={"Location": f"{BASE}/next"}),
        httpx2.Response(200, json={}),
        follow_redirects=True,
    )

    get(http, "/start", cookies={"a": "1"})

    assert [r.url.path for r in server.sent] == ["/start", "/next"]
    assert "a=1" in server.sent[1].headers["Cookie"]


def test_a_call_can_carry_its_own_basic_auth(http):
    server = connect(http)

    get(http, auth=("ada", "pw"))

    assert base64.b64decode(server.sent[0].headers["Authorization"][6:]) == b"ada:pw"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"retries": -1}, "retries must be a whole number"),
        ({"retries": True}, "retries must be a whole number"),
        ({"retry_interval": -1}, "retry_interval must not be negative"),
        ({"auth": "ada"}, "auth must be"),
    ],
)
def test_wrong_value_kinds_are_named_before_sending(http, kwargs, message):
    server = connect(http)

    with pytest.raises(ValueError, match=message):
        get(http, **kwargs)

    assert not server.sent


# ── redirects ─────────────────────────────────────────────────────────────────


def redirecting():
    return FakeServer(
        httpx2.Response(302, headers={"Location": "/new"}),
        httpx2.Response(200, json={"at": "new"}),
    )


def test_a_redirect_is_returned_not_followed_by_default(http):
    http._transport = server = redirecting()
    http.create_http_client("api", BASE)

    response = get(http, "/old")

    assert response.status_code == 302
    assert response.headers["Location"] == "/new"
    assert len(server.sent) == 1


def test_a_call_can_follow_redirects(http):
    http._transport = server = redirecting()
    http.create_http_client("api", BASE)

    response = get(http, "/old", follow_redirects=True)

    assert response.status_code == 200 and len(server.sent) == 2


def test_a_client_can_follow_redirects_and_a_call_can_decline(http):
    http._transport = redirecting()
    http.create_http_client("api", BASE, follow_redirects=True)
    assert get(http, "/old").status_code == 200

    http._transport = redirecting()
    http.create_http_client("api", BASE, follow_redirects=True)
    assert get(http, "/old", follow_redirects=False).status_code == 302


# ── request bodies ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("payload", [{"a": 1, "b": [1, 2]}, [1, 2, 3], {}, []])
def test_a_dict_or_list_is_sent_as_json_and_the_content_type_is_added(http, payload):
    server = connect(http)

    http.http_post("/p", client="api", json=payload)

    request = server.sent[0]
    assert json.loads(request.content) == payload
    assert request.headers["Content-Type"] == "application/json"


def test_json_null_is_a_body_and_leaving_json_out_is_not(http):
    server = connect(http)

    http.http_post("/p", client="api", json=None)
    http.http_post("/p", client="api")

    assert server.sent[0].content == b"null"
    assert server.sent[1].content == b"" and "Content-Type" not in server.sent[1].headers


def test_json_text_is_checked_and_sent_as_written(http):
    server = connect(http)

    http.http_post("/p", client="api", json='{"a":   1}')

    assert server.sent[0].content == b'{"a":   1}'
    assert server.sent[0].headers["Content-Type"] == "application/json"


def test_json_text_that_is_not_json_says_so_and_sends_nothing(http):
    server = connect(http)

    with pytest.raises(ValueError, match=r"json= got text that is not valid JSON.*content="):
        http.http_post("/p", client="api", json="{not json")

    assert not server.sent


def test_json_keeps_non_ascii_text_readable_and_utf8_encoded(http):
    server = connect(http)

    http.http_post("/p", client="api", json={"name": "Zoë"})

    assert server.sent[0].content == '{"name":"Zoë"}'.encode()


@pytest.mark.parametrize("content_type", ["application/vnd.api+json", "application/json"])
def test_a_json_content_type_you_set_is_kept(http, content_type):
    server = connect(http)

    http.http_post("/p", client="api", json={"a": 1}, headers={"Content-Type": content_type})

    assert server.sent[0].headers["Content-Type"] == content_type


def test_a_client_content_type_is_kept_for_json(http):
    server = connect(http, headers={"Content-Type": "application/vnd.api+json"})

    http.http_post("/p", client="api", json={"a": 1})

    assert server.sent[0].headers["Content-Type"] == "application/vnd.api+json"


def test_data_is_sent_as_form_fields(http):
    server = connect(http)

    http.http_post("/p", client="api", data={"user": "ada", "tags": ["a", "b"], "n": 3})

    request = server.sent[0]
    assert request.content == b"user=ada&tags=a&tags=b&n=3"
    assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"


@pytest.mark.parametrize(
    ("content", "expected"),
    [("a,b\n1,2", b"a,b\n1,2"), (b"\x00\x01", b"\x00\x01"), ("Zoë", "Zoë".encode())],
)
def test_content_is_sent_exactly_as_given(http, content, expected):
    server = connect(http)

    http.http_post("/p", client="api", content=content, headers={"Content-Type": "text/csv"})

    assert server.sent[0].content == expected
    assert server.sent[0].headers["Content-Type"] == "text/csv"


def test_content_adds_no_content_type_of_its_own(http):
    server = connect(http)

    http.http_post("/p", client="api", content="raw")

    assert "Content-Type" not in server.sent[0].headers


def test_no_body_sends_nothing_and_adds_no_content_type(http):
    server = connect(http)

    http.http_post("/p", client="api")

    assert server.sent[0].content == b"" and "Content-Type" not in server.sent[0].headers


@pytest.mark.parametrize("verb", ["http_put", "http_patch"])
def test_put_and_patch_take_every_body_style(http, verb):
    server = connect(http)

    getattr(http, verb)("/p", client="api", json={"a": 1})
    getattr(http, verb)("/p", client="api", data={"a": "1"})
    getattr(http, verb)("/p", client="api", content="x")

    assert [r.content for r in server.sent] == [b'{"a":1}', b"a=1", b"x"]


def test_delete_takes_json_or_content(http):
    server = connect(http)

    http.http_delete("/d", client="api", json={"ids": [1, 2]})
    http.http_delete("/d", client="api", content="ids=1")

    assert server.sent[0].method == "DELETE"
    assert json.loads(server.sent[0].content) == {"ids": [1, 2]}
    assert server.sent[1].content == b"ids=1"


@pytest.mark.parametrize(
    ("method", "style", "message"),
    [
        ("GET", "json", r"GET does not send a body.*params="),
        ("HEAD", "content", "HEAD does not send a body"),
        ("OPTIONS", "data", "OPTIONS does not send a body"),
        ("DELETE", "data", r"DELETE does not take data=\. It takes json= and content="),
        ("DELETE", "files", r"DELETE does not take files="),
    ],
)
def test_a_verb_rejects_a_body_style_it_does_not_take(method, style, message):
    value = {"json": {}, "content": "x", "data": {"a": "1"}, "files": {"f": "x"}}[style]

    with pytest.raises(ValueError, match=message):
        build_body(method, f"[Http] {method} /x", **{style: value})


@pytest.mark.parametrize(
    "styles",
    [
        {"json": {}, "content": "x"},
        {"json": {}, "data": {"a": "1"}},
        {"json": {}, "files": {"f": "x"}},
        {"content": "x", "data": {"a": "1"}},
        {"content": "x", "files": {"f": "x"}},
    ],
)
def test_two_body_styles_together_are_rejected(http, styles):
    server = connect(http)

    with pytest.raises(ValueError, match="cannot be combined"):
        http.http_post("/p", client="api", **styles)

    assert not server.sent


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"data": "a=1"}, r"data= must be a dictionary.*content="),
        ({"content": {"a": 1}}, r"content= must be text or bytes.*json="),
        ({"content": 5}, "content= must be text or bytes"),
    ],
)
def test_a_body_of_the_wrong_kind_says_what_to_use(http, kwargs, message):
    server = connect(http)

    with pytest.raises(ValueError, match=message):
        http.http_post("/p", client="api", **kwargs)

    assert not server.sent


def test_json_that_cannot_be_written_is_named(http):
    connect(http)

    with pytest.raises(ValueError, match="json= cannot be written as JSON"):
        http.http_post("/p", client="api", json={"x": {1, 2}})
    with pytest.raises(ValueError, match="json= cannot be written as JSON"):
        http.http_post("/p", client="api", json={"x": float("nan")})


def test_the_default_of_json_is_a_marker_that_reads_as_absent():
    assert not NOT_SET and repr(NOT_SET) == "NOT_SET"


# ── file uploads ──────────────────────────────────────────────────────────────


def test_files_are_sent_as_multipart_with_their_data_fields(http, tmp_path):
    server = connect(http)
    report = tmp_path / "report.txt"
    report.write_text("hello upload")

    http.http_post("/up", client="api", files={"file": str(report)}, data={"kind": "pdf"})

    request = server.sent[0]
    assert request.headers["Content-Type"].startswith("multipart/form-data; boundary=")
    assert b'name="file"; filename="report.txt"' in request.content
    assert b"hello upload" in request.content and b'name="kind"' in request.content
    assert b"Content-Type: text/plain" in request.content


def test_a_file_can_name_its_content_type_or_come_from_memory(http, tmp_path):
    server = connect(http)
    blob = tmp_path / "blob.bin"
    blob.write_bytes(b"\x00\x01")

    http.http_post(
        "/up",
        client="api",
        files={
            "a": (str(blob), "application/x-custom"),
            "b": ("note.txt", b"in memory", "text/plain"),
        },
    )

    body = server.sent[0].content
    assert b"Content-Type: application/x-custom" in body
    assert b'filename="note.txt"' in body and b"in memory" in body


def test_one_field_can_repeat_with_a_list_of_pairs(http, tmp_path):
    server = connect(http)
    one, two = tmp_path / "1.txt", tmp_path / "2.txt"
    one.write_text("first")
    two.write_text("second")

    http.http_post("/up", client="api", files=[("img", str(one)), ("img", str(two))])

    body = server.sent[0].content
    assert body.count(b'name="img"') == 2 and b"first" in body and b"second" in body


def test_a_missing_file_is_named_and_nothing_is_sent(http, tmp_path):
    server = connect(http)

    with pytest.raises(FileNotFoundError, match=r"file for field 'file' not found"):
        http.http_post("/up", client="api", files={"file": str(tmp_path / "gone.txt")})

    assert not server.sent


@pytest.mark.parametrize("files", ["report.pdf", 5, [], [("only-one",)]])
def test_files_of_the_wrong_shape_are_rejected(http, files):
    connect(http)

    with pytest.raises(ValueError, match="files= must be a dictionary"):
        http.http_post("/up", client="api", files=files)


def test_a_multipart_content_type_header_is_refused_because_it_loses_the_boundary(http, tmp_path):
    connect(http)
    report = tmp_path / "r.txt"
    report.write_text("x")

    with pytest.raises(ValueError, match="remove the Content-Type header"):
        http.http_post(
            "/up",
            client="api",
            files={"f": str(report)},
            headers={"Content-Type": "multipart/form-data"},
        )


def test_a_retry_sends_the_file_again_from_the_start(http, tmp_path, no_sleep):
    server = connect(http, 503, 200)
    report = tmp_path / "r.txt"
    report.write_text("payload-bytes")

    http.http_post("/up", client="api", files={"f": str(report)}, expected_status="2xx", retries=1)

    assert len(server.sent) == 2
    assert all(b"payload-bytes" in request.content for request in server.sent)


# ── expected_status and retries ───────────────────────────────────────────────


def test_every_status_is_accepted_by_default(http):
    connect(http, 404)

    assert get(http).status_code == 404


def test_expected_status_fails_the_call_with_the_response_body(http):
    connect(http, httpx2.Response(500, json={"error": "boom", "password": "hunter2"}))

    with pytest.raises(AssertionError) as caught:
        get(http, "/orders", expected_status="2xx")

    message = str(caught.value)
    assert f"GET {BASE}/orders returned 500 Internal Server Error, expected 2xx." in message
    assert "boom" in message and "hunter2" not in message


@pytest.mark.parametrize("spec", [404, "404", "4xx", "400-499", "200, 404", [200, "4xx"]])
def test_a_status_that_matches_passes_the_check(http, spec):
    connect(http, 404)

    assert get(http, expected_status=spec).status_code == 404


def test_retries_count_the_attempts_after_the_first(http, no_sleep):
    server = connect(http, 503)

    with pytest.raises(AssertionError, match=r"returned 503 .* on attempt 3"):
        get(http, expected_status="2xx", retries=2)

    assert len(server.sent) == 3 and len(no_sleep) == 2


def test_a_retry_stops_at_the_first_matching_status(http, no_sleep):
    server = connect(http, 404, 503, 201)

    response = get(http, expected_status="2xx", retries=5)

    assert response.status_code == 201 and len(server.sent) == 3


def test_retry_waits_the_interval_between_attempts(http, no_sleep):
    connect(http, 503, 200)

    get(http, expected_status=200, retries=1, retry_interval=0.25)

    assert no_sleep == [0.25]


def test_a_status_is_not_retried_unless_a_status_is_expected(http, no_sleep):
    server = connect(http, 503, 200)

    assert get(http, retries=3).status_code == 503

    assert len(server.sent) == 1


def test_a_connection_error_is_retried_even_without_an_expected_status(http, no_sleep):
    server = connect(http, httpx2.ConnectError("refused"), 200)

    assert get(http, retries=1).status_code == 200

    assert len(server.sent) == 2


def test_the_last_connection_error_is_raised_with_the_attempt(http, no_sleep):
    connect(http, httpx2.ConnectError("refused"))

    with pytest.raises(ConnectionError, match=r"failed to connect \(attempt 2\)"):
        get(http, retries=1)


@pytest.mark.parametrize("spec", ["", "ok", "6xx", "299-200", "200,", True, []])
def test_a_malformed_status_expectation_is_rejected_before_sending(http, spec):
    server = connect(http)

    with pytest.raises(ValueError, match=r"(?i)status"):
        get(http, expected_status=spec)

    assert not server.sent


@pytest.mark.parametrize(
    ("spec", "accepted", "rejected"),
    [
        (200, [200], [201, 404]),
        ("2xx", [200, 204, 299], [199, 300, 500]),
        ("200-204", [200, 202, 204], [199, 205]),
        ("200, 404", [200, 404], [201, 500]),
        (["2xx", 404], [201, 404], [301]),
        ("5XX", [500, 503], [499]),
        ("any", [100, 404, 599], []),
    ],
)
def test_a_status_expectation_accepts_a_code_class_range_list_or_any(spec, accepted, rejected):
    from rf_httpx._status import StatusSpec

    wanted = StatusSpec(spec)

    assert all(code in wanted for code in accepted)
    assert not any(code in wanted for code in rejected)


# ── transport errors ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("error", "expected", "message"),
    [
        (httpx2.ConnectTimeout("slow"), TimeoutError, "timed out after 30s"),
        (httpx2.ReadTimeout("slow"), TimeoutError, "timed out"),
        (httpx2.ConnectError("refused"), ConnectionError, "failed to connect"),
        (httpx2.ProxyError("no proxy"), ConnectionError, "failed to connect"),
        (httpx2.TooManyRedirects("loop"), RuntimeError, "too many redirects"),
        (httpx2.ReadError("reset"), RuntimeError, "failed: reset"),
    ],
)
def test_transport_errors_become_readable_builtin_errors(http, error, expected, message):
    connect(http, error)

    with pytest.raises(expected, match=message):
        get(http, timeout=30)


def test_an_invalid_url_is_a_value_error(http):
    http._transport = FakeServer(200)

    with pytest.raises(ValueError, match="not valid"):
        http.http_get("https://host:abc/")


# ── clients ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"client": ""}, "needs a name"),
        ({"base_url": "api.example.test"}, "base_url must start with http"),
        ({"base_url": None}, "base_url must start with http"),
        ({"headers": [("a", "b")]}, "headers must be a dictionary"),
        ({"timeout": 0}, "timeout"),
    ],
)
def test_a_client_that_cannot_work_is_rejected_when_it_is_created(http, kwargs, message):
    arguments = {"client": "x", "base_url": BASE, **kwargs}

    with pytest.raises(ValueError, match=message):
        http.create_http_client(**arguments)


def test_creating_a_client_twice_warns_that_the_first_was_replaced(http, caplog):
    connect(http)

    http.create_http_client("api", BASE)

    assert "already existed and was replaced" in caplog.text


def test_a_client_keeps_cookies_between_calls(http):
    server = FakeServer(
        httpx2.Response(200, headers={"Set-Cookie": "sid=abc; Path=/"}), httpx2.Response(200)
    )
    http._transport = server
    http.create_http_client("api", BASE)

    get(http, "/login")
    get(http, "/me")

    assert server.sent[1].headers["Cookie"] == "sid=abc"


def test_deleting_clients_closes_them(http):
    connect(http)
    client = http._clients["api"]

    http.close_http_client("api")

    assert client.is_closed and not http._clients
    connect(http)
    http.close_all_http_clients()
    assert not http._clients


def test_a_client_can_verify_against_a_ca_file_without_a_deprecation_warning(http, recwarn):
    import certifi

    http.create_http_client("tls", "https://api.example.test", verify=certifi.where())

    assert not [w for w in recwarn if issubclass(w.category, DeprecationWarning)]


# ── getters ───────────────────────────────────────────────────────────────────


def test_getters_return_the_value(http):
    connect(
        http,
        httpx2.Response(
            201,
            json={"name": "Alice", "items": [{"id": 3}]},
            headers={"Set-Cookie": "sid=abc", "X-A": "1"},
        ),
    )
    response = get(http)

    assert http.get_response_status(response) == 201
    assert http.get_response_header(response, "x-a") == "1"
    assert http.get_response_header(response, "missing") is None
    assert http.get_response_cookie(response, "sid") == "abc"
    assert http.get_response_cookie(response, "none") is None
    assert http.get_response_time(response) >= 0
    assert json.loads(http.get_response_body(response))["name"] == "Alice"
    assert http.get_response_json(response, "items[0].id") == 3
    assert http.get_response_json(response)["name"] == "Alice"


def test_getters_assert_inline_and_text_expectations_take_the_type_of_the_value(http):
    connect(http, httpx2.Response(201, json={"n": 3, "ok": True, "name": "Alice"}))
    response = get(http)

    assert http.get_response_status(response, Op.equal, "201") == 201
    assert http.get_response_status(response, Op["<"], "300") == 201
    assert http.get_response_json(response, "n", Op.equal, "3") == 3
    assert http.get_response_json(response, "n", Op[">="], "2") == 3
    assert http.get_response_json(response, "ok", Op.equal, "true") is True
    assert http.get_response_json(response, "name", Op.starts, "Al") == "Alice"
    assert http.get_response_body(response, Op.contains, "Alice")


def test_an_inline_assertion_that_fails_says_what_was_checked(http):
    connect(http, httpx2.Response(500, json={"n": 3}))
    response = get(http)

    with pytest.raises(AssertionError, match=r"Response status.*500.*200"):
        http.get_response_status(response, Op.equal, 200)
    with pytest.raises(AssertionError, match=r"Response JSON n"):
        http.get_response_json(response, "n", Op.equal, 4)
    with pytest.raises(AssertionError, match="Order failed"):
        http.get_response_status(response, Op.equal, 200, "Order failed")


def test_json_from_a_failed_response_names_the_status(http):
    connect(http, httpx2.Response(502, text="<html>Bad gateway</html>"))
    response = get(http)

    with pytest.raises(
        AssertionError, match=r"not valid JSON \(the response was 502 Bad Gateway\)"
    ):
        http.get_response_json(response, "a")


def test_a_json_path_that_is_not_valid_is_named(http):
    connect(http, httpx2.Response(200, json={"a": 1}))

    with pytest.raises(ValueError, match="not a valid path"):
        http.get_response_json(get(http), "a[")


@pytest.mark.parametrize(
    "call",
    [
        lambda h, v: h.get_response_status(v),
        lambda h, v: h.get_response_header(v, "X"),
        lambda h, v: h.get_response_time(v),
        lambda h, v: h.get_response_cookie(v, "X"),
        lambda h, v: h.get_response_body(v),
        lambda h, v: h.get_response_json(v),
        lambda h, v: h.log_response(v),
        lambda h, v: h.assert_json_schema(v, {}),
    ],
)
@pytest.mark.parametrize("value", [{"a": 1}, "text", 200, None])
def test_a_getter_given_something_other_than_a_response_says_which_value_to_pass(http, call, value):
    with pytest.raises(TypeError, match="needs the response returned by"):
        call(http, value)


def test_the_hint_names_the_common_mistake_of_passing_the_parsed_body(http):
    with pytest.raises(TypeError, match=r"not \$\{resp.json\(\)\}"):
        http.get_response_status({"a": 1})


def test_the_schema_must_be_a_dictionary(http):
    connect(http)

    with pytest.raises(TypeError, match="needs the schema as a dictionary"):
        http.assert_json_schema(get(http), "schemas/user.json")


def test_a_json_schema_is_checked_against_the_body(http):
    connect(http, httpx2.Response(200, json={"id": "not a number"}))
    schema = {"type": "object", "properties": {"id": {"type": "integer"}}}

    with pytest.raises(AssertionError, match=r"(?s)failed schema validation.*id"):
        http.assert_json_schema(get(http), schema)


def test_log_response_masks_credentials(http, monkeypatch):
    connect(
        http,
        httpx2.Response(
            200, json={"token": "t-123", "name": "x"}, headers={"Set-Cookie": "sid=secret-cookie"}
        ),
    )

    logged = []
    monkeypatch.setattr(httpy.logger, "info", logged.append)

    http.log_response(get(http))

    text = "\n".join(logged)
    assert "t-123" not in text and "secret-cookie" not in text
    assert '"name": "x"' in text


# ── secrets ───────────────────────────────────────────────────────────────────


def test_a_bearer_token_given_as_a_secret_is_sent_and_never_printed(http):
    from robot.api.types import Secret

    server = connect(http)
    token = Secret("tok-123")

    http.set_bearer_token("api", token)
    get(http)

    assert server.sent[0].headers["Authorization"] == "Bearer tok-123"
    assert "tok-123" not in str(token) and "tok-123" not in repr(token)


def test_a_plain_text_token_still_works(http):
    server = connect(http)

    http.set_bearer_token("api", "tok-123")
    get(http)

    assert server.sent[0].headers["Authorization"] == "Bearer tok-123"


def test_basic_auth_and_api_key_accept_secrets(http):
    from robot.api.types import Secret

    server = connect(http)

    http.set_basic_auth("api", "ada", Secret("pw"))
    get(http)
    http.clear_client_auth("api")
    http.set_api_key("api", Secret("key-1"), header="X-Key")
    get(http)

    assert base64.b64decode(server.sent[0].headers["Authorization"][6:]) == b"ada:pw"
    assert server.sent[1].headers["X-Key"] == "key-1"
    assert "Authorization" not in server.sent[1].headers


def test_clearing_auth_removes_basic_auth_and_the_bearer_header(http):
    server = connect(http)
    http.set_bearer_token("api", "t")
    http.set_basic_auth("api", "ada", "pw")

    http.clear_client_auth("api")
    get(http)

    assert "Authorization" not in server.sent[0].headers


def test_client_and_request_headers_auth_and_bodies_accept_secrets(http):
    from robot.api.types import Secret

    server = connect(http, headers={"X-Client": Secret("s-1")}, auth=("ada", Secret("pw")))

    http.http_post(
        "/me",
        client="api",
        headers={"X-Call": Secret("c-1")},
        json={"password": Secret("p-1"), "list": [Secret("l-1")]},
    )

    request = server.sent[0]
    assert request.headers["X-Client"] == "s-1" and request.headers["X-Call"] == "c-1"
    assert request.headers["Authorization"].startswith("Basic ")
    assert json.loads(request.content) == {"password": "p-1", "list": ["l-1"]}


def test_credentials_are_not_logged_when_they_are_set(http, caplog):
    from robot.api.types import Secret

    connect(http)
    http.set_bearer_token("api", Secret("tok-123"))
    http.set_basic_auth("api", "ada", Secret("pw-123"))
    http.set_api_key("api", Secret("key-123"))

    assert (
        "tok-123" not in caplog.text
        and "pw-123" not in caplog.text
        and "key-123" not in caplog.text
    )


# ── secret placeholders ($VAR and %ENV) ───────────────────────────────────────


def test_placeholders_are_left_alone_outside_a_robot_run():
    from rf_httpx._secrets import resolve_secret

    assert resolve_secret("$TOKEN") == "$TOKEN"
    assert resolve_secret("%TOKEN") == "%TOKEN"


@pytest.mark.parametrize(
    "text", ["plain", "", "$2b$12$abcdef", "$", "has $dollar inside", "$a b", "${TOKEN}"]
)
def test_only_a_bare_variable_name_counts_as_a_placeholder(monkeypatch, text):
    from rf_httpx import _secrets as _request

    monkeypatch.setattr(_request, "_robot_is_running", lambda: True)

    assert _request.resolve_secret(text) == text


def test_a_robot_variable_placeholder_resolves_to_plain_text_or_a_secret(monkeypatch):
    from robot.api.types import Secret

    from rf_httpx import _secrets as _request

    monkeypatch.setattr(_request, "_robot_is_running", lambda: True)
    values = {"$PLAIN": "p-1", "$HIDDEN": Secret("s-1")}

    class FakeBuiltIn:
        def get_variable_value(self, name, default):
            return values.get(name, default)

    monkeypatch.setattr(_request, "BuiltIn", FakeBuiltIn)

    assert _request.resolve_secret("$PLAIN") == "p-1"
    assert _request.resolve_secret("$HIDDEN") == "s-1"
    with pytest.raises(ValueError, match=r"Could not resolve \$MISSING"):
        _request.resolve_secret("$MISSING")


def test_an_environment_placeholder_reads_the_environment(monkeypatch):
    from rf_httpx import _secrets as _request

    monkeypatch.setattr(_request, "_robot_is_running", lambda: True)
    monkeypatch.setenv("RF_HTTP_TEST_TOKEN", "e-1")
    monkeypatch.delenv("RF_HTTP_TEST_MISSING", raising=False)

    assert _request.resolve_secret("%RF_HTTP_TEST_TOKEN") == "e-1"
    with pytest.raises(ValueError, match="Could not resolve %RF_HTTP_TEST_MISSING"):
        _request.resolve_secret("%RF_HTTP_TEST_MISSING")


def run_suite(tmp_path, body):
    from robot import run
    from robot.api import ExecutionResult

    suite = tmp_path / "suite.robot"
    suite.write_text(
        "*** Settings ***\nLibrary    rf_httpx.httpy.HTTPX    AS    H\n\n"
        "*** Variables ***\n${TOKEN}    tok-do-not-log\n\n*** Test Cases ***\n" + body,
        encoding="utf-8",
    )
    code = run(str(suite), outputdir=str(tmp_path), stdout=None, stderr=None, log=None, report=None)
    return code, ExecutionResult(str(tmp_path / "output.xml")).suite.tests[0]


def test_dollar_syntax_in_a_real_robot_run_keeps_the_value_out_of_the_log(tmp_path):
    code, creds = run_suite(
        tmp_path,
        "Credentials\n"
        "    Create HTTP Client    api    http://api.example.test\n"
        "    Set Bearer Token    api    $TOKEN\n"
        "    Set API Key    api    $TOKEN\n"
        "    Set Basic Auth    api    ada    $TOKEN\n"
        "    ${h}=    Get Library Instance    H\n"
        "    Should Be Equal    ${h._clients['api'].headers['Authorization']}    Bearer tok-do-not-log\n",
    )

    assert code == 0
    for step in list(creds.body)[:4]:
        assert "tok-do-not-log" not in " ".join(step.args), step.name
        assert all("tok-do-not-log" not in message.message for message in step.messages)


def test_robot_text_arguments_arrive_as_the_right_types(tmp_path):
    """Times, booleans, whole numbers and the assertion operator are converted from text."""
    code, _ = run_suite(
        tmp_path,
        "Types\n"
        "    Create HTTP Client    api    http://127.0.0.1:1    timeout=2s    follow_redirects=${TRUE}\n"
        "    Run Keyword And Expect Error    *failed to connect (attempt 2)*\n"
        "    ...    GET    /x    client=api    retries=1    retry_interval=10ms\n",
    )

    assert code == 0


# ── SOAP is XML text over POST ────────────────────────────────────────────────

ENVELOPE = (
    '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
    "<soap:Body><GetPrice><Item>Paper</Item></GetPrice></soap:Body></soap:Envelope>"
)


@pytest.mark.parametrize(
    "headers",
    [
        {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": '"http://example.test/GetPrice"',
        },  # SOAP 1.1
        {
            "Content-Type": 'application/soap+xml; charset=utf-8; action="http://example.test/GetPrice"'
        },  # SOAP 1.2
    ],
)
def test_a_soap_envelope_is_sent_as_given_with_its_headers(http, headers):
    server = connect(http)

    http.http_post("/PriceService", client="api", content=ENVELOPE, headers=headers)

    request = server.sent[0]
    assert request.content.decode() == ENVELOPE
    assert {name: request.headers[name] for name in headers} == headers


def test_a_soap_fault_comes_back_as_a_500_response_and_the_xml_can_be_queried(http):
    import xmltodict

    fault = (
        "<soap:Envelope xmlns:soap='http://schemas.xmlsoap.org/soap/envelope/'><soap:Body><soap:Fault>"
        "<faultcode>soap:Client</faultcode><faultstring>Unknown item</faultstring>"
        "</soap:Fault></soap:Body></soap:Envelope>"
    )
    connect(http, httpx2.Response(500, text=fault))

    response = http.http_post(
        "/PriceService", client="api", content=ENVELOPE, headers={"Content-Type": "text/xml"}
    )

    assert response.status_code == 500
    path = "soap:Envelope.soap:Body.soap:Fault.faultstring"
    node = xmltodict.parse(http.get_response_body(response))
    for part in path.split("."):
        node = node[part]
    assert node == "Unknown item"


def test_the_library_module_no_longer_uses_requests():
    assert "requests" not in vars(httpy)


def test_then_returns_the_value_the_expression_made(monkeypatch):
    from assertionengine import assertion_engine

    class FakeBuiltIn:
        def evaluate(self, expression, namespace):
            return eval(expression, {}, namespace)

    monkeypatch.setattr(assertion_engine, "BuiltIn", FakeBuiltIn)
    response = httpx2.Response(200, json={"items": [1, 2, 3]})

    assert HTTPX().get_response_status(response, Op.then, "value + 1") == 201
    assert HTTPX().get_response_json(response, "items", Op.then, "sum(value)") == 6
    assert HTTPX().get_response_status(response, Op.equal, "200") == 200


# ── regressions found while debugging ────────────────────────────────────────


def test_credentials_in_the_query_never_reach_logs_or_errors(http, monkeypatch):
    lines: list[str] = []
    monkeypatch.setattr("rf_httpx._request.logger.info", lines.append)
    monkeypatch.setattr("rf_httpx._request.logger.warn", lines.append)
    connect(http, 500, ConnectionError("down"))
    url = "/x?api_key=SECRET123&page=2"
    with pytest.raises(AssertionError) as wrong_status:
        http.http_get(url, client="api", expected_status=200)
    assert "SECRET123" not in str(wrong_status.value)
    assert "page=2" in str(wrong_status.value)
    assert not any("SECRET123" in line for line in lines)
    assert any("api_key=" in line and "page=2" in line for line in lines)


def test_clear_client_auth_removes_an_api_key_header_too(http):
    connect(http, 200)
    http.set_api_key("api", "k1")
    http.set_api_key("api", "k2", header="X-Other")
    http.set_bearer_token("api", "tok")
    http.clear_client_auth("api")
    resp = http.http_get("/x", client="api")
    sent = resp.request.headers
    assert "X-API-Key" not in sent and "X-Other" not in sent and "Authorization" not in sent


def test_replacing_a_client_forgets_its_pacing(http):
    connect(http, 200)
    http.set_request_rate("api", 5)
    http.create_http_client("api", BASE)
    assert "api" not in http._rates


@pytest.mark.parametrize(
    ("text", "expected"), [("False", False), (" no ", False), ("True", True), ("1", True)]
)
def test_verify_written_in_a_robot_file_is_read_as_a_switch(text, expected):
    from rf_httpx._client import tls_settings

    assert tls_settings(text, None) is expected


def test_verify_that_is_not_a_file_says_so():
    from rf_httpx._client import tls_settings

    with pytest.raises(ValueError, match="not a CA bundle file"):
        tls_settings("/no/such/ca.pem", None)
