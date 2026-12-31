"""OAuth 2.0 clients, AWS Signature Version 4 and HMAC request signing."""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import UTC, datetime
from urllib.parse import parse_qs

import httpx2
import pytest
from robot.api.types import Secret

from rf_httpx._oauth import OAuth2Error
from rf_httpx._signing import SigV4Auth
from rf_httpx.httpy import HTTPX

BASE = "http://api.example.test"
TOKEN_URL = "http://login.example.test/oauth/token"


class Router(httpx2.BaseTransport):
    """Answers the token endpoint and the API from two small handlers; records everything."""

    def __init__(self, api=None, token=None):
        self.api = api or (lambda request: httpx2.Response(200, json={"ok": True}))
        self.token = token or self.issue
        self.sent: list[httpx2.Request] = []
        self.issued = 0

    def issue(self, request):
        self.issued += 1
        return httpx2.Response(
            200,
            json={
                "access_token": f"tok-{self.issued}",
                "token_type": "bearer",
                "expires_in": 100,
                "refresh_token": f"ref-{self.issued}",
            },
        )

    def handle_request(self, request):
        request.read()
        self.sent.append(request)
        if request.url.path == "/oauth/token":
            return self.token(request)
        return self.api(request)

    @property
    def token_requests(self):
        return [r for r in self.sent if r.url.path == "/oauth/token"]

    @property
    def api_requests(self):
        return [r for r in self.sent if r.url.path != "/oauth/token"]


def form(request):
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


@pytest.fixture
def http():
    return HTTPX()


@pytest.fixture
def clock():
    state = {"now": 1000.0}

    def advance(seconds):
        state["now"] += seconds

    state["advance"] = advance
    return state


def oauth(http, router=None, clock=None, name="api", **options):
    router = router or Router()
    http._transport = router
    http.create_http_client(name, BASE)
    arguments = {"client_id": "cid", "client_secret": "csecret", "token_url": TOKEN_URL}
    arguments.update(options)
    http.set_oauth2_auth(name, **arguments)
    if clock is not None:
        http._clients[name].auth._clock = lambda: clock["now"]
    return router


def call(http, path="/orders", **kwargs):
    return http.http_get(path, client="api", **kwargs)


# ── OAuth 2.0: getting and keeping a token ────────────────────────────────────


def test_nothing_is_fetched_until_a_call_needs_a_token(http):
    router = oauth(http)
    assert router.sent == []


def test_the_first_call_fetches_a_token_and_sends_it(http):
    router = oauth(http, scope="orders:read", audience="https://api")
    call(http)
    token = router.token_requests[0]
    assert token.method == "POST" and str(token.url) == TOKEN_URL
    assert form(token) == {
        "grant_type": "client_credentials",
        "scope": "orders:read",
        "audience": "https://api",
    }
    assert token.headers["authorization"] == "Basic " + base64.b64encode(b"cid:csecret").decode()
    assert router.api_requests[0].headers["authorization"] == "Bearer tok-1"


def test_the_token_is_kept_for_the_next_calls(http):
    router = oauth(http)
    for _ in range(3):
        call(http)
    assert router.issued == 1 and len(router.api_requests) == 3


def test_a_token_is_renewed_shortly_before_it_ends(http, clock):
    router = oauth(http, clock=clock)
    call(http)
    clock["advance"](60)  # 100 s life, renewed 30 s early: still good at 60
    call(http)
    assert router.issued == 1
    clock["advance"](20)  # 80 s: inside the 30 s margin
    call(http)
    assert router.issued == 2
    assert router.api_requests[-1].headers["authorization"] == "Bearer tok-2"


def test_a_token_without_a_lifetime_is_kept_until_a_401(http):
    router = Router(
        token=lambda r: httpx2.Response(200, json={"access_token": "forever"}),
    )
    oauth(http, router)
    call(http)
    call(http)
    assert len(router.token_requests) == 1


def test_the_client_can_send_its_credentials_in_the_form(http):
    router = oauth(http, client_auth="body")
    call(http)
    token = router.token_requests[0]
    assert "authorization" not in token.headers
    assert form(token)["client_id"] == "cid" and form(token)["client_secret"] == "csecret"


def test_extra_form_fields_are_sent(http):
    router = oauth(http, extra={"resource": "https://r"})
    call(http)
    assert form(router.token_requests[0])["resource"] == "https://r"


