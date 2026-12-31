"""Load OpenAPI Spec and Assert Response Matches OpenAPI against a small 3.0 and 3.1 description."""

from __future__ import annotations

import copy
import json

import httpx2
import pytest

from rf_httpx.httpy import HTTPX

from .test_http_requests import BASE, connect, get

PET = {
    "type": "object",
    "required": ["id", "name"],
    "properties": {
        "id": {"type": "integer"},
        "name": {"type": "string"},
        "tag": {"type": "string", "nullable": True},
        "status": {"type": "string", "enum": ["available", "sold"]},
    },
}
SPEC30 = {
    "openapi": "3.0.3",
    "info": {"title": "Pets", "version": "1.2"},
    "servers": [{"url": "https://api.example.test/v1"}],
    "paths": {
        "/pets": {
            "get": {
                "operationId": "listPets",
                "tags": ["pets"],
                "parameters": [
                    {"name": "limit", "in": "query", "schema": {"type": "integer", "maximum": 50}},
                    {
                        "name": "X-Tenant",
                        "in": "header",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                ],
                "responses": {
                    "200": {
                        "description": "ok",
                        "headers": {
                            "X-Total": {"required": True, "schema": {"type": "integer"}},
                        },
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "array",
                                    "items": {"$ref": "#/components/schemas/Pet"},
                                }
                            }
                        },
                    },
                    "default": {"$ref": "#/components/responses/Problem"},
                },
            },
            "post": {
                "operationId": "addPet",
                "tags": ["pets"],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}
                    },
                },
                "responses": {
                    "201": {
                        "description": "made",
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}
                        },
                    },
                    "204": {"description": "nothing"},
                },
            },
        },
        "/pets/{petId}": {
            "parameters": [
                {"name": "petId", "in": "path", "required": True, "schema": {"type": "integer"}}
            ],
            "get": {
                "operationId": "getPet",
                "responses": {
                    "200": {
                        "description": "ok",
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}
                        },
                    },
                    "4XX": {"$ref": "#/components/responses/Problem"},
                },
            },
        },
        "/pets/mine": {
            "get": {"responses": {"200": {"description": "ok", "content": {"text/plain": {}}}}}
        },
    },
    "components": {
        "schemas": {"Pet": PET},
        "responses": {
            "Problem": {
                "description": "problem",
                "content": {
                    "application/problem+json": {
                        "schema": {
                            "type": "object",
                            "required": ["title"],
                            "properties": {"title": {"type": "string"}},
                        }
                    }
                },
            }
        },
    },
}


def spec31():
    doc = copy.deepcopy(SPEC30)
    doc["openapi"] = "3.1.0"
    doc["components"]["schemas"]["Pet"]["properties"]["tag"] = {"type": ["string", "null"]}
    return doc


@pytest.fixture
def http():
    lib = HTTPX()
    lib.load_openapi_spec(copy.deepcopy(SPEC30))
    return lib


def reply(status=200, body=None, kind="application/json", headers=()):
    content = (
        b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    )
    return httpx2.Response(
        status,
        headers=[("Content-Type", kind), *headers] if content else list(headers),
        content=content,
    )


def check(http, url, *answers, method="GET", spec="default", **call):
    connect(http, *answers, headers={"X-Tenant": "t1"})
    resp = (
        http.http_get(url, client="api")
        if method == "GET"
        else getattr(http, f"http_{method.lower()}")(url, client="api", **call)
    )
    return http.assert_response_matches_openapi(resp, spec)


PETS = [{"id": 1, "name": "Rex", "tag": None}]


# ── loading ──────────────────────────────────────────────────────────────────


def test_load_returns_a_summary_and_reads_json_yaml_and_files(tmp_path):
    lib = HTTPX()
    assert lib.load_openapi_spec(copy.deepcopy(SPEC30)) == {
        "title": "Pets",
        "version": "1.2",
        "openapi": "3.0.3",
        "operations": 4,
    }
    yaml_file = tmp_path / "spec.yaml"
    yaml_file.write_text(
        "openapi: 3.1.0\ninfo: {title: Y, version: '1'}\npaths: {/a: {get: {responses: {'200': {description: ok}}}}}\n"
    )
    assert lib.load_openapi_spec(str(yaml_file), name="y")["operations"] == 1
    json_file = tmp_path / "spec.json"
    json_file.write_text(json.dumps(SPEC30))
    assert lib.load_openapi_spec(str(json_file), name="j")["title"] == "Pets"
    assert lib.load_openapi_spec(json.dumps(SPEC30), name="t")["title"] == "Pets"


