"""Edge cases of the HTTP library's helpers: spec loading, HAR file rules, value coercion."""

from __future__ import annotations

import copy
import json

import httpx2
import pytest

from rf_httpx import _har, _openapi
from rf_httpx._response import coerce_expected, format_response, validate_json_schema
from rf_httpx.httpy import HTTPX

MINIMAL = {"openapi": "3.0.3", "info": {"title": "T", "version": "1"}, "paths": {}}


# ── loading an OpenAPI description ───────────────────────────────────────────


def test_a_description_is_read_from_a_json_or_yaml_file(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps(MINIMAL))
    (tmp_path / "b.yaml").write_text("openapi: 3.1.0\ninfo: {title: T, version: '1'}\npaths: {}\n")
    assert _openapi.load_document(str(tmp_path / "a.json"))[0]["openapi"] == "3.0.3"
    doc, origin = _openapi.load_document(str(tmp_path / "b.yaml"))
    assert doc["openapi"] == "3.1.0"
    assert origin.endswith("b.yaml")


def test_a_missing_file_is_named():
    with pytest.raises(_openapi.SpecError, match="OpenAPI description not found"):
        _openapi.load_document("/no/such/spec.yaml")


def test_text_that_is_not_an_object_or_not_yaml_is_rejected():
    with pytest.raises(_openapi.SpecError, match="object at the top level"):
        _openapi._parse("[1, 2]")
    with pytest.raises(_openapi.SpecError, match="neither JSON nor YAML"):
        _openapi._parse("a: [unclosed")


def test_a_description_is_downloaded_from_a_url(monkeypatch):
    monkeypatch.setattr(
        httpx2,
        "get",
        lambda url, **kw: httpx2.Response(
            200, text=json.dumps(MINIMAL), request=httpx2.Request("GET", url)
        ),
    )
    doc, origin = _openapi.load_document("https://example.test/openapi.json")
    assert doc["info"]["title"] == "T"
    assert origin == "https://example.test/openapi.json"


def test_a_failed_download_says_where_it_failed(monkeypatch):
    def fail(url, **kw):
        raise httpx2.ConnectError("refused")

    monkeypatch.setattr(httpx2, "get", fail)
    with pytest.raises(_openapi.SpecError, match=r"Could not download .* from https://example"):
        _openapi.load_document("https://example.test/openapi.json")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"openapi": None, "swagger": "2.0"}, "Swagger 2.0 is not supported"),
        ({"openapi": "4.0.0"}, "Expected an OpenAPI 3.0 or 3.1 description"),
        ({"paths": None}, "has no 'paths'"),
        (
            {"paths": {"/a": {"get": {"parameters": [{"$ref": "other.yaml#/p"}]}}}},
            "refers to 'other.yaml#/p' outside itself",
        ),
    ],
)
def test_an_unusable_description_is_refused_with_the_reason(change, message):
    doc = {**copy.deepcopy(MINIMAL), **change}
    doc = {k: v for k, v in doc.items() if v is not None}
    with pytest.raises(_openapi.SpecError, match=message):
        _openapi.OpenAPISpec(doc, "text", "default")


def test_a_reference_that_points_nowhere_or_loops_is_reported():
    spec = _openapi.OpenAPISpec(copy.deepcopy(MINIMAL), "text", "default")
    with pytest.raises(_openapi.SpecError, match="does not point at anything"):
        spec._get("#/components/schemas/Missing")
    spec.doc["loop"] = {"$ref": "#/loop"}
    with pytest.raises(_openapi.SpecError, match="Too many chained references"):
        spec.deref({"$ref": "#/loop"}, "")


def test_nullable_is_added_to_a_type_list_and_to_an_enum():
    node = {"type": ["string", "integer"], "nullable": True, "enum": ["a"]}
    _openapi._nullable(node)
    assert node == {"type": ["string", "integer", "null"], "enum": ["a", None]}


# ── request checks that need no server ───────────────────────────────────────

BODY_SPEC = {
    **MINIMAL,
    "paths": {
        "/n/{id}": {
            "post": {
                "parameters": [
                    {"name": "id", "in": "path", "required": True, "schema": {"type": "number"}},
                    {"name": "on", "in": "query", "schema": {"type": "boolean"}},
                ],
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"type": "object"}}},
                },
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}


def _check(request: httpx2.Request) -> list[str]:
    spec = _openapi.OpenAPISpec(copy.deepcopy(BODY_SPEC), "text", "default")
    response = httpx2.Response(200, request=request)
    return spec.check(response)[1]