def test_a_relative_token_url_joins_the_base_url(http):
    router = oauth(http, token_url="/oauth/token")
    call(http)
    assert str(router.token_requests[0].url) == f"{BASE}/oauth/token"


def test_other_token_types_are_used_as_given(http):
    router = Router(
        token=lambda r: httpx2.Response(200, json={"access_token": "t", "token_type": "MAC"})
    )
    oauth(http, router)
    call(http)
    assert router.api_requests[0].headers["authorization"] == "MAC t"


# ── OAuth 2.0: a rejected token ───────────────────────────────────────────────


def test_a_401_gets_a_new_token_and_the_call_is_sent_once_more(http):
    answers = iter([401, 200])
    seen = []

    def api(request):
        seen.append(request.headers["authorization"])
        return httpx2.Response(next(answers), json={})

    router = Router(api=api)
    oauth(http, router)
    response = call(http)
    assert response.status_code == 200 and router.issued == 2
    assert seen == ["Bearer tok-1", "Bearer tok-2"]


def test_a_second_401_is_returned_and_not_retried_again(http):
    router = Router(api=lambda r: httpx2.Response(401, json={}))
    oauth(http, router)
    assert call(http).status_code == 401
    assert router.issued == 2 and len(router.api_requests) == 2


def test_a_file_upload_is_sent_again_after_a_401(http, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("file-data")
    answers = iter([401, 200])
    bodies = []

    def api(request):
        bodies.append(request.content)
        return httpx2.Response(next(answers), json={})

    router = Router(api=api)
    oauth(http, router)
    response = http.http_post("/up", client="api", files={"f": str(path)})
    assert response.status_code == 200 and router.issued == 2
    assert len(bodies) == 2 and bodies[0] == bodies[1] and b"file-data" in bodies[1]


def test_a_call_with_its_own_auth_does_not_use_the_token(http):
    router = oauth(http)
    call(http, auth=("u", "p"))
    assert router.token_requests == []
    assert router.api_requests[0].headers["authorization"].startswith("Basic ")


def test_clear_client_auth_removes_oauth(http):
    router = oauth(http)
    http.clear_client_auth("api")
    call(http)
    assert router.token_requests == [] and "authorization" not in router.api_requests[0].headers


# ── OAuth 2.0: errors ─────────────────────────────────────────────────────────


def test_a_refused_client_says_why_and_hides_the_secret(http):
    router = Router(
        token=lambda r: httpx2.Response(
            401, json={"error": "invalid_client", "error_description": "Unknown client"}
        )
    )
    oauth(http, router)
    with pytest.raises(OAuth2Error) as raised:
        call(http)
    text = str(raised.value)
    assert "failed with 401" in text and "invalid_client: Unknown client" in text
    assert "csecret" not in text and "Check token_url" in text
    assert router.api_requests == []


def test_an_answer_without_a_token_is_an_error(http):
    router = Router(token=lambda r: httpx2.Response(200, json={"hello": "there"}))
    oauth(http, router)
    with pytest.raises(OAuth2Error, match="without an access_token"):
        call(http)


def test_a_non_json_answer_is_an_error_with_the_start_of_the_body(http):
    router = Router(token=lambda r: httpx2.Response(502, text="Bad gateway"))
    oauth(http, router)
    with pytest.raises(OAuth2Error, match="Bad gateway"):
        call(http)


def test_the_error_is_not_retried_as_a_connection_problem(http, monkeypatch):
    monkeypatch.setattr("rf_httpx._request.time.sleep", lambda s: None)
    router = Router(token=lambda r: httpx2.Response(400, json={"error": "invalid_scope"}))
    oauth(http, router)
    with pytest.raises(OAuth2Error, match="invalid_scope"):
        call(http, retries=3)
    assert len(router.token_requests) == 1


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"grant_type": "implicit"}, "grant_type must be one of"),
        ({"client_auth": "header"}, "client_auth must be basic or body"),
        ({"client_secret": None}, "grant_type=client_credentials needs client_secret"),
        ({"grant_type": "password"}, "needs username, password"),
        ({"grant_type": "refresh_token"}, "needs refresh_token"),
        ({"client_id": ""}, "client_id is required"),
    ],
)
def test_wrong_settings_are_rejected_when_set(http, options, message):
    with pytest.raises(ValueError, match=message):
        oauth(http, **options)


