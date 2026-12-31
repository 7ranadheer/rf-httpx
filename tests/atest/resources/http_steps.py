"""Python-authored equivalents of the http.robot scenarios, used by its "Python steps" section.

Same intent as web_steps.py — one Python `@keyword` per RF test case, same name,
same actions/assertions, proving the "Python steps" authoring style holds for RFHTTPX too.
"""

from __future__ import annotations

from assertionengine import AssertionOperator
from query_helpers import query_json, query_xml_string
from robot.api.deco import keyword, library

from rf_httpx import HTTPX as RFHTTPX


@library(scope="TEST")
class http_steps:
    """Python-authored equivalents of the http.robot acceptance scenarios."""

    @keyword("GET Returns 200 With JSON Body")
    def get_returns_200_with_json_body(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/get", client="api")
        http.get_response_status(resp, AssertionOperator["=="], 200)
        http.get_response_header(resp, "Content-Type", AssertionOperator["contains"], "json")
        http.get_response_time(resp, AssertionOperator["<"], 30000)

    @keyword("GET With Query Params Are Echoed")
    def get_with_query_params_are_echoed(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/get", client="api", params={"role": "admin"})
        assert resp.status_code == 200, resp.status_code
        role = query_json(resp.json(), "args.role[0]")
        assert role == "admin", role

    @keyword("POST Echoes JSON Body")
    def post_echoes_json_body(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_post("/post", client="api", json={"name": "widget", "qty": 3})
        assert resp.status_code == 200, resp.status_code
        name = query_json(resp.json(), "json.name")
        assert name == "widget", name

    @keyword("POST Sends Form Fields And Raw Content")
    def post_sends_form_fields_and_raw_content(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_post("/post", client="api", data={"user": "ada"})
        http.get_response_json(resp, "form.user[0]", AssertionOperator["=="], "ada")
        resp = http.http_post(
            "/post",
            client="api",
            content="hello",
            headers={"Content-Type": "text/plain"},
        )
        http.get_response_json(resp, "data", AssertionOperator["=="], "hello")

    @keyword("PUT And PATCH And DELETE")
    def put_and_patch_and_delete(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_put("/put", client="api", json={"v": 1})
        assert resp.status_code == 200, resp.status_code
        resp = http.http_patch("/patch", client="api", json={"v": 2})
        assert resp.status_code == 200, resp.status_code
        resp = http.http_delete("/delete", client="api")
        assert resp.status_code == 200, resp.status_code

    @keyword("HEAD And OPTIONS")
    def head_and_options(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_head("/get", client="api")
        assert resp.status_code == 200, resp.status_code
        resp = http.http_options("/get", client="api")
        assert resp.status_code == 200, resp.status_code

    @keyword("A Redirect Is Not Followed By Default")
    def a_redirect_is_not_followed_by_default(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/redirect/1", client="api")
        assert resp.status_code == 302, resp.status_code
        resp = http.http_get("/redirect/1", client="api", follow_redirects=True)
        assert resp.status_code == 200, resp.status_code

    @keyword("Status Code Endpoints")
    def status_code_endpoints(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/status/404", client="api")
        assert resp.status_code == 404, resp.status_code
        resp = http.http_get("/status/204", client="api")
        assert resp.status_code == 204, resp.status_code

    @keyword("Bearer Token Unlocks /bearer")
    def bearer_token_unlocks_bearer(self) -> None:
        http = RFHTTPX.instance()
        http.clear_client_auth("api")
        resp = http.http_get("/bearer", client="api")
        assert resp.status_code == 401, resp.status_code
        http.set_bearer_token("api", "test-token")
        resp = http.http_get("/bearer", client="api")
        assert resp.status_code == 200, resp.status_code
        token = query_json(resp.json(), "token")
        assert token == "test-token", token
        http.clear_client_auth("api")

    @keyword("Basic Auth Unlocks /basic-auth")
    def basic_auth_unlocks_basic_auth(self) -> None:
        http = RFHTTPX.instance()
        http.set_basic_auth("api", "rf", "s3cret")
        resp = http.http_get("/basic-auth/rf/s3cret", client="api")
        assert resp.status_code == 200, resp.status_code
        authenticated = query_json(resp.json(), "authenticated")
        assert authenticated
        http.clear_client_auth("api")

    @keyword("API Key Header Is Sent")
    def api_key_header_is_sent(self) -> None:
        http = RFHTTPX.instance()
        http.set_api_key("api", "my-api-key")
        resp = http.http_get("/headers", client="api")
        key = query_json(resp.json(), 'headers."X-Api-Key"[0]')
        assert key == "my-api-key", key
        http.clear_client_auth("api")

    @keyword("Response Cookie Is Read")
    def response_cookie_is_read(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get(
            "/response-headers", client="api", params={"Set-Cookie": "session=abc123; Path=/"}
        )
        cookie = http.get_response_cookie(resp, "session")
        assert cookie == "abc123", cookie

    @keyword("GET With Retries And Expected Status Succeeds")
    def get_with_retries_and_expected_status_succeeds(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/get", client="api", expected_status="2xx", retries=3)
        assert resp.status_code == 200, resp.status_code

    @keyword("A Wrong Status Raises With The Expectation")
    def a_wrong_status_raises_with_the_expectation(self) -> None:
        http = RFHTTPX.instance()
        try:
            http.http_get("/status/500", client="api", expected_status=200)
        except AssertionError as error:
            assert "returned 500" in str(error), error
            assert "expected 200" in str(error), error
        else:
            raise AssertionError("expected a status mismatch to raise")

    @keyword("POST With files= Sends Multipart")
    def post_with_files_sends_multipart(self, file_path: str) -> None:
        http = RFHTTPX.instance()
        resp = http.http_post("/post", client="api", files={"file": file_path})
        assert resp.status_code == 200, resp.status_code
        uploaded = query_json(resp.json(), "files.file[0]")
        assert uploaded == "hello-rf", uploaded

    @keyword("Query JSON On Response")
    def query_json_on_response(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/json", client="api")
        title = query_json(resp.json(), "slideshow.title")
        assert title == "Sample Slide Show", title
        author = query_json(resp.json(), "slideshow.author")
        assert author is not None

    @keyword("JSON Schema Validates Response")
    def json_schema_validates_response(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/json", client="api")
        schema = {
            "type": "object",
            "required": ["slideshow"],
            "properties": {"slideshow": {"type": "object"}},
        }
        http.assert_json_schema(resp, schema)

    @keyword("Parse XML Response By Attribute")
    def parse_xml_response_by_attribute(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/xml", client="api")
        content_type = http.get_response_header(resp, "Content-Type")
        assert "xml" in content_type, content_type
        title = query_xml_string(resp.text, "slideshow.@title")
        assert title == "Sample Slide Show", title

    @keyword("Close HTTP Client Removes A Single Client")
    def close_http_client_removes_a_single_client(self, base: str) -> None:
        http = RFHTTPX.instance()
        http.create_http_client("scratch", base)
        resp = http.http_get("/get", client="scratch")
        assert resp.status_code == 200, resp.status_code
        http.close_http_client("scratch")
        try:
            http.http_get("/get", client="scratch")
        except Exception:
            pass
        else:
            raise AssertionError("expected GET on a deleted client to raise")

    @keyword("Log Response Writes Request And Response Details")
    def log_response_writes_request_and_response_details(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/get", client="api")
        http.log_response(resp)

    @keyword("Continue On Failure Collects Multiple Soft Assertions")
    def continue_on_failure_collects_multiple_soft_assertions(self) -> None:
        http = RFHTTPX.instance()
        resp = http.http_get("/get", client="api")
        assert resp.status_code == 200, resp.status_code
        content_type = http.get_response_header(resp, "Content-Type")
        assert "json" in content_type, content_type
        rt = http.get_response_time(resp)
        assert rt < 30000, rt