@pytest.mark.parametrize(
    ("doc", "message"),
    [
        ({"swagger": "2.0", "paths": {}}, "Swagger 2.0 is not supported"),
        ({"openapi": "4.0.0", "paths": {}}, "Expected an OpenAPI 3.0 or 3.1"),
        ({"openapi": "3.0.0"}, "has no 'paths'"),
        (
            {"openapi": "3.0.0", "paths": {"/a": {"get": {"$ref": "other.yaml#/x"}}}},
            "outside itself",
        ),
    ],
)
def test_load_rejects_what_it_cannot_use(doc, message):
    with pytest.raises(ValueError, match=f"Load OpenAPI Spec: .*{message}"):
        HTTPX().load_openapi_spec(doc)


def test_load_missing_file_says_where():
    with pytest.raises(ValueError, match="not found"):
        HTTPX().load_openapi_spec("/nope/spec.yaml")


# ── responses ────────────────────────────────────────────────────────────────


def test_a_matching_list_response_passes_and_names_the_operation(http):
    info = check(http, "/v1/pets", reply(body=PETS, headers=[("X-Total", "1")]))
    assert info == {"method": "GET", "path": "/pets", "operation_id": "listPets", "status": 200}


def test_every_schema_problem_is_listed_with_its_path(http):
    body = [{"id": "x", "name": 5, "status": "gone"}, {"id": 2}]
    with pytest.raises(AssertionError) as caught:
        check(http, "/v1/pets", reply(body=body, headers=[("X-Total", "2")]))
    text = str(caught.value)
    assert "GET /pets (200) does not match the OpenAPI description (4 problems)" in text
    assert "response body $[0].id: 'x' is not of type 'integer'" in text
    assert "response body $[0].name: 5 is not of type 'string'" in text
    assert "response body $[0].status: 'gone' is not one of" in text
    assert "response body $[1]: 'name' is a required property" in text


def test_nullable_in_3_0_and_type_null_in_3_1_both_accept_null():
    for doc in (SPEC30, spec31()):
        lib = HTTPX()
        lib.load_openapi_spec(copy.deepcopy(doc))
        assert check(lib, "/v1/pets", reply(body=PETS, headers=[("X-Total", "1")]))["status"] == 200


def test_an_undocumented_status_lists_the_documented_ones(http):
    with pytest.raises(
        AssertionError, match=r"status 500 is not documented for POST \(documented: 201, 204\)"
    ):
        check(
            http,
            "/v1/pets",
            reply(500, body=b"boom", kind="text/plain"),
            method="POST",
            json=PETS[0],
        )


def test_default_and_range_responses_cover_other_statuses(http):
    problem = reply(503, body={"title": "down"}, kind="application/problem+json", headers=[])
    # default covers /pets 503; 4XX covers /pets/{id} 404
    assert check(http, "/v1/pets", problem)["status"] == 503
    assert (
        check(
            http, "/v1/pets/9", reply(404, body={"title": "no"}, kind="application/problem+json")
        )["status"]
        == 404
    )
    with pytest.raises(AssertionError, match="response body \\$: 'title' is a required property"):
        check(
            http, "/v1/pets/9", reply(404, body={"detail": "no"}, kind="application/problem+json")
        )


def test_a_content_type_that_is_not_documented_is_reported(http):
    with pytest.raises(
        AssertionError,
        match="content type 'text/html' is not documented for 200 \\(documented: application/json\\)",
    ):
        check(http, "/v1/pets", reply(body=b"<p>", kind="text/html", headers=[("X-Total", "1")]))


def test_a_body_where_none_is_documented_is_reported(http):
    with pytest.raises(
        AssertionError, match="response 204 has a body, but the description documents none"
    ):
        check(
            http,
            "/v1/pets",
            reply(204, body=b"oops", kind="text/plain"),
            method="POST",
            json=PETS[0],
        )


