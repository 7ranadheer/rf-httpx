"""Header values, Set-Cookie attributes, the redirect chain and saving a body."""

from __future__ import annotations

import httpx2
import pytest

from rf_httpx._reading import parse_set_cookie
from rf_httpx.httpy import HTTPX

from .test_http_requests import connect, get


@pytest.fixture
def http():
    return HTTPX()


def reply(status=200, headers=(), content=b"ok"):
    return httpx2.Response(status, headers=list(headers), content=content)


# ── header values ────────────────────────────────────────────────────────────


def test_header_values_keeps_repeated_headers_apart(http):
    connect(http, reply(headers=[("Link", "</a>; rel=next"), ("Link", "</b>; rel=prev")]))
    resp = get(http)
    assert http.get_response_header_values(resp, "link") == ["</a>; rel=next", "</b>; rel=prev"]
    assert "," in http.get_response_header(resp, "Link")


def test_header_values_absent_header_is_an_empty_list(http):
    connect(http, reply())
    assert http.get_response_header_values(get(http), "X-None") == []


def test_header_values_assert_inline(http):
    from assertionengine import AssertionOperator as Op

    connect(http, reply(headers=[("Via", "a"), ("Via", "b")]))
    resp = get(http)
    http.get_response_header_values(resp, "Via", Op.contains, "b")
    with pytest.raises(AssertionError, match="Response header values Via"):
        http.get_response_header_values(resp, "Via", Op["=="], ["a"])


# ── Set-Cookie ───────────────────────────────────────────────────────────────

SID = "sid=abc123; Path=/; Max-Age=3600; HttpOnly; Secure; SameSite=Strict"
PREF = 'pref="x y"; Domain=example.com; Expires=Wed, 21 Oct 2026 07:28:00 GMT'


def test_parse_set_cookie_reads_every_attribute():
    assert parse_set_cookie(SID) == {
        "name": "sid",
        "value": "abc123",
        "domain": None,
        "path": "/",
        "expires": None,
        "max_age": 3600,
        "secure": True,
        "http_only": True,
        "same_site": "Strict",
    }
    pref = parse_set_cookie(PREF)
    assert pref["value"] == "x y"
    assert pref["domain"] == "example.com"
    assert pref["expires"] == "Wed, 21 Oct 2026 07:28:00 GMT"
    assert pref["secure"] is False and pref["http_only"] is False


def test_parse_set_cookie_ignores_a_bad_max_age_and_keeps_equals_in_values():
    cookie = parse_set_cookie("t=a=b==; Max-Age=soon; httponly")
    assert cookie["value"] == "a=b=="
    assert cookie["max_age"] is None
    assert cookie["http_only"] is True


def test_set_cookie_attribute_assertions(http):
    from assertionengine import AssertionOperator as Op

    connect(http, reply(headers=[("Set-Cookie", SID), ("Set-Cookie", PREF)]))
    resp = get(http)
    assert http.get_response_set_cookie(resp, "sid", "http_only", Op["=="], "true") is True
    http.get_response_set_cookie(resp, "sid", "same_site", Op["=="], "Strict")
    http.get_response_set_cookie(resp, "sid", "max_age", Op[">="], "3600")
    assert http.get_response_set_cookie(resp, "pref")["domain"] == "example.com"
    assert http.get_response_set_cookie(resp, "gone") is None
    with pytest.raises(AssertionError, match="Set-Cookie pref secure"):
        http.get_response_set_cookie(resp, "pref", "secure", Op["=="], True)


def test_set_cookie_unknown_attribute_lists_the_choices(http):
    connect(http, reply())
    with pytest.raises(ValueError, match="attribute must be one of name, value, domain"):
        http.get_response_set_cookie(get(http), "sid", "httponly")


def test_set_cookies_list_and_jmespath(http):
    from assertionengine import AssertionOperator as Op

    connect(http, reply(headers=[("Set-Cookie", SID), ("Set-Cookie", PREF)]))
    resp = get(http)
    assert http.get_response_set_cookies(resp, "[*].name") == ["sid", "pref"]
    http.get_response_set_cookies(resp, "[?!secure].name", Op["=="], ["pref"])
    with pytest.raises(AssertionError, match=r"Set-Cookie \[\?!http_only\]\.name"):
        http.get_response_set_cookies(resp, "[?!http_only].name", Op["=="], [])
    with pytest.raises(ValueError, match="Get Response Set Cookies: '\\[\\?' is not a valid path"):
        http.get_response_set_cookies(resp, "[?")


def test_no_cookies_is_an_empty_list(http):
    connect(http, reply())
    assert http.get_response_set_cookies(get(http)) == []


# ── redirect chain ───────────────────────────────────────────────────────────


def test_redirect_chain_lists_each_hop_then_the_final_response(http):
    connect(
        http,
        reply(301, [("Location", "/b")]),
        reply(302, [("Location", "http://other.test/c")]),
        reply(200),
    )
    resp = http.http_get("/a", client="api", follow_redirects=True)
    chain = http.get_redirect_chain(resp)
    assert [hop["status"] for hop in chain] == [301, 302, 200]
    assert chain[0]["location"] == "/b"
    assert chain[-1]["location"] is None
    assert chain[-1]["url"] == "http://other.test/c"
    assert http.get_redirect_chain(resp, "[*].status") == [301, 302, 200]
    assert http.get_redirect_chain(resp, "length(@)") == 3


def test_redirect_chain_without_following_is_the_one_response(http):
    connect(http, reply(302, [("Location", "/b")]))
    chain = http.get_redirect_chain(get(http))
    assert [(hop["status"], hop["location"]) for hop in chain] == [(302, "/b")]


def test_redirect_chain_asserts_and_names_the_path(http):
    from assertionengine import AssertionOperator as Op

    connect(http, reply(301, [("Location", "/b")]), reply(200))
    resp = http.http_get("/a", client="api", follow_redirects=True)
    http.get_redirect_chain(resp, "length(@)", Op["<="], "2")
    with pytest.raises(AssertionError, match="Redirect chain length"):
        http.get_redirect_chain(resp, "length(@)", Op["=="], 1)


# ── save body ────────────────────────────────────────────────────────────────


def test_save_response_body_writes_exact_bytes_and_makes_folders(http, tmp_path):
    data = bytes(range(256))
    connect(http, reply(content=data))
    target = tmp_path / "deep" / "dir" / "file.bin"
    saved = http.save_response_body(get(http), str(target))
    assert saved == str(target.resolve())
    assert target.read_bytes() == data


def test_save_response_body_refuses_a_folder_and_a_non_response(http, tmp_path):
    connect(http, reply())
    with pytest.raises(ValueError, match="is a folder"):
        http.save_response_body(get(http), str(tmp_path))
    with pytest.raises(TypeError, match="Save Response Body"):
        http.save_response_body("text", str(tmp_path / "x"))