def test_a_secret_object_is_used_as_the_client_secret(http):
    router = oauth(http, client_secret=Secret("from-secret"))
    call(http)
    expected = base64.b64encode(b"cid:from-secret").decode()
    assert router.token_requests[0].headers["authorization"] == f"Basic {expected}"


# ── OAuth 2.0: password and refresh grants ────────────────────────────────────


def test_the_password_grant_sends_the_user(http):
    router = oauth(http, grant_type="password", username="ann", password="pw", client_secret=None)
    call(http)
    fields = form(router.token_requests[0])
    assert fields["grant_type"] == "password" and fields["username"] == "ann"
    assert (
        fields["password"] == "pw"
        and fields["client_id"] == "cid"
        and "client_secret" not in fields
    )


def test_a_renewal_uses_the_refresh_token_and_takes_the_new_one(http, clock):
    router = oauth(http, clock=clock, grant_type="password", username="ann", password="pw")
    call(http)
    clock["advance"](90)
    call(http)
    second = form(router.token_requests[1])
    assert second["grant_type"] == "refresh_token" and second["refresh_token"] == "ref-1"
    clock["advance"](90)
    call(http)
    assert form(router.token_requests[2])["refresh_token"] == "ref-2"


def test_a_failed_refresh_signs_in_again_with_the_password(http, clock):
    def token(request):
        if form(request)["grant_type"] == "refresh_token":
            return httpx2.Response(400, json={"error": "invalid_grant"})
        return router.issue(request)

    router = Router(token=token)
    oauth(http, router, clock=clock, grant_type="password", username="ann", password="pw")
    call(http)
    clock["advance"](90)
    call(http)
    assert [form(r)["grant_type"] for r in router.token_requests] == [
        "password",
        "refresh_token",
        "password",
    ]
    assert router.api_requests[-1].headers["authorization"] == "Bearer tok-2"


def test_the_refresh_grant_starts_with_the_given_token(http):
    router = oauth(http, grant_type="refresh_token", refresh_token="start-ref")
    call(http)
    fields = form(router.token_requests[0])
    assert fields["grant_type"] == "refresh_token" and fields["refresh_token"] == "start-ref"


def test_a_refused_refresh_token_is_an_error_for_the_refresh_grant(http, clock):
    router = Router(token=lambda r: httpx2.Response(400, json={"error": "invalid_grant"}))
    oauth(http, router, grant_type="refresh_token", refresh_token="old")
    with pytest.raises(OAuth2Error, match="invalid_grant"):
        call(http)


# ── OAuth 2.0: the token keywords ─────────────────────────────────────────────


def test_get_oauth2_token_returns_a_secret_and_fetches_once(http):
    router = oauth(http)
    token = http.get_oauth2_token("api")
    assert isinstance(token, Secret) and token.value == "tok-1"
    assert "tok-1" not in repr(token)
    http.get_oauth2_token("api")
    assert router.issued == 1


def test_refresh_oauth2_token_replaces_the_token(http):
    router = oauth(http)
    call(http)
    http.refresh_oauth2_token("api")
    call(http)
    assert router.issued == 2 and router.api_requests[-1].headers["authorization"] == "Bearer tok-2"


def test_the_token_keywords_need_an_oauth_client(http):
    http._transport = Router()
    http.create_http_client("plain", BASE)
    with pytest.raises(ValueError, match="does not use OAuth2"):
        http.get_oauth2_token("plain")
    with pytest.raises(ValueError, match="does not use OAuth2"):
        http.refresh_oauth2_token("plain")
    with pytest.raises(RuntimeError, match="No client named"):
        http.get_oauth2_token("nobody")


# ── AWS Signature Version 4 ───────────────────────────────────────────────────

AWS_KEY = "AKIDEXAMPLE"
AWS_SECRET = "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"
AWS_TIME = datetime(2015, 8, 30, 12, 36, 0, tzinfo=UTC)


def sign(request, service="iam", token=None, region="us-east-1"):
    auth = SigV4Auth(AWS_KEY, AWS_SECRET, region, service, token, now=lambda: AWS_TIME)
    next(auth.auth_flow(request))
    return request