def test_a_documented_header_must_be_present_and_typed(http):
    with pytest.raises(AssertionError, match="response header 'X-Total' is required but missing"):
        check(http, "/v1/pets", reply(body=PETS))
    with pytest.raises(
        AssertionError, match=r"response header 'X-Total'.*'many' is not of type 'integer'"
    ):
        check(http, "/v1/pets", reply(body=PETS, headers=[("X-Total", "many")]))


def test_non_json_bodies_are_checked_for_content_type_only(http):
    assert (
        check(http, "/v1/pets/mine", reply(body=b"hello", kind="text/plain"))["path"]
        == "/pets/mine"
    )


def test_the_most_specific_path_wins(http):
    # /pets/mine is a literal, /pets/{petId} a template: the literal is picked.
    assert check(http, "/v1/pets/mine", reply(body=b"x", kind="text/plain"))["path"] == "/pets/mine"
    assert check(http, "/v1/pets/5", reply(body=PETS[0]))["path"] == "/pets/{petId}"


def test_unknown_operation_suggests_the_closest(http):
    with pytest.raises(
        AssertionError,
        match=r"GET /v1/pet is not in the OpenAPI description 'default'. Closest in the description: GET /pets",
    ):
        check(http, "/v1/pet", reply(body=PETS))


def test_the_base_path_of_servers_is_optional(http):
    assert check(http, "/pets/5", reply(body=PETS[0]))["operation_id"] == "getPet"


# ── requests ─────────────────────────────────────────────────────────────────


def test_request_parameters_and_body_are_checked(http):
    connect(http, reply(body=PETS, headers=[("X-Total", "1")]))  # no X-Tenant header on this client
    resp = http.http_get("/v1/pets", client="api", params={"limit": "500"})
    with pytest.raises(AssertionError) as caught:
        http.assert_response_matches_openapi(resp)
    text = str(caught.value)
    assert "request header parameter 'X-Tenant' is required but was not sent" in text
    assert "request query 'limit': 500 is greater than the maximum of 50" in text


def test_request_body_is_validated_against_the_request_schema(http):
    connect(http, reply(201, body=PETS[0]), headers={"X-Tenant": "t"})
    resp = http.http_post("/v1/pets", client="api", json={"id": "bad"})
    with pytest.raises(AssertionError) as caught:
        http.assert_response_matches_openapi(resp)
    assert "request body $.id: 'bad' is not of type 'integer'" in str(caught.value)
    assert "request body $: 'name' is a required property" in str(caught.value)
    http.assert_response_matches_openapi(resp, check_request=False)


def test_a_path_parameter_of_the_wrong_type_is_reported(http):
    with pytest.raises(
        AssertionError, match="request path 'petId': 'abc' is not of type 'integer'"
    ):
        check(http, "/v1/pets/abc", reply(body=PETS[0]))


# ── masking and keywords ─────────────────────────────────────────────────────


def test_values_under_secret_names_are_masked():
    lib = HTTPX()
    doc = {
        "openapi": "3.1.0",
        "paths": {
            "/login": {
                "get": {
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {"password": {"type": "integer"}},
                                    }
                                }
                            },
                        }
                    }
                }
            }
        },
    }
    lib.load_openapi_spec(doc)
    connect(lib, reply(body={"password": "hunter2"}))
    resp = get(lib, "/login")
    with pytest.raises(AssertionError) as caught:
        lib.assert_response_matches_openapi(resp)
    assert "hunter2" not in str(caught.value)
    assert "masked" in str(caught.value)


def test_message_replaces_the_report_and_unknown_spec_is_an_error(http):
    connect(http, reply(body=[{"id": "x"}], headers=[("X-Total", "1")]), headers={"X-Tenant": "t"})
    resp = get(http, "/v1/pets")
    with pytest.raises(AssertionError, match=r"^contract broken$"):
        http.assert_response_matches_openapi(resp, message="contract broken")
    with pytest.raises(RuntimeError, match="no spec named 'other' \\(loaded: default\\)"):
        http.assert_response_matches_openapi(resp, spec="other")
    with pytest.raises(TypeError, match="Assert Response Matches OpenAPI"):
        http.assert_response_matches_openapi("text")