def test_a_required_body_that_is_missing_is_reported():
    errors = _check(httpx2.Request("POST", "https://x.test/n/1.5"))
    assert "the request has no body, but the description requires one" in errors


def test_a_content_type_the_description_does_not_list_is_reported():
    request = httpx2.Request(
        "POST", "https://x.test/n/1", content=b"hi", headers={"Content-Type": "text/plain"}
    )
    (error,) = _check(request)
    assert (
        "request content type 'text/plain' is not documented (documented: application/json)"
        in error
    )


def test_a_body_that_is_not_json_is_reported():
    request = httpx2.Request(
        "POST", "https://x.test/n/1", content=b"{oops", headers={"Content-Type": "application/json"}
    )
    assert "request body is not valid JSON" in _check(request)


def test_number_and_boolean_parameters_are_read_as_their_type():
    request = httpx2.Request(
        "POST",
        "https://x.test/n/2.5?on=true",
        json={},
    )
    assert _check(request) == []
    bad = httpx2.Request("POST", "https://x.test/n/abc?on=maybe", json={})
    text = " ".join(_check(bad))
    assert "request path 'id': 'abc' is not of type 'number'" in text
    assert "request query 'on': 'maybe' is not of type 'boolean'" in text


# ── HAR file rules ───────────────────────────────────────────────────────────


@pytest.fixture
def http(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return HTTPX()


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("/abs/x.har", "relative .har path"),
        ("../x.har", "relative .har path"),
        ("notes.txt", "relative .har path"),
        ("bad\x01.har", "control characters"),
    ],
)
def test_a_har_filename_must_stay_inside_the_output_folder(http, name, message):
    with pytest.raises(ValueError, match=message):
        http.start_har_recording(name)


@pytest.mark.parametrize("limit", [0, -1, 1024 * 1024 + 1])
def test_the_har_body_limit_has_bounds(http, limit):
    with pytest.raises(ValueError, match="between 1 and 1048576"):
        http.start_har_recording("a.har", max_body_bytes=limit)


def test_a_bad_attempt_or_execution_id_is_refused(monkeypatch):
    monkeypatch.setenv(_har.ATTEMPT_ENV, "0")
    with pytest.raises(ValueError, match="attempt must be positive"):
        _har.recording_context()
    monkeypatch.setenv(_har.ATTEMPT_ENV, "1")
    monkeypatch.setenv(_har.RUN_ENV, "../escape")
    with pytest.raises(ValueError, match="Invalid HAR execution identifier"):
        _har.recording_context()


@pytest.mark.parametrize(
    ("body", "mime", "expected"),
    [
        (None, "application/json", "stream or unavailable"),
        ("x" * 20, "application/json", "exceeds configured capture limit"),
        (b"\xff\xfe", "application/json", "only JSON and form bodies"),
        ("plain", "text/plain", "only JSON and form bodies"),
        ("a=1&password=2", "application/x-www-form-urlencoded", "a=1"),
    ],
)
def test_a_recorded_body_is_trimmed_masked_or_left_out(body, mime, expected):
    assert expected in _har.body_preview(body, mime, 10 if body == "x" * 20 else 100)


def test_a_form_body_has_its_secrets_masked():
    text = _har.body_preview("a=1&password=hunter2", "application/x-www-form-urlencoded", 100)
    assert "hunter2" not in text


# ── comparing and describing responses ───────────────────────────────────────


@pytest.mark.parametrize(
    ("actual", "text", "expected"),
    [
        (200, "200", 200),
        (200, "200.5", 200.5),
        (1.5, "2", 2.0),
        (True, "yes", True),
        (True, "no", False),
        (200, "abc", "abc"),
        ("text", "200", "200"),
        (None, "200", "200"),
        (200, 200, 200),
        ([1], "x", "x"),
    ],
)
def test_expected_text_is_turned_into_the_type_of_the_value(actual, text, expected):
    assert coerce_expected(actual, text) == expected


def test_an_invalid_schema_is_reported_as_such():
    response = httpx2.Response(200, json={"a": 1}, request=httpx2.Request("GET", "https://x.test"))
    with pytest.raises(
        AssertionError, match="JSON Schema passed to 'Assert JSON Schema' is itself invalid"
    ):
        validate_json_schema(response, {"type": "nonsense"})


def test_a_long_body_is_cut_in_the_response_log():
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(200, text="a" * 50, headers={"Content-Type": "text/plain"})
    )
    with httpx2.Client(transport=transport) as client:
        response = client.get("https://x.test")
    text = format_response(response, max_body_length=10)
    assert "truncated at 10 chars" in text
    assert "a" * 11 not in text
    assert "Body" not in format_response(response, log_body=False)