def test_sigv4_matches_the_example_in_the_aws_documentation():
    request = httpx2.Request(
        "GET",
        "https://iam.amazonaws.com/?Action=ListUsers&Version=2010-05-08",
        headers={"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
    )
    assert sign(request).headers["authorization"] == (
        "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/iam/aws4_request, "
        "SignedHeaders=content-type;host;x-amz-date, "
        "Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7"
    )
    assert request.headers["x-amz-date"] == "20150830T123600Z"


def test_sigv4_adds_the_session_token_to_the_signed_headers():
    request = sign(httpx2.Request("GET", "https://x.example.com/"), token="SESSION")
    assert request.headers["x-amz-security-token"] == "SESSION"
    assert "x-amz-security-token" in request.headers["authorization"].split("SignedHeaders=")[1]


def test_sigv4_signs_the_body():
    one = sign(httpx2.Request("POST", "https://x.example.com/", content=b"one"))
    two = sign(httpx2.Request("POST", "https://x.example.com/", content=b"two"))
    assert one.headers["authorization"] != two.headers["authorization"]


def test_sigv4_orders_and_encodes_the_query():
    a = sign(httpx2.Request("GET", "https://x.example.com/p?b=2&a=1&a=0"))
    b = sign(httpx2.Request("GET", "https://x.example.com/p?a=0&a=1&b=2"))
    assert a.headers["authorization"] == b.headers["authorization"]


def test_s3_sends_the_payload_hash_and_encodes_the_path_once():
    request = sign(
        httpx2.Request("PUT", "https://b.s3.amazonaws.com/a b.txt", content=b"hi"), service="s3"
    )
    assert request.headers["x-amz-content-sha256"] == hashlib.sha256(b"hi").hexdigest()
    assert "x-amz-content-sha256" in request.headers["authorization"]


def test_a_streamed_upload_is_signed_as_an_unsigned_payload(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"data")
    with path.open("rb") as handle:
        request = httpx2.Request("POST", "https://x.example.com/", files={"f": handle})
        sign(request)
    assert request.headers["x-amz-content-sha256"] == "UNSIGNED-PAYLOAD"


def test_the_keyword_signs_a_real_call(http):
    seen = []
    http._transport = Router(api=lambda r: seen.append(r) or httpx2.Response(200, json={}))
    http.create_http_client("gw", BASE)
    http.set_aws_sigv4_auth("gw", AWS_KEY, Secret(AWS_SECRET), "eu-west-1", "execute-api")
    http.http_get("/items?x=1", client="gw")
    header = seen[0].headers["authorization"]
    assert (
        header.startswith("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/")
        and "/eu-west-1/execute-api/" in header
    )
    assert AWS_SECRET not in header


@pytest.mark.parametrize("name", ["access_key", "region", "service"])
def test_sigv4_needs_its_names(http, name):
    http._transport = Router()
    http.create_http_client("gw", BASE)
    options = {"access_key": "k", "secret_key": "s", "region": "r", "service": "svc", name: " "}
    with pytest.raises(ValueError, match=f"{name} is required"):
        http.set_aws_sigv4_auth("gw", **options)


# ── HMAC signing ──────────────────────────────────────────────────────────────


def signed_call(http, body=b'{"a":1}', **options):
    seen = []
    http._transport = Router(api=lambda r: seen.append(r) or httpx2.Response(200, json={}))
    http.create_http_client("api", BASE)
    http.set_hmac_signing("api", "s3cret", **options)
    http.http_post("/hook?x=1", client="api", content=body)
    return seen[0]


def test_the_default_is_a_hex_sha256_of_the_body(http):
    request = signed_call(http)
    assert (
        request.headers["x-signature"]
        == hmac.new(b"s3cret", b'{"a":1}', hashlib.sha256).hexdigest()
    )


def test_the_message_header_format_and_encoding_are_configurable(http):
    request = signed_call(
        http,
        header="X-Hub-Signature-256",
        algorithm="sha1",
        message="{method}\n{path}\n{query}\n{body}",
        header_format="sha1={signature}",
        encoding="base64",
    )
    digest = hmac.new(b"s3cret", b'POST\n/hook\nx=1\n{"a":1}', hashlib.sha1).digest()
    assert request.headers["x-hub-signature-256"] == "sha1=" + base64.b64encode(digest).decode()


def test_the_timestamp_in_the_message_and_the_header_is_the_same(http):
    request = signed_call(
        http,
        message="{timestamp}.{body}",
        header_format="t={timestamp},v1={signature}",
        timestamp_header="X-Timestamp",
    )
    stamp = request.headers["x-timestamp"]
    digest = hmac.new(b"s3cret", f'{stamp}.{{"a":1}}'.encode(), hashlib.sha256).hexdigest()
    assert request.headers["x-signature"] == f"t={stamp},v1={digest}"


def test_a_nonce_is_new_for_each_call_and_signed(http):
    first = signed_call(http, message="{nonce}", nonce_header="X-Nonce")
    second = signed_call(http, message="{nonce}", nonce_header="X-Nonce")
    assert first.headers["x-nonce"] != second.headers["x-nonce"]
    digest = hmac.new(b"s3cret", first.headers["x-nonce"].encode(), hashlib.sha256).hexdigest()
    assert first.headers["x-signature"] == digest


def test_base64url_has_no_plus_or_slash(http):
    request = signed_call(http, encoding="base64url")
    assert "+" not in request.headers["x-signature"] and "/" not in request.headers["x-signature"]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"algorithm": "md5"}, "algorithm must be one of"),
        ({"encoding": "rot13"}, "encoding must be one of"),
        ({"header": " "}, "header is required"),
        ({"message": "{bodyy}"}, "bodyy.*not a field"),
        ({"message": "{body"}, "not a valid template"),
        ({"header_format": "{body}"}, "body.*not a field"),
    ],
)
def test_wrong_signing_settings_are_rejected_when_set(http, options, message):
    http._transport = Router()
    http.create_http_client("api", BASE)
    with pytest.raises(ValueError, match=message):
        http.set_hmac_signing("api", "s3cret", **options)