def test_get_openapi_operations_lists_and_filters(http):
    ops = http.get_openapi_operations()
    assert {(o["method"], o["path"]) for o in ops} == {
        ("GET", "/pets"),
        ("POST", "/pets"),
        ("GET", "/pets/{petId}"),
        ("GET", "/pets/mine"),
    }
    listing = next(o for o in ops if o["operation_id"] == "listPets")
    assert listing["statuses"] == ["200", "default"] and listing["tags"] == ["pets"]
    assert len(http.get_openapi_operations(tag="pets")) == 2
    with pytest.raises(RuntimeError, match="no spec named 'x'"):
        http.get_openapi_operations("x")


# ── YAML status codes, parameter types and encoded paths ─────────────────────

_YAML = """
openapi: 3.0.3
info: {title: Y, version: '1'}
paths:
  /items:
    get:
      parameters:
        - {name: n, in: query, schema: {type: integer, nullable: true}}
        - {name: ids, in: query, schema: {type: array, items: {type: integer}}}
        - {name: mode, in: query, schema: {oneOf: [{type: integer}, {type: string, enum: [all]}]}}
      responses:
        200:
          description: ok
          content:
            application/json:
              schema: {type: object}
  /files/{name}:
    get:
      parameters:
        - {name: name, in: path, required: true, schema: {type: string}}
      responses:
        200: {description: ok}
"""


def _yaml_lib(tmp_path):
    lib = HTTPX()
    path = tmp_path / "spec.yaml"
    path.write_text(_YAML)
    lib.load_openapi_spec(str(path))
    return lib


def test_yaml_status_codes_written_without_quotes_still_match(tmp_path):
    lib = _yaml_lib(tmp_path)
    connect(lib, reply(body={}))
    lib.assert_response_matches_openapi(lib.http_get("/items", client="api"))


def test_a_nullable_or_array_query_parameter_is_checked_as_its_real_type(tmp_path):
    lib = _yaml_lib(tmp_path)
    connect(lib, reply(body={}))
    for params in ({"n": "5"}, {"ids": "1"}, {"ids": ["1", "2"]}, {"mode": "7"}, {"mode": "all"}):
        lib.assert_response_matches_openapi(lib.http_get("/items", client="api", params=params))
    with pytest.raises(AssertionError, match="request query 'ids'"):
        lib.assert_response_matches_openapi(
            lib.http_get("/items", client="api", params={"ids": ["1", "x"]})
        )
    with pytest.raises(AssertionError, match="request query 'n'"):
        lib.assert_response_matches_openapi(lib.http_get("/items", client="api", params={"n": "x"}))


def test_an_encoded_slash_stays_in_its_path_segment_and_is_decoded_once(tmp_path):
    lib = _yaml_lib(tmp_path)
    connect(lib, httpx2.Response(200))
    lib.assert_response_matches_openapi(lib.http_get("/files/a%2Fb", client="api"))
    lib.assert_response_matches_openapi(lib.http_get("/files/a%2541", client="api"))
    spec = lib._specs["default"]
    assert spec.find("GET", httpx2.URL(f"{BASE}/files/a%2Fb"))[3] == {"name": "a/b"}
    assert spec.find("GET", httpx2.URL(f"{BASE}/files/a%2541"))[3] == {"name": "a%41"}


def test_an_empty_body_is_reported_when_a_schema_is_documented(http):
    with pytest.raises(AssertionError, match="has no body, but the description documents one"):
        check(http, "/v1/pets", httpx2.Response(200, headers=[("X-Total", "1")]))


def test_a_wildcard_media_type_still_validates_a_json_body():
    doc = {
        "openapi": "3.0.3",
        "info": {"title": "W", "version": "1"},
        "paths": {
            "/w": {
                "get": {
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {"*/*": {"schema": {"type": "object", "required": ["id"]}}},
                        }
                    }
                }
            }
        },
    }
    lib = HTTPX()
    lib.load_openapi_spec(doc)
    connect(lib, reply(body={"name": "x"}))
    with pytest.raises(AssertionError, match="'id' is a required property"):
        lib.assert_response_matches_openapi(lib.http_get("/w", client="api"))