def test_a_file_upload_is_signed_over_what_is_sent(http, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("file-data")
    seen = []
    http._transport = Router(api=lambda r: seen.append(r) or httpx2.Response(200, json={}))
    http.create_http_client("api", BASE)
    http.set_hmac_signing("api", "s3cret")
    http.http_post("/up", client="api", files={"f": str(path)})
    expected = hmac.new(b"s3cret", seen[0].content, hashlib.sha256).hexdigest()
    assert b"file-data" in seen[0].content and seen[0].headers["x-signature"] == expected


def test_clearing_auth_removes_a_signature(http):
    seen = []
    http._transport = Router(api=lambda r: seen.append(r) or httpx2.Response(200, json={}))
    http.create_http_client("api", BASE)
    http.set_hmac_signing("api", "s3cret")
    http.clear_client_auth("api")
    http.http_post("/x", client="api", content="a")
    assert "x-signature" not in seen[0].headers


def test_sigv4_signs_a_file_upload_over_what_is_sent(http, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("file-data")
    seen = []
    http._transport = Router(api=lambda r: seen.append(r) or httpx2.Response(200, json={}))
    http.create_http_client("gw", BASE)
    http.set_aws_sigv4_auth("gw", AWS_KEY, AWS_SECRET, "us-east-1", "s3")
    http.http_post("/up", client="gw", files={"f": str(path)})
    assert seen[0].headers["x-amz-content-sha256"] == hashlib.sha256(seen[0].content).hexdigest()


def test_a_short_lived_token_is_still_reused_for_half_its_life(http, clock):
    def short(request):
        router.issued += 1
        return httpx2.Response(200, json={"access_token": f"tok-{router.issued}", "expires_in": 20})

    router = oauth(http, Router(token=short), clock=clock)
    call(http)
    call(http)  # a fixed 30 s margin would have refetched on every call
    assert router.issued == 1
    clock["advance"](11)  # past half of its 20 s life
    call(http)
    assert router.issued == 2


def test_a_token_cleared_by_another_thread_is_never_sent_as_none(http):
    router = oauth(http)
    auth = http._clients["api"].auth
    original = auth._renew
    cleared = []

    def renew_then_lose_it(stale):
        yield from original(stale)
        if not cleared:
            cleared.append(True)
            auth.invalidate()  # another thread got a 401 and cleared the token

    auth._renew = renew_then_lose_it
    call(http)
    assert all("None" not in r.headers["authorization"] for r in router.api_requests)
    assert router.api_requests[0].headers["authorization"] == "Bearer tok-2"
