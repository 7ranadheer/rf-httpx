"""
api: HTTP / REST API testing library for Robot Framework, built on httpx2.

The verbs, their arguments and the response object follow httpx2, so what you know from
httpx or requests carries over: ``json=``, ``data=``, ``content=``, ``files=``, ``params=``,
``headers=``, ``cookies=``, ``auth=``, ``timeout=``, ``follow_redirects=``. A call returns the
``httpx2.Response``; read it with the getter keywords (which can assert inline, like the
Browser library) or as plain attributes such as ``${resp.status_code}``.

Keyword groups
  Client mgmt   Create HTTP Client, Close HTTP Client, Close All HTTP Clients
  Client auth   Set Bearer Token, Set Basic Auth, Set API Key, Set OAuth2 Auth, Get OAuth2 Token,
                Refresh OAuth2 Token, Set AWS SigV4 Auth, Set HMAC Signing, Clear Client Auth
  HTTP verbs    GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS
  Getters       Get Response Status, Get Response Header, Get Response Cookie,
                Get Response Time, Get Response Body, Get Response JSON, Get Response XML, Get SOAP Fault,
                Get Response Header Values,
                Get Response Set Cookie, Get Response Set Cookies, Get Redirect Chain,
                Save Response Body
  Assertions    Assert JSON Schema, Assert JSON Match
  Contract      Load OpenAPI Spec, Assert Response Matches OpenAPI, Get OpenAPI Operations
  Diagnostics   Log Response, Log Request, Get cURL Command, Set Trace Headers,
                Clear Trace Headers, Mask Sensitive Names
  Retries       Set Retry Policy, Wait Until Response
  Pages         Get All Pages
  Cleanup       Add Cleanup, Run Cleanups, Clear Cleanups
  Load          Send Concurrently, Send Requests Concurrently, Set Request Rate, Get Rate Limit,
                Summarize Responses
  Recording     Start HAR Recording, Stop HAR Recording
"""

from __future__ import annotations

import inspect
import json
import re
from datetime import timedelta
from typing import Any, Literal

import httpx2
import jmespath
from assertionengine import AssertionOperator
from robot.api import logger
from robot.api.deco import keyword, not_keyword
from robot.api.types import Secret

from ._base import BaseLibrary
from ._body import NOT_SET, Prepared, build_body
from ._client import DEFAULT_TIMEOUT, make_client, seconds, to_timeout
from ._concurrency import (
    MAX_WORKERS,
    RATE_FIELDS,
    Throttle,
    check_rate,
    collect,
    rate_limit,
    run_together,
    summarize,
)
from ._diagnostics import (
    TraceSetting,
    apply_trace,
    curl_command,
    format_request,
    log_reproduction,
    request_of,
)
from ._har import HarRecorder
from ._match import MODES, compare_json, describe
from ._oauth import OAuth2Auth, OAuth2Settings
from ._openapi import OpenAPISpec, SpecError, load_document
from ._openapi import describe as describe_contract
from ._pages import STYLES, walk
from ._polling import WHAT, evaluate, needs_path, wait_until
from ._reading import COOKIE_FIELDS, redirect_chain, save_body, set_cookies
from ._redaction import library_switch, mask_names, safe_url, set_unmasked, unmasking
from ._request import Call, as_auth, check_retries, check_url, send
from ._response import check, elapsed_ms, format_response, response_json, validate_json_schema
from ._retry import RetryPolicy
from ._secrets import resolve_secret, reveal
from ._signing import ALGORITHMS, ENCODINGS, HmacAuth, SigV4Auth, check_template
from ._status import StatusSpec
from ._xml import FAULT_FIELDS, parse_xml, select, soap_fault

_BASE_URL = re.compile(r"https?://\S", re.IGNORECASE)


def _check_client_arguments(client, base_url, headers) -> None:
    """Fail at client creation, not at the first request, when an argument cannot work."""
    if not isinstance(client, str) or not client.strip():
        raise ValueError("Create HTTP Client needs a name, such as 'api'.")
    if not isinstance(base_url, str) or not _BASE_URL.match(base_url):
        raise ValueError(
            f"base_url must start with http:// or https://, got {base_url!r}. "
            "For example https://api.example.com."
        )
    if headers is not None and not isinstance(headers, dict):
        raise ValueError(f"headers must be a dictionary, got {type(headers).__name__}.")


def _search(value: Any, path: str, keyword: str) -> Any:
    """Apply a JMESPath expression, or return the value when there is none."""
    if not path:
        return value
    try:
        return jmespath.search(path, value)
    except jmespath.exceptions.JMESPathError as exc:
        raise ValueError(f"{keyword}: '{path}' is not a valid path ({exc}).") from exc


def _response(value, keyword: str) -> httpx2.Response:
    """The response a getter was given, or an error that says which value to pass instead."""
    if isinstance(value, httpx2.Response):
        return value
    hint = (
        " Pass the response itself, not ${resp.json()} or ${resp.text}."
        if isinstance(value, (dict, list, str))
        else ""
    )
    raise TypeError(
        f"{keyword} needs the response returned by GET, POST or another request keyword, "
        f"got {type(value).__name__}.{hint}"
    )


_COMMON_ARGUMENTS = """\
- `url`: A full URL, or a path such as `/users` when `client` is given.
- `params`: Query-string parameters, as a dictionary.
- `headers`: Headers for this call, added to the client's. A value may be a Robot `Secret`.
- `cookies`: Cookies for this call, as a dictionary.
- `auth`: `(username, password)` for HTTP Basic auth on this call. The password may be written `$PASSWORD` or `%PASSWORD`, or be a Robot `Secret`.
- `timeout`: Seconds or a Robot time such as `5s`, or a dictionary such as `{"connect": 2, "read": 10}`. The client's, or 30 seconds, when omitted.
- `follow_redirects`: Follow a 301, 302, 307 or 308 to its target. Off by default, so a redirect comes back as the response.
- `client`: Alias of a client made with `Create HTTP Client`. Its base URL, headers, cookies and auth apply.
- `expected_status`: Fail the call unless the status matches: a code (`200`), a class (`2xx`), a range (`200-299`), a list (`200, 404`), or `ANY` (the default) to accept every status.
- `retries`: How many more times to try after a failure. A failure is a connection error, a timeout, or a status that does not match `expected_status`. Default 0.
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second."""

_BODY_ARGUMENTS = """\
- `json`: A dict or list, sent as JSON with `Content-Type: application/json`. JSON text is checked and sent as written.
- `data`: A dictionary of form fields, sent as `application/x-www-form-urlencoded`. With `files`, they are sent as multipart fields.
- `content`: Text or bytes, sent exactly as given. Set the `Content-Type` in `headers`.
- `files`: Files to upload as `multipart/form-data`: a dictionary of field to path, `(path, content_type)` or `(filename, bytes, content_type)`. A list of `(field, file)` pairs repeats a field."""


def _verb_doc(summary: str, body: tuple[str, ...], examples: str) -> str:
    """A verb's docstring: the shared arguments, then the body arguments that verb takes."""
    wanted = tuple(f"- `{name}`" for name in body)
    arguments = [
        *_COMMON_ARGUMENTS.splitlines(),
        *(line for line in _BODY_ARGUMENTS.splitlines() if line.startswith(wanted)),
    ]
    return "\n".join(
        [
            summary,
            "",
            "**Arguments**",
            "",
            *arguments,
            "",
            "**Examples:**",
            "",
            "```robotframework",
            examples,
            "```",
        ]
    )


class HTTPX(BaseLibrary):
    """
    HTTPX library for Robot Framework, built on httpx2.

    One keyword per HTTP verb. Each returns the `httpx2.Response`, which you read with the getter
    keywords (`Get Response Status`, `Get Response JSON`, ...) or as plain attributes such as
    `${resp.status_code}`. The getters can also assert inline, as in the Browser library.

    ```robotframework
    *** Settings ***
    Library    RFHTTPX

    Suite Setup    Create HTTP Client    client=api    base_url=https://api.example.com
    ...            headers={"Authorization": "Bearer ${TOKEN}"}

    *** Test Cases ***
    Create A User
        ${resp}=    POST    url=/users    client=api    json=${{ {"name": "Alice"} }}
        Get Response Status    ${resp}    ==    201
        Get Response JSON      ${resp}    name    ==    Alice
    ```

    **Request bodies**

    POST, PUT and PATCH take one body style. DELETE takes `json` or `content`. GET, HEAD and
    OPTIONS take none: put values in `params`.

    | Argument | Sent as | Content-Type |
    | --- | --- | --- |
    | `json` | JSON | `application/json`, unless you set one |
    | `data` | form fields | `application/x-www-form-urlencoded` |
    | `files` (with or without `data`) | multipart | `multipart/form-data` with a boundary the library adds |
    | `content` | exactly the text or bytes you give | none; set it in `headers` |

    Combining styles, other than `data` with `files`, is an error that names the call.

    **Status checks and retries**

    A call accepts any status by default, so a 404 is a response you can assert on. Pass
    `expected_status=2xx` (or `200`, `200-299`, `200, 404`) to fail the call right away with the
    response body in the message. `retries` repeats a call after a connection error, a timeout, or
    a status that does not match `expected_status`, which makes polling a one-line call.

    **Redirects and timeouts**

    Redirects are not followed unless you pass `follow_redirects=${TRUE}`, so a 301 can be tested.
    When a redirect goes to another host, headers that carry a credential (`Authorization`, an API
    key, an HMAC signature, or any name added with `Mask Sensitive Names`) are not sent on to it.
    A call waits at most 30 seconds unless `timeout` says otherwise.

    **Debugging with real credentials**

    Credentials are masked in logs, cURL commands and HAR files. To see them while you debug, pass
    `unmask_secrets=${TRUE}` to `Log Request`, `Log Response`, `Get cURL Command` or
    `Start HAR Recording`. To unmask a whole run, import the library with `unmask_secrets=${TRUE}` or
    set `RFHTTPX_UNMASK_SECRETS=true`. Masking is on unless you turn it off. A keyword's own
    `unmask_secrets` always wins: `${FALSE}` keeps one call masked in an unmasked run, and `${TRUE}`
    unmasks one call in a masked run. Each use writes a warning, and on a CI runner (`CI` or
    `GITLAB_CI` set) the library switch is ignored unless `RFHTTPX_UNMASK_IN_CI=true` is also set.
    The log and any HAR file then hold real credentials: do not share them.

    For a soft assertion (record the failure, keep running instead of stopping the test), tag the
    whole test `robot:continue-on-failure` or wrap one call in `Run Keyword And Continue On Failure`.
    """

    ROBOT_LIBRARY_SCOPE = "SUITE"

    ROBOT_LISTENER_API_VERSION = 3

    #: A transport to use instead of the network. Unit tests set it; nothing else should.
    _transport: httpx2.BaseTransport | None = None

    def __init__(self, unmask_secrets: bool = False) -> None:
        enabled, message = library_switch(unmask_secrets)
        set_unmasked(enabled)
        if message:
            logger.warn(f"[Http] {message}")
        self._har: HarRecorder | None = None
        self._clients: dict[str, httpx2.Client] = {}
        self._trace: TraceSetting | None = None
        self._policy = RetryPolicy()
        self._specs: dict[str, OpenAPISpec] = {}
        self._rates: dict[str, Throttle] = {}
        self._key_headers: dict[str, set[str]] = {}
        self._cleanups: list[tuple[str, dict[str, Any]]] = []
        self._test = ""
        self.ROBOT_LIBRARY_LISTENER = self

    # ── HAR ───────────────────────────────────────────────────────────────────

    @keyword("Start HAR Recording", tags=["group:Recording"])
    def start_har_recording(
        self,
        filename: str = "",
        include_bodies: bool = False,
        max_body_bytes: int = 65536,
        unmask_secrets: bool | None = None,
    ) -> str:
        """Record RFHTTPX requests to a unique HAR 1.2 file under Robot's output directory.

        Headers and query credentials are masked. Bodies are excluded by default; opt-in
        capture supports bounded JSON and form bodies only, and uploads are never read.
        Every request is saved as it happens, redirect hops and retries included, with real
        connect, TLS, send, wait and receive timings from the connection. Paths are scoped to an
        execution, suite, test and attempt, so Robot retries keep earlier attempts. Returns the
        absolute path.

        **Arguments**

        - `filename`: Relative ``.har`` path inside this test's output directory; empty
          (default) uses ``api.har``. Absolute paths and ``..`` are rejected.
        - `include_bodies`: Also capture JSON and form request/response bodies; off by default.
        - `max_body_bytes`: Largest body to capture, in bytes, from 1 to 1048576 (default 65536).
        - `unmask_secrets`: `${TRUE}` writes real credentials into this HAR file and `${FALSE}`
          masks them, whatever the library-wide setting is. Left out, the file follows the library
          setting, which is off unless you turned it on. An unmasked file holds secrets: do not
          share it.

        **Examples:**

        ```robotframework
        ${har}=    Start HAR Recording    filename=checkout.har    include_bodies=${TRUE}
        ```
        """
        if self._har is not None:
            raise RuntimeError("Stop the active HAR recording before starting another.")
        self._har = HarRecorder(filename, include_bodies, max_body_bytes, unmask_secrets)
        if unmask_secrets:
            logger.warn("[Http] This HAR recording is NOT masked: it holds real credentials.")
        self._har.announce()
        logger.info(f"[HAR] Recording started: {self._har.path}")
        return str(self._har.path)

    @keyword("Stop HAR Recording", tags=["group:Recording"])
    def stop_har_recording(self) -> str:
        """Finish recording and return the HAR path. Existing recordings are retained.

        **Examples:**

        ```robotframework
        ${har}=    Stop HAR Recording
        ```
        """
        if self._har is None:
            raise RuntimeError("No HAR recording is active.")
        recorder, self._har = self._har, None
        recorder.save()
        count = len(recorder.data["log"]["entries"])
        logger.info(f"[HAR] Recording saved: {recorder.path} ({count} requests)")
        return str(recorder.path)

    def _on_request(self, request: httpx2.Request) -> None:
        if self._har is not None:
            self._har.request_started(request)

    def _on_response(self, response: httpx2.Response) -> None:
        if self._har is not None:
            self._har.response_received(response)

    # ══════════════════════════════════════════════════════════════════════════
    # SESSION MANAGEMENT
    # ══════════════════════════════════════════════════════════════════════════

    @keyword("Create HTTP Client", tags=["group:Client Management"])
    def create_http_client(
        self,
        client: str,
        base_url: str,
        headers: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        verify: bool | str = True,
        cert: str | tuple[str, str] | None = None,
        timeout: timedelta | dict | None = None,
        proxy: str | None = None,
        follow_redirects: bool = False,
        http2: bool = False,
    ) -> None:
        """
        Create a named client reused by every call that names it with `client=`.

        A client is an `httpx2.Client`: a connection pool, a cookie jar and the defaults every call
        inherits. It is what RequestsLibrary calls a session. The name is what later calls pass as `client=`.

        Cookies and default headers persist across calls, and the connection is reused, so set
        `Authorization` once in Suite Setup rather than on every request. To change headers or the
        timeout later, use `Set Client Headers`, `Remove Client Header` and `Set Client Timeout`.

        | Setting | Default |
        | --- | --- |
        | `timeout` | 30 seconds |
        | `follow_redirects` | off: a `3xx` is returned as it is |
        | `http2` | off |
        | `verify` | on, against the system trust store |
        | `proxy` | from `HTTP_PROXY`, `HTTPS_PROXY` and `NO_PROXY` |

        **Arguments**

        - `client`: Short name for this client (e.g. `api`).
        - `base_url`: Root URL prepended to every relative path.
        - `headers`: Default headers sent on every request. A value may be a Robot `Secret`.
        - `auth`: `(username, password)` for HTTP Basic auth. The password may be written `$PASSWORD` or `%PASSWORD`, or be a Robot `Secret`; see `Set Basic Auth`.
        - `verify`: `True` verifies against the system trust store (the default), `False` turns verification off, and a path uses that CA bundle.
        - `cert`: Client certificate: a PEM path, or a `(certificate, key)` pair.
        - `timeout`: Default for the client, in seconds, a Robot time such as `60s`, or a dictionary such as `{"connect": 2, "read": 60}`. 30 seconds when omitted.
        - `proxy`: Proxy URL, e.g. `http://proxy:8080`. The `HTTP_PROXY`, `HTTPS_PROXY` and `NO_PROXY` variables apply when this is omitted.
        - `follow_redirects`: Follow redirects on every call of this client. Off by default.
        - `http2`: Use HTTP/2 where the server offers it.

        **Examples:**

        ```robotframework
        Create HTTP Client    client=api    base_url=https://api.example.com
        Create HTTP Client    client=api    base_url=${BASE_URL}
        ...    headers={"Authorization": "Bearer ${TOKEN}"}
        Create HTTP Client    client=api    base_url=${BASE_URL}
        ...    auth=('user','pass')    timeout=60s    verify=${FALSE}
        Create HTTP Client    client=api    base_url=${BASE_URL}    verify=/etc/ssl/company-ca.pem
        ```
        """
        _check_client_arguments(client, base_url, headers)
        if client in self._clients:
            logger.warn(f"[Http] Client '{client}' already existed and was replaced.")
            # Its cleanups belong to the old client (host, auth): run them before it goes.
            problem = self._run_cleanups(
                lambda owner, item: item.get("client") == client, "Create HTTP Client"
            )
            if problem:
                logger.warn(problem)
            self._clients[client].close()
            self._rates.pop(client, None)
            self._key_headers.pop(client, None)
        conn = make_client(
            base_url=base_url.rstrip("/"),
            headers=reveal(headers),
            auth=as_auth(auth),
            verify=verify,
            cert=cert,
            proxy=proxy,
            http2=http2,
            follow_redirects=follow_redirects,
            timeout=to_timeout(timeout, DEFAULT_TIMEOUT),
            on_request=self._on_request,
            on_response=self._on_response,
            transport=self._transport,
        )
        self._clients[client] = conn
        logger.info(f"[Http] Client '{client}' created → {conn.base_url}")

    @keyword("Close HTTP Client", tags=["group:Client Management"])
    def close_http_client(self, client: str) -> None:
        """
        Close a single named client and forget its name.

        Cleanups registered with `Add Cleanup` for this client run first, while it is still open.

        **Arguments**

        - `client`: Name of the client to close.

        **Examples:**

        ```robotframework
        Close HTTP Client    client=api
        ```
        """
        self._rates.pop(client, None)
        self._key_headers.pop(client, None)
        problem = self._run_cleanups(
            lambda owner, item: item.get("client") == client, "Close HTTP Client"
        )
        conn = self._clients.pop(client, None)
        if conn:
            try:
                conn.close()
                logger.info(f"[Http] Client '{client}' closed.")
            except Exception as exc:  # noqa: BLE001 - reported with any cleanup failure below
                closing = f"Close HTTP Client: client '{client}' did not close: {exc}"
                problem = f"{problem}\n{closing}" if problem else closing
        else:
            logger.warn(f"[Http] Client '{client}' not found; nothing to close.")
        if problem:
            raise AssertionError(problem)

    @keyword("Close All HTTP Clients", tags=["group:Client Management"])
    def close_all_http_clients(self) -> None:
        """
        Close every client. Call in Suite Teardown.

        Pending cleanups from `Add Cleanup` run first, while the clients are still open.

        **Examples:**

        ```robotframework
        Suite Teardown    Close All HTTP Clients
        ```
        """
        problems = []
        if problem := self._run_cleanups(lambda owner, item: True, "Close All HTTP Clients"):
            problems.append(problem)
        for client, conn in list(self._clients.items()):
            try:
                conn.close()
                logger.info(f"[Http] Client '{client}' closed.")
            except Exception as exc:  # noqa: BLE001 - one bad client must not leave the rest open
                problems.append(f"Close All HTTP Clients: client '{client}' did not close: {exc}")
        self._clients.clear()
        self._rates.clear()
        self._key_headers.clear()
        if problems:
            raise AssertionError("\n".join(problems))

    @keyword("Set Client Headers", tags=["group:Client Management"])
    def set_client_headers(self, client: str, headers: dict) -> None:
        """
        Add or replace default headers on an existing client, without creating it again.

        Every later call of the client sends them. A header with the same name (any letter case)
        is replaced; the others stay. A value may be a Robot `Secret`. A call's own `headers=` still
        wins for that call. To change auth, use the `Set ... Auth` keywords instead.

        **Arguments**

        - `client`: Name of the client.
        - `headers`: Dictionary of headers to add or replace.

        **Examples:**

        ```robotframework
        Set Client Headers    client=api    headers={"X-Tenant": "acme", "Accept-Language": "fr-CA"}
        Set Client Headers    client=api    headers={"X-Env": "staging"}
        ```
        """
        conn = self._get_client(client)
        if not isinstance(headers, dict) or not headers:
            raise ValueError("Set Client Headers: headers must be a non-empty dictionary.")
        for name, value in reveal(headers).items():
            conn.headers[str(name)] = str(value)
        logger.info(f"[Http] Headers set on client '{client}': {', '.join(map(str, headers))}.")

    @keyword("Remove Client Header", tags=["group:Client Management"])
    def remove_client_header(self, client: str, header: str) -> None:
        """
        Remove one default header from an existing client. A header that is not there is ignored.

        **Arguments**

        - `client`: Name of the client.
        - `header`: Header name, in any letter case.

        **Examples:**

        ```robotframework
        Remove Client Header    client=api    header=X-Tenant
        ```
        """
        conn = self._get_client(client)
        conn.headers.pop(header, None)
        if keys := self._key_headers.get(client):
            keys.discard(header)
        logger.info(f"[Http] Header '{header}' removed from client '{client}'.")

    @keyword("Set Client Timeout", tags=["group:Client Management"])
    def set_client_timeout(self, client: str, timeout: timedelta | dict) -> None:
        """
        Change the default timeout of an existing client, without creating it again.

        Later calls use it unless they pass their own `timeout=`. A call already running keeps the
        one it started with.

        **Arguments**

        - `client`: Name of the client.
        - `timeout`: Seconds, a Robot time such as `60s`, or a dictionary such as `{"connect": 2, "read": 60}`.

        **Examples:**

        ```robotframework
        Set Client Timeout    client=api    timeout=2 minutes
        Set Client Timeout    client=api    timeout={"connect": 2, "read": 120}
        ```
        """
        if timeout is None:
            raise ValueError("Set Client Timeout: give a timeout, such as 60s.")
        self._get_client(client).timeout = to_timeout(timeout, DEFAULT_TIMEOUT)
        logger.info(f"[Http] Timeout of client '{client}' changed.")

    # ══════════════════════════════════════════════════════════════════════════
    # SESSION AUTH
    # ══════════════════════════════════════════════════════════════════════════

    @keyword("Set Bearer Token", tags=["group:Client Authentication"])
    def set_bearer_token(self, client: str, token: Secret | str) -> None:
        """
        Set an `Authorization: Bearer <token>` header on an existing client.

        **Arguments**

        - `client`: Name of the client.
        - `token`: Bearer token (no prefix needed). Write it as `$TOKEN` (no braces) so the log shows the name and not the value. `%TOKEN` reads an environment variable. A Robot `Secret` also works, and plain text such as `${TOKEN}` works but is logged.

        **Examples:**

        ```robotframework
        ${resp}=    POST    url=/login    client=auth    json=${{ {"user": "alice", "pass": "s3cr3t"} }}
        ${token}=   Get Response JSON    response=${resp}    path=access_token
        Set Bearer Token    client=api    token=$token
        ```
        """
        conn = self._get_client(client)
        conn.headers["Authorization"] = f"Bearer {resolve_secret(token)}"
        logger.info(f"[Http] Bearer token set on client '{client}'.")

    @keyword("Set Basic Auth", tags=["group:Client Authentication"])
    def set_basic_auth(self, client: str, username: str, password: Secret | str) -> None:
        """
        Set HTTP Basic authentication on an existing client.

        **Arguments**

        - `client`: Name of the client.
        - `username`: Username.
        - `password`: Password. Write it as `$PASSWORD` (no braces) so the log shows the name and not the value. `%PASSWORD` reads an environment variable.

        **Examples:**

        ```robotframework
        Set Basic Auth    client=api    username=admin    password=$PASSWORD
        ```
        """
        conn = self._get_client(client)
        conn.auth = httpx2.BasicAuth(username, str(resolve_secret(password)))
        logger.info(f"[Http] Basic auth set on client '{client}'.")

    @keyword("Set API Key", tags=["group:Client Authentication"])
    def set_api_key(self, client: str, api_key: Secret | str, header: str = "X-API-Key") -> None:
        """
        Set an API key header on an existing client.

        **Arguments**

        - `client`: Name of the client.
        - `api_key`: API key value. Write it as `$API_KEY` (no braces) so the log shows the name and not the value. `%API_KEY` reads an environment variable.
        - `header`: Header name (default `X-API-Key`).

        **Examples:**

        ```robotframework
        Set API Key    client=api    api_key=$API_KEY
        Set API Key    client=api    api_key=$API_KEY    header=Authorization
        ```
        """
        self._get_client(client).headers[header] = str(resolve_secret(api_key))
        self._key_headers.setdefault(client, set()).add(header)
        mask_names([header])  # a key under any header name must never reach a log or a HAR
        logger.info(f"[Http] API key set on client '{client}' via '{header}'.")

    @keyword("Set OAuth2 Auth", tags=["group:Client Authentication"])
    def set_oauth2_auth(
        self,
        client: str,
        token_url: str,
        client_id: str,
        client_secret: Secret | str | None = None,
        grant_type: Literal[
            "client_credentials", "password", "refresh_token"
        ] = "client_credentials",
        username: str | None = None,
        password: Secret | str | None = None,
        refresh_token: Secret | str | None = None,
        scope: str | None = None,
        audience: str | None = None,
        client_auth: Literal["basic", "body"] = "basic",
        extra: dict | None = None,
    ) -> None:
        """
        Authenticate every call of a client with an OAuth 2.0 access token.

        The token is fetched with the first call that needs it, kept, and renewed shortly before it
        ends. A call the server answers with 401 gets a new token and is sent once more. Nothing is
        fetched when you call this keyword. The token requests are sent by the client, so its TLS,
        proxy and timeout apply, and they appear in the log and in a HAR file with the credentials
        masked.

        **Arguments**

        - `client`: Name of the client.
        - `token_url`: The token endpoint. A path such as `/oauth/token` is joined to the client's base URL.
        - `client_id`: The client id.
        - `client_secret`: The client secret. Write it as `$SECRET` (no braces) so the log shows the name and not the value. `%SECRET` reads an environment variable. Needed for `client_credentials`; optional for the other grants, which then send only the `client_id`.
        - `grant_type`: `client_credentials` (default), `password` or `refresh_token`.
        - `username`, `password`: The user, for `grant_type=password`.
        - `refresh_token`: The refresh token, for `grant_type=refresh_token`. When the server issues a new one, it is used from then on.
        - `scope`: Space-separated scopes to ask for.
        - `audience`: Sent as `audience`, for servers that need it (Auth0 and others).
        - `client_auth`: How the client proves itself: `basic` (an `Authorization: Basic` header, default) or `body` (`client_id` and `client_secret` in the form).
        - `extra`: Other form fields for the token request, as a dictionary, such as `{"resource": "https://api"}`.

        With the `password` grant, a renewal uses the refresh token the server issued, and signs in
        again with the password if that fails. A call that gives its own `auth=` replaces this.
        `Clear Client Auth` removes it.

        **Examples:**

        ```robotframework
        Create HTTP Client    client=api    base_url=https://api.example.com
        Set OAuth2 Auth    client=api    token_url=https://login.example.com/oauth/token    client_id=my-client    client_secret=$CLIENT_SECRET    scope=orders:read
        ${resp}=    GET    url=/orders    client=api    expected_status=200

        Set OAuth2 Auth    client=api    token_url=/oauth/token    client_id=web    grant_type=password    username=ann    password=$PASSWORD
        ```
        """
        where = "Set OAuth2 Auth"
        conn = self._get_client(client)
        url = conn.base_url.join(str(token_url).strip())  # a full URL stays as it is
        settings = OAuth2Settings(
            token_url=str(url),
            grant_type=grant_type,
            client_id=client_id,
            client_secret=_text(resolve_secret(client_secret)),
            username=username,
            password=_text(resolve_secret(password)),
            refresh_token=_text(resolve_secret(refresh_token)),
            scope=scope or None,
            audience=audience or None,
            client_auth=client_auth,
            extra={str(k): str(reveal(v)) for k, v in (extra or {}).items()},
        )
        settings.validate(where)
        conn.auth = OAuth2Auth(settings)
        logger.info(
            f"[Http] OAuth2 ({grant_type}) set on client '{client}'; a token is fetched on first use."
        )

    def _oauth(self, client: str, keyword_name: str) -> tuple[httpx2.Client, OAuth2Auth]:
        conn = self._get_client(client)
        if not isinstance(conn.auth, OAuth2Auth):
            raise ValueError(
                f"{keyword_name}: client '{client}' does not use OAuth2. Call Set OAuth2 Auth first."
            )
        return conn, conn.auth

    @keyword("Get OAuth2 Token", tags=["group:Client Authentication"])
    def get_oauth2_token(self, client: str) -> Secret:
        """
        Return the client's current access token as a Robot `Secret`, getting one first if needed.

        Use it to inspect the token, for example to decode a JWT and check its claims. The value
        stays masked in the log; read it with `${token.value}`.

        **Arguments**

        - `client`: Name of the client that uses `Set OAuth2 Auth`.

        **Examples:**

        ```robotframework
        ${token}=    Get OAuth2 Token    client=api
        ${claims}=    Evaluate    jwt.decode($token.value, options={"verify_signature": False})    modules=jwt
        ```
        """
        conn, auth = self._oauth(client, "Get OAuth2 Token")
        return Secret(auth.fetch(conn))

    @keyword("Refresh OAuth2 Token", tags=["group:Client Authentication"])
    def refresh_oauth2_token(self, client: str) -> None:
        """
        Throw away the client's access token and get a new one now.

        Normally this is not needed, because a token is renewed before it ends and after a 401.
        Use it to test what the service does after a token is replaced.

        **Arguments**

        - `client`: Name of the client that uses `Set OAuth2 Auth`.

        **Examples:**

        ```robotframework
        Refresh OAuth2 Token    client=api
        ```
        """
        conn, auth = self._oauth(client, "Refresh OAuth2 Token")
        auth.fetch(conn, renew=True)
        logger.info(f"[Http] OAuth2 token on client '{client}' replaced.")

    @keyword("Set AWS SigV4 Auth", tags=["group:Client Authentication"])
    def set_aws_sigv4_auth(
        self,
        client: str,
        access_key: str,
        secret_key: Secret | str,
        region: str,
        service: str,
        session_token: Secret | str | None = None,
    ) -> None:
        """
        Sign every call of a client with AWS Signature Version 4.

        Use it for API Gateway, S3, OpenSearch and any service that checks an AWS signature. Each
        call gets `x-amz-date` and `Authorization` headers (and `x-amz-security-token` with a
        session token). A file upload is read into memory so that it can be signed.

        **Arguments**

        - `client`: Name of the client.
        - `access_key`: The access key id.
        - `secret_key`: The secret key. Write it as `$AWS_SECRET` (no braces) so the log shows the name and not the value, or `%AWS_SECRET` for an environment variable.
        - `region`: The region the service is in, such as `us-east-1`.
        - `service`: The signing name of the service: `execute-api` for API Gateway, `s3`, `es` and so on.
        - `session_token`: The temporary-credentials token, if you have one.

        **Examples:**

        ```robotframework
        Create HTTP Client    client=gw    base_url=https://abc123.execute-api.eu-west-1.amazonaws.com/prod
        Set AWS SigV4 Auth    client=gw    access_key=${ACCESS_KEY}    secret_key=$AWS_SECRET    region=eu-west-1    service=execute-api
        GET    url=/items    client=gw    expected_status=200
        ```
        """
        conn = self._get_client(client)
        for name, value in (("access_key", access_key), ("region", region), ("service", service)):
            if not str(value).strip():
                raise ValueError(f"Set AWS SigV4 Auth: {name} is required.")
        conn.auth = SigV4Auth(
            str(access_key),
            str(resolve_secret(secret_key)),
            region,
            service,
            _text(resolve_secret(session_token)),
        )
        logger.info(f"[Http] AWS SigV4 ({service}, {region}) set on client '{client}'.")

    @keyword("Set HMAC Signing", tags=["group:Client Authentication"])
    def set_hmac_signing(
        self,
        client: str,
        secret: Secret | str,
        header: str = "X-Signature",
        algorithm: Literal["sha1", "sha256", "sha384", "sha512"] = "sha256",
        message: str = "{body}",
        encoding: Literal["hex", "base64", "base64url"] = "hex",
        header_format: str = "{signature}",
        timestamp_header: str | None = None,
        nonce_header: str | None = None,
    ) -> None:
        """
        Sign every call of a client with an HMAC, and put the signature in a header.

        Many APIs and webhooks check a signature of the request that you compute from a shared
        secret. Say what is signed with `message`, and how the header looks with `header_format`.

        The `message` can use `{method}`, `{path}`, `{query}`, `{url}` (the path with its query),
        `{host}`, `{body}`, `{timestamp}` (Unix seconds) and `{nonce}` (random). The `header_format`
        can use `{signature}`, `{timestamp}` and `{nonce}`. The timestamp and nonce of one call are
        the same wherever they appear. A file upload is read into memory so that it can be signed.

        **Arguments**

        - `client`: Name of the client.
        - `secret`: The shared secret. Write it as `$SECRET` (no braces) so the log shows the name and not the value.
        - `header`: Header that carries the signature. Default `X-Signature`.
        - `algorithm`: `sha1`, `sha256` (default), `sha384` or `sha512`.
        - `message`: What is signed, as a template. Default `{body}`. Robot turns `\n` into a new line.
        - `encoding`: `hex` (default), `base64` or `base64url`.
        - `header_format`: The header value. Default `{signature}`.
        - `timestamp_header`: Also send the timestamp in this header.
        - `nonce_header`: Also send the nonce in this header.

        **Examples:**

        ```robotframework
        Set HMAC Signing    client=api    secret=$WEBHOOK_SECRET
        Set HMAC Signing    client=api    secret=$SECRET    header=X-Hub-Signature-256    header_format=sha256={signature}
        Set HMAC Signing    client=api    secret=$SECRET    message={method}\\n{path}\\n{timestamp}\\n{body}
        ...    timestamp_header=X-Timestamp    encoding=base64
        ```
        """
        where = "Set HMAC Signing"
        conn = self._get_client(client)
        if algorithm not in ALGORITHMS:
            raise ValueError(
                f"{where}: algorithm must be one of {', '.join(ALGORITHMS)}, got {algorithm!r}."
            )
        if encoding not in ENCODINGS:
            raise ValueError(
                f"{where}: encoding must be one of {', '.join(ENCODINGS)}, got {encoding!r}."
            )
        if not header.strip():
            raise ValueError(f"{where}: header is required.")
        check_template(where, "message", message)
        check_template(where, "header_format", header_format, {"signature", "timestamp", "nonce"})
        conn.auth = HmacAuth(
            str(resolve_secret(secret)),
            header=header,
            algorithm=algorithm,
            message=message,
            encoding=encoding,
            header_format=header_format,
            timestamp_header=timestamp_header or None,
            nonce_header=nonce_header or None,
        )
        mask_names([header])  # the signature is a credential: masked, and not sent to another host
        logger.info(f"[Http] HMAC {algorithm} signing set on client '{client}' in '{header}'.")

    @keyword("Clear Client Auth", tags=["group:Client Authentication"])
    def clear_client_auth(self, client: str) -> None:
        """
        Remove all auth credentials (Basic, Bearer, API key, OAuth2, SigV4 and HMAC signing) from an existing client.

        **Arguments**

        - `client`: Name of the client.

        **Examples:**

        ```robotframework
        Clear Client Auth    client=api
        ```
        """
        conn = self._get_client(client)
        conn.auth = None  # type: ignore[assignment]  # httpx2 accepts None to clear it
        conn.headers.pop("Authorization", None)
        for header in self._key_headers.pop(client, set()):
            conn.headers.pop(header, None)
        logger.info(f"[Http] Auth cleared from client '{client}'.")

    # ══════════════════════════════════════════════════════════════════════════
    # INTERNAL
    # ══════════════════════════════════════════════════════════════════════════

    def _get_client(self, client: str) -> httpx2.Client:
        if client not in self._clients:
            raise RuntimeError(
                f"No client named '{client}'.\n"
                f"Available: {list(self._clients.keys()) or 'none'}\n"
                f"Call 'Create HTTP Client' first."
            )
        return self._clients[client]

    def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict | None,
        headers: dict | None,
        cookies: dict | None,
        auth: Any,
        timeout: Any,
        follow_redirects: bool | None,
        client: str | None,
        expected_status: Any,
        retries: int,
        retry_interval: Any,
        json: Any = NOT_SET,
        data: Any = None,
        content: Any = None,
        files: Any = None,
    ) -> httpx2.Response:
        where = f"[Http] {method} {safe_url(url)}"
        interval = check_retries(where, retries, retry_interval)
        spec = StatusSpec(expected_status)
        revealed, trace = apply_trace(reveal(headers), self._trace)

        def prepare() -> Prepared:
            return build_body(
                method, where, json=json, data=data, content=content, files=files, headers=revealed
            )

        prepare().close()  # reject a bad body before anything is sent or retried
        call = Call(
            method,
            url,
            prepare,
            params=params,
            headers=revealed,
            cookies=reveal(cookies),
            auth=auth,
            timeout=timeout,
            follow_redirects=follow_redirects,
            expected=spec,
            retries=retries,
            retry_interval=interval,
            trace=trace,
            policy=self._policy,
        )
        if client:
            named = self._get_client(client)
            check_url(named, url, method)
            pace = self._rates.get(client)
            if pace is not None:
                pace.wait()
            return send(named, call, lambda: self._har)
        with make_client(
            on_request=self._on_request,
            on_response=self._on_response,
            transport=self._transport,
        ) as once:
            check_url(once, url, method)
            return send(once, call, lambda: self._har)

    # ══════════════════════════════════════════════════════════════════════════
    # HTTP VERBS
    # ══════════════════════════════════════════════════════════════════════════

    @keyword("GET", tags=["group:HTTP Requests"])
    def http_get(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        retries: int = 0,
        retry_interval: timedelta = timedelta(seconds=1),
    ) -> httpx2.Response:
        return self._request("GET", url, **_pick(locals()))

    @keyword("POST", tags=["group:HTTP Requests"])
    def http_post(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        retries: int = 0,
        retry_interval: timedelta = timedelta(seconds=1),
        json: Any = NOT_SET,
        data: dict | None = None,
        content: str | bytes | None = None,
        files: dict | list | None = None,
    ) -> httpx2.Response:
        return self._request("POST", url, **_pick(locals()))

    @keyword("PUT", tags=["group:HTTP Requests"])
    def http_put(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        retries: int = 0,
        retry_interval: timedelta = timedelta(seconds=1),
        json: Any = NOT_SET,
        data: dict | None = None,
        content: str | bytes | None = None,
        files: dict | list | None = None,
    ) -> httpx2.Response:
        return self._request("PUT", url, **_pick(locals()))

    @keyword("PATCH", tags=["group:HTTP Requests"])
    def http_patch(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        retries: int = 0,
        retry_interval: timedelta = timedelta(seconds=1),
        json: Any = NOT_SET,
        data: dict | None = None,
        content: str | bytes | None = None,
        files: dict | list | None = None,
    ) -> httpx2.Response:
        return self._request("PATCH", url, **_pick(locals()))

    @keyword("DELETE", tags=["group:HTTP Requests"])
    def http_delete(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        retries: int = 0,
        retry_interval: timedelta = timedelta(seconds=1),
        json: Any = NOT_SET,
        content: str | bytes | None = None,
    ) -> httpx2.Response:
        return self._request("DELETE", url, **_pick(locals()))

    @keyword("HEAD", tags=["group:HTTP Requests"])
    def http_head(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        retries: int = 0,
        retry_interval: timedelta = timedelta(seconds=1),
    ) -> httpx2.Response:
        return self._request("HEAD", url, **_pick(locals()))

    @keyword("OPTIONS", tags=["group:HTTP Requests"])
    def http_options(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        retries: int = 0,
        retry_interval: timedelta = timedelta(seconds=1),
    ) -> httpx2.Response:
        return self._request("OPTIONS", url, **_pick(locals()))

    # ══════════════════════════════════════════════════════════════════════════
    # GETTERS: return a value, and assert on it when an operator is given
    # ══════════════════════════════════════════════════════════════════════════

    @keyword("Get Response Status", tags=["group:Getters"])
    def get_response_status(
        self,
        response: httpx2.Response,
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> int:
        """
        Return the HTTP status code as an integer, and assert on it when an operator is given.

        The status is also reachable directly as `${resp.status_code}`.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `assertion_operator`: Comparison to make, such as `==`, `<`, `>=` or `validate`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Status    ${resp}    ==    200
        Get Response Status    ${resp}    <    300
        ${code}=    Get Response Status    response=${resp}
        ```
        """
        response = _response(response, "Get Response Status")
        return check(
            response.status_code,
            assertion_operator,
            assertion_expected,
            "Response status",
            message,
            response,
        )

    @keyword("Get Response Header", tags=["group:Getters"])
    def get_response_header(
        self,
        response: httpx2.Response,
        header: str,
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> str | None:
        """
        Return the value of a named response header, or `None` if absent, and assert on it when an operator is given.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `header`: Header name (case-insensitive).
        - `assertion_operator`: Comparison to make, such as `==`, `contains` or `starts`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Header    ${resp}    Content-Type    contains    application/json
        ${location}=    Get Response Header    response=${resp}    header=Location
        ```
        """
        response = _response(response, "Get Response Header")
        return check(
            response.headers.get(header),
            assertion_operator,
            assertion_expected,
            f"Response header {header}",
            message,
            response,
        )

    @keyword("Get Response Cookie", tags=["group:Getters"])
    def get_response_cookie(
        self,
        response: httpx2.Response,
        name: str,
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> str | None:
        """
        Return the value of a named cookie, or `None` if absent, and assert on it when an operator is given.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `name`: Cookie name.
        - `assertion_operator`: Comparison to make, such as `==` or `starts`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Cookie    ${resp}    session    starts    eyJ
        ${theme}=    Get Response Cookie    response=${resp}    name=theme
        ```
        """
        response = _response(response, "Get Response Cookie")
        return check(
            response.cookies.get(name),
            assertion_operator,
            assertion_expected,
            f"Response cookie {name}",
            message,
            response,
        )

    @keyword("Get Response Time", tags=["group:Getters"])
    def get_response_time(
        self,
        response: httpx2.Response,
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> float:
        """
        Return the response time in milliseconds, and assert on it when an operator is given.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `assertion_operator`: Comparison to make, such as `<` or `<=`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with, in milliseconds.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Time    ${resp}    <=    500
        ${ms}=    Get Response Time    response=${resp}
        ```
        """
        response = _response(response, "Get Response Time")
        elapsed = elapsed_ms(response)
        return check(
            elapsed, assertion_operator, assertion_expected, "Response time (ms)", message, response
        )

    @keyword("Get Response Body", tags=["group:Getters"])
    def get_response_body(
        self,
        response: httpx2.Response,
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> str:
        """
        Return the response body as text, and assert on it when an operator is given.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `assertion_operator`: Comparison to make, such as `==`, `contains` or `matches`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Body    ${resp}    contains    Order accepted
        ${html}=    Get Response Body    response=${resp}
        ```
        """
        response = _response(response, "Get Response Body")
        return check(
            response.text,
            assertion_operator,
            assertion_expected,
            "Response body",
            message,
            response,
        )

    @keyword("Get Response JSON", tags=["group:Getters"])
    def get_response_json(
        self,
        response: httpx2.Response,
        path: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> Any:
        """
        Return the response body parsed as JSON, or one value from it, and assert on it when an operator is given.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `path`: A JMESPath expression such as `items[0].id` or `users[?role == 'admin']`, the same as `Query JSON`. Empty returns the whole body.
        - `assertion_operator`: Comparison to make, such as `==`, `>` or `contains`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with. Text is converted to the type of the value found, so `3` matches the number 3.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response JSON    ${resp}    name    ==    Alice
        Get Response JSON    ${resp}    items[0].id    >    0
        ${body}=    Get Response JSON    response=${resp}
        ```
        """
        response = _response(response, "Get Response JSON")
        body = response_json(response)
        value = body
        if path:
            try:
                value = jmespath.search(path, body)
            except jmespath.exceptions.JMESPathError as exc:
                raise ValueError(
                    f"Get Response JSON: '{path}' is not a valid path ({exc})."
                ) from exc
        label = f"Response JSON {path}" if path else "Response JSON"
        return check(value, assertion_operator, assertion_expected, label, message, response)

    @keyword("Get Response XML", tags=["group:Getters"])
    def get_response_xml(
        self,
        response: httpx2.Response,
        path: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
        namespaces: dict[str, str] | None = None,
        as_list: bool = False,
    ) -> Any:
        """
        Return one value from an XML or SOAP response body, and assert on it when an operator is given.

        `path` follows XPath as far as it goes: `Body/GetUserResponse/Name`, `//Name`,
        `line[@sku='A1']`, `line[2]`. End it with `/@name` to read an attribute. A path starts at
        the root element, so `Body/...` works, and so does `Envelope/Body/...` or `//Body/...`. **Namespace prefixes are
        ignored**: write `Body`, not `soap:Body`, and the tag matches whatever prefix the service uses.
        Pass `namespaces` to match prefixes exactly instead.

        A plain element gives its text. An element with attributes or children gives a
        dictionary (`@attribute`, `#text`, child elements), the same shape `RFXML` uses. Nothing
        found gives `None`, and several matches give a list. An empty `path` gives the whole document.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `path`: The element or attribute to read. Empty returns the whole document.
        - `assertion_operator`: Comparison to make, such as `==` or `contains`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with. XML values are text, so compare numbers with `validate    float(value) > 18`.
        - `message`: Text for the failure message, replacing the default.
        - `namespaces`: Prefix-to-URI map, such as `{"s": "http://schemas.xmlsoap.org/soap/envelope/"}`. When given, paths use those prefixes and nothing is ignored.
        - `as_list`: Always return a list, so one match and many matches look alike. Use it to count: `validate    len(value) == 2`.

        **Examples:**

        ```robotframework
        Get Response XML    ${resp}    Body/GetUserResponse/Name    ==    Alice
        Get Response XML    ${resp}    //line[@sku='A1']    ==    2
        Get Response XML    ${resp}    order/@id    ==    9
        Get Response XML    ${resp}    //line    validate    len(value) == 2    as_list=${TRUE}
        ```
        """
        response = _response(response, "Get Response XML")
        value = select(parse_xml(response), path, namespaces, as_list)
        label = f"Response XML {path}" if path else "Response XML"
        return check(value, assertion_operator, assertion_expected, label, message, response)

    @keyword("Get SOAP Fault", tags=["group:Getters"])
    def get_soap_fault(
        self,
        response: httpx2.Response,
        field: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> Any:
        """
        Return the SOAP fault in a response, or `None` when there is none, and assert on it when an operator is given.

        SOAP 1.1 (`faultcode`, `faultstring`, `detail`) and 1.2 (`Code`, `Reason`, `Detail`) both give a
        dictionary with `code`, `reason` and `detail`. Services usually send a fault with status 500, so
        check the status separately.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `field`: One of `code`, `reason` or `detail`. Empty returns the whole dictionary.
        - `assertion_operator`: Comparison to make, such as `==` or `contains`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Status    ${resp}    ==    500
        Get SOAP Fault    ${resp}    reason    contains    Invalid account
        Get SOAP Fault    ${ok}    code    ==    ${NONE}
        ```
        """
        response = _response(response, "Get SOAP Fault")
        if field and field not in FAULT_FIELDS:
            raise ValueError(
                f"Get SOAP Fault: field must be one of {', '.join(FAULT_FIELDS)}, got '{field}'."
            )
        fault = soap_fault(parse_xml(response))
        value = fault[field] if fault is not None and field else fault
        label = f"SOAP fault {field}" if field else "SOAP fault"
        return check(value, assertion_operator, assertion_expected, label, message, response)

    @keyword("Get Response Header Values", tags=["group:Getters"])
    def get_response_header_values(
        self,
        response: httpx2.Response,
        header: str,
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> list[str]:
        """
        Return every value of a header that the server sent more than once, in order.

        `Get Response Header` joins repeated headers with a comma. This keyword keeps them apart, which
        matters for `Set-Cookie`, `Link`, `Via` and `Warning`. A header that is absent gives an empty list.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `header`: Header name (case-insensitive).
        - `assertion_operator`: Comparison to make, such as `contains`, `==` or `validate`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        ${links}=    Get Response Header Values    response=${resp}    header=Link
        Get Response Header Values    ${resp}    Set-Cookie    validate    len(value) == 2
        ```
        """
        response = _response(response, "Get Response Header Values")
        return check(
            response.headers.get_list(header),
            assertion_operator,
            assertion_expected,
            f"Response header values {header}",
            message,
            response,
        )

    @keyword("Get Response Set Cookie", tags=["group:Getters"])
    def get_response_set_cookie(
        self,
        response: httpx2.Response,
        name: str,
        attribute: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> Any:
        """
        Return a cookie the server set, with its attributes, and assert on it when an operator is given.

        `Get Response Cookie` gives only the value. This keyword reads the `Set-Cookie` header itself, so
        it can check the flags a security test cares about. The cookie is a dictionary with `name`,
        `value`, `domain`, `path`, `expires` (as sent), `max_age` (a number), `secure` and `http_only`
        (true or false) and `same_site`. A cookie the server did not set gives `None`.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `name`: Cookie name.
        - `attribute`: One field to return, such as `http_only`. Empty returns the whole dictionary.
        - `assertion_operator`: Comparison to make, such as `==`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with. Text is converted to the type of the value found.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Set Cookie    ${resp}    sid    http_only    ==    ${TRUE}
        Get Response Set Cookie    ${resp}    sid    same_site    ==    Strict
        Get Response Set Cookie    ${resp}    sid    max_age    >=    3600
        ```
        """
        response = _response(response, "Get Response Set Cookie")
        if attribute and attribute not in COOKIE_FIELDS:
            raise ValueError(
                f"Get Response Set Cookie: attribute must be one of {', '.join(COOKIE_FIELDS)}, got '{attribute}'."
            )
        cookie = next((c for c in set_cookies(response) if c["name"] == name), None)
        value = cookie[attribute] if cookie is not None and attribute else cookie
        label = f"Set-Cookie {name} {attribute}" if attribute else f"Set-Cookie {name}"
        return check(value, assertion_operator, assertion_expected, label, message, response)

    @keyword("Get Response Set Cookies", tags=["group:Getters"])
    def get_response_set_cookies(
        self,
        response: httpx2.Response,
        path: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> Any:
        """
        Return every cookie the server set, as a list of dictionaries, and assert on it when an operator is given.

        Each dictionary has the fields described in `Get Response Set Cookie`. Use `path` to ask a
        question of the whole list, for example which cookies lack a flag.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `path`: A JMESPath expression over the list, such as `[?!http_only].name`. Empty returns the list.
        - `assertion_operator`: Comparison to make, such as `==` or `validate`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Response Set Cookies    ${resp}    [?!secure].name    ==    ${{ [] }}
        Get Response Set Cookies    ${resp}    [*].name    contains    sid
        ```
        """
        response = _response(response, "Get Response Set Cookies")
        value = _search(set_cookies(response), path, "Get Response Set Cookies")
        label = f"Set-Cookie {path}" if path else "Set-Cookie list"
        return check(value, assertion_operator, assertion_expected, label, message, response)

    @keyword("Get Redirect Chain", tags=["group:Getters"])
    def get_redirect_chain(
        self,
        response: httpx2.Response,
        path: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> Any:
        """
        Return the redirects that led to a response, then the response itself, and assert on them when an operator is given.

        Each step is a dictionary with `status`, `url` and `location` (the `Location` header, or `None`
        for the last step). Redirects are only followed when the call has `follow_redirects=${TRUE}`;
        without it the chain is the one response.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `path`: A JMESPath expression over the list, such as `[*].status` or `[-1].url`. Empty returns the list.
        - `assertion_operator`: Comparison to make, such as `==` or `validate`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        ${resp}=    GET    url=/old    follow_redirects=${TRUE}
        Get Redirect Chain    ${resp}    [*].status    ==    ${{ [301, 302, 200] }}
        Get Redirect Chain    ${resp}    length(@)    <=    3
        ```
        """
        response = _response(response, "Get Redirect Chain")
        value = _search(redirect_chain(response), path, "Get Redirect Chain")
        label = f"Redirect chain {path}" if path else "Redirect chain"
        return check(value, assertion_operator, assertion_expected, label, message, response)

    @keyword("Save Response Body", tags=["group:Getters"])
    def save_response_body(self, response: httpx2.Response, path: str) -> str:
        """
        Write the response body to a file, exactly as received, and return the full path.

        Use it for downloads such as a PDF, an image or an archive. Missing folders are created and
        an existing file is replaced.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `path`: File to write. A relative path is relative to the folder Robot was started in.

        **Examples:**

        ```robotframework
        ${resp}=    GET    url=/reports/42.pdf    client=api    expected_status=200
        ${file}=    Save Response Body    response=${resp}    path=${OUTPUT DIR}/report.pdf
        ```
        """
        response = _response(response, "Save Response Body")
        saved = save_body(response, path)
        logger.info(f"[Http] Saved {len(response.content)} bytes to {saved}")
        return str(saved)

    # ══════════════════════════════════════════════════════════════════════════
    # SCHEMA AND DIAGNOSTICS
    # ══════════════════════════════════════════════════════════════════════════

    @keyword("Assert JSON Schema", tags=["group:Assertions"])
    def assert_json_schema(self, response: httpx2.Response, schema: dict) -> None:
        """
        Assert that the response body conforms to a JSON Schema.

        Useful for contract testing: it catches silent shape changes even when the status code
        stays 200.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `schema`: JSON Schema dict to validate against.

        **Examples:**

        ```robotframework
        ${schema}=    Evaluate    json.loads(pathlib.Path("schemas/user.json").read_text())    modules=json, pathlib
        ${resp}=      GET    url=/users/1    client=api
        Assert JSON Schema    response=${resp}    schema=${schema}
        ```
        """
        if not isinstance(schema, dict):
            raise TypeError(
                f"Assert JSON Schema needs the schema as a dictionary, got {type(schema).__name__}. "
                "Load it first, for example with Evaluate and json.loads."
            )
        validate_json_schema(_response(response, "Assert JSON Schema"), schema)

    @keyword("Assert JSON Match", tags=["group:Assertions"])
    def assert_json_match(
        self,
        response: Any,
        expected: Any,
        path: str = "",
        mode: Literal["subset", "exact"] = "subset",
        ignore: str | list[str] | None = None,
        ignore_order: bool = False,
        tolerance: float = 0.0,
        message: str | None = None,
    ) -> Any:
        """
        Assert that the response JSON matches an expected value, and list every difference.

        The default `mode=subset` checks that everything in `expected` is present and equal, and
        lets the response carry more (extra keys, a new field added by the server). `mode=exact`
        also fails on keys the response has and `expected` does not. Arrays must have the same
        number of items unless `ignore_order=${TRUE}`, which matches items in any order (in
        `subset` mode the response may then hold extra items).

        **Arguments**

        - `response`: Response from a verb keyword, or an already parsed JSON value such as the result of `Get Response JSON`.
        - `expected`: The value to match, as a dictionary or list, or JSON text.
        - `path`: A JMESPath expression selecting the part to compare. Empty compares the whole body.
        - `mode`: `subset` (default) or `exact`.
        - `ignore`: Paths to skip, such as `id`, `items[*].createdAt` or `**.etag`. `*` stands for any one key or index and `**` for any number of steps. Give one path or a list.
        - `ignore_order`: Match array items in any order.
        - `tolerance`: Numbers within this distance count as equal, for example `0.01` for prices.
        - `message`: Text for the failure message, replacing the default.

        A string in `expected` written as `<any>`, `<string>`, `<number>`, `<integer>`, `<boolean>`,
        `<array>`, `<object>`, `<uuid>`, `<datetime>`, `<date>`, `<regex:PATTERN>` or `<missing>`
        accepts any value of that kind instead of one exact value (`<regex:...>` must match the
        whole text, and `<missing>` requires the key to be absent). Values under a key such as
        `password` or `token` are masked in the failure message.

        Returns the value that was compared.

        Common recipe: keep the default `subset`, pin the fields you care about, and use a kind
        such as `<uuid>` or `<datetime>` for generated ones (or `ignore=` to skip them).

        **Examples:**

        ```robotframework
        VAR    &{expected}    name=Alice    id=<uuid>    created=<datetime>
        Assert JSON Match    response=${resp}    expected=${expected}

        Assert JSON Match    response=${resp}    expected=${page}    mode=exact    ignore=items[*].updatedAt    ignore_order=${TRUE}
        Assert JSON Match    response=${resp}    expected=${prices}    path=items    tolerance=0.01
        ```
        """
        if mode not in MODES:
            raise ValueError(
                f"Assert JSON Match: mode must be one of {', '.join(MODES)}, got '{mode}'."
            )
        source = response if isinstance(response, httpx2.Response) else None
        value = response_json(source) if source is not None else response
        if path:
            try:
                value = jmespath.search(path, value)
            except jmespath.exceptions.JMESPathError as exc:
                raise ValueError(
                    f"Assert JSON Match: '{path}' is not a valid path ({exc})."
                ) from exc
        if isinstance(expected, str) and expected.lstrip()[:1] in ("{", "["):
            try:
                expected = json.loads(expected)
            except ValueError as exc:
                raise ValueError(f"Assert JSON Match: expected is not valid JSON ({exc}).") from exc
        patterns = [ignore] if isinstance(ignore, str) else (ignore or [])
        try:
            lines = compare_json(
                value,
                expected,
                mode=mode,
                ignore=patterns,
                ignore_order=ignore_order,
                tolerance=tolerance,
            )
        except ValueError as exc:
            raise ValueError(f"Assert JSON Match: {exc}") from exc
        if lines:
            if source is not None:
                log_reproduction(request_of(source))
            where = f"Response JSON {path}" if path else "Response JSON"
            raise AssertionError(message or describe(lines, mode, where))
        return value

    @keyword("Load OpenAPI Spec", tags=["group:Contract"])
    def load_openapi_spec(self, source: Any, name: str = "default") -> dict:
        """
        Read an OpenAPI 3.0 or 3.1 description so responses can be checked against it.

        The description can be a file (JSON or YAML), an `http(s)` URL, the text itself or a
        dictionary. References must stay inside the description (`#/components/...`); bundle a
        description that points at other files. Swagger 2.0 is not supported.

        **Arguments**

        - `source`: Path, URL, text or dictionary.
        - `name`: What to call it, for `Assert Response Matches OpenAPI`. Loading again under the same name replaces it.

        Returns a dictionary with `title`, `version`, `openapi` and `operations` (a count).

        **Examples:**

        ```robotframework
        Load OpenAPI Spec    source=${CURDIR}/openapi.yaml
        Load OpenAPI Spec    source=https://api.example.com/openapi.json    name=orders
        ```
        """
        try:
            document, origin = load_document(source)
            spec = OpenAPISpec(document, origin, name)
        except SpecError as exc:
            raise ValueError(f"Load OpenAPI Spec: {exc}") from exc
        self._specs[name] = spec
        count = len(spec.operations())
        logger.info(
            f"[Http] OpenAPI '{name}' loaded from {origin}: {spec.title} ({count} operations)"
        )
        return {
            "title": spec.title,
            "version": str((spec.doc.get("info") or {}).get("version", "")),
            "openapi": spec.version,
            "operations": count,
        }

    @keyword("Assert Response Matches OpenAPI", tags=["group:Contract"])
    def assert_response_matches_openapi(
        self,
        response: httpx2.Response,
        spec: str = "default",
        check_request: bool = True,
        message: str | None = None,
    ) -> dict:
        """
        Assert that a response, and the request that produced it, follow the OpenAPI description.

        The operation is found from the request's method and path, so nothing else is named. The check
        fails when the operation is not in the description, when the status is not one it documents,
        when a documented header is missing or invalid, when the content type is not documented, or when
        the JSON body breaks its schema. Every problem is listed, each with the path to the value.

        With `check_request` (the default) the request is checked too: required query, header and
        path parameters, their types, and the JSON body against the documented request body. A body
        the description does not document for that status is reported. Non-JSON bodies are checked for
        content type only. `format` is checked where the `jsonschema` package supports it.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `spec`: Name given to `Load OpenAPI Spec`.
        - `check_request`: Also check the request. Set `${FALSE}` to check the response alone.
        - `message`: Text for the failure message, replacing the default.

        Returns a dictionary with `method`, `path` (the template), `operation_id` and `status`.

        **Examples:**

        ```robotframework
        Load OpenAPI Spec    source=openapi.yaml
        ${resp}=    GET    url=/pets/42    client=api
        Assert Response Matches OpenAPI    response=${resp}
        ${op}=    Assert Response Matches OpenAPI    response=${resp}    spec=orders    check_request=${FALSE}
        ```
        """
        response = _response(response, "Assert Response Matches OpenAPI")
        loaded = self._specs.get(spec)
        if loaded is None:
            known = ", ".join(self._specs) or "none loaded"
            raise RuntimeError(
                f"Assert Response Matches OpenAPI: no spec named '{spec}' (loaded: {known}). "
                "Call Load OpenAPI Spec first."
            )
        try:
            info, problems = loaded.check(response, check_request=check_request)
        except SpecError as exc:
            raise ValueError(f"Assert Response Matches OpenAPI: {exc}") from exc
        except AssertionError as exc:
            log_reproduction(request_of(response))
            raise AssertionError(message or str(exc)) from None
        if problems:
            log_reproduction(request_of(response))
            raise AssertionError(message or describe_contract(problems, info))
        return info

    @keyword("Get OpenAPI Operations", tags=["group:Contract"])
    def get_openapi_operations(self, spec: str = "default", tag: str | None = None) -> list[dict]:
        """
        List the operations in a loaded description, to drive a test for each one.

        Each item has `method`, `path`, `operation_id`, `summary`, `tags`, `deprecated` and
        `statuses` (the documented status codes).

        **Arguments**

        - `spec`: Name given to `Load OpenAPI Spec`.
        - `tag`: Only operations with this tag.

        **Examples:**

        ```robotframework
        ${ops}=    Get OpenAPI Operations    tag=pets
        FOR    ${op}    IN    @{ops}
            Log    ${op}[method] ${op}[path]
        END
        ```
        """
        loaded = self._specs.get(spec)
        if loaded is None:
            raise RuntimeError(
                f"Get OpenAPI Operations: no spec named '{spec}'. Call Load OpenAPI Spec first."
            )
        return loaded.operations(tag)

    @keyword("Send Concurrently", tags=["group:Load"])
    def send_concurrently(
        self,
        method: str,
        url: str,
        count: int = 10,
        workers: int = 0,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        json: Any = NOT_SET,
        data: dict | None = None,
        content: str | bytes | None = None,
        files: Any = None,
    ) -> list[httpx2.Response]:
        """
        Send the same request many times at the same moment and return every response, in order.

        Use it to look for a race: two payments for one order, a coupon used twice, a counter that
        loses an update, or an endpoint that should answer `429` after a limit. Each request runs in
        its own thread and all of them are released together. A wrong status does not stop the others,
        so assert on the list afterwards, for example with `Summarize Responses`.

        If any request fails to complete (refused connection, timeout, or a status that
        `expected_status` rejects) the keyword fails once all have finished and lists them.

        **Arguments**

        - `method`: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD` or `OPTIONS`.
        - `url`: A full URL, or a path when `client` is given.
        - `count`: How many requests to send. At most 1000.
        - `workers`: How many run at once. `0` (default) runs them all together, up to 100. A smaller number sends the rest as slots free up, with no common start.
        - `params`, `headers`, `cookies`, `auth`, `timeout`, `follow_redirects`, `client`, `expected_status`: As for every verb.
        - `json`, `data`, `content`, `files`: The body, for a verb that takes one. See `POST`.

        A client's `Set Request Rate` still paces the requests, so switch it off to test a limit.

        This sends the *same* request many times. To send *different* requests together, such as
        paying while cancelling, use `Send Requests Concurrently`.

        **Examples:**

        ```robotframework
        ${resps}=    Send Concurrently    method=POST    url=/orders/42/pay    count=5    client=api    json=${payment}
        Summarize Responses    ${resps}    by_class."2xx"    ==    1
        ${resps}=    Send Concurrently    method=GET    url=/search    count=30    client=api
        Summarize Responses    ${resps}    statuses."429"    >=    1
        ```
        """
        where = f"Send Concurrently {str(method).upper()} {safe_url(url)}"
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 1000:
            raise ValueError(
                f"{where}: count must be a whole number from 1 to 1000, got {count!r}."
            )
        item = {
            "method": method,
            "url": url,
            "params": params,
            "headers": headers,
            "cookies": cookies,
            "auth": auth,
            "timeout": timeout,
            "follow_redirects": follow_redirects,
            "client": client,
            "expected_status": expected_status,
            "json": json,
            "data": data,
            "content": content,
            "files": files,
        }
        return self._together(where, [item] * count, workers)

    @keyword("Send Requests Concurrently", tags=["group:Load"])
    def send_requests_concurrently(
        self, requests: list[dict], workers: int = 0
    ) -> list[httpx2.Response]:
        """
        Send different requests at the same moment and return every response, in order.

        To send the *same* request many times, use `Send Concurrently`.

        For races between two actions, such as paying while cancelling, or reading while writing.
        Each item of `requests` is a dictionary with `method` and `url` and any of `params`,
        `headers`, `cookies`, `auth`, `timeout`, `follow_redirects`, `client`, `expected_status`,
        `json`, `data`, `content` and `files`. See `Send Concurrently` for how they run and fail.

        Each request is sent once. `retries` and `retry_interval` are not accepted here: a retry
        would make a request arrive later than the others and defeat the point of sending them at
        the same moment. To retry one request, use `GET`, `POST` and the other verbs with `retries=`.

        **Arguments**

        - `requests`: A list of request dictionaries.
        - `workers`: How many run at once. `0` (default) runs them all together, up to 100.

        **Examples:**

        ```robotframework
        VAR    &{pay}       method=POST    url=/orders/42/pay       client=api
        VAR    &{cancel}    method=POST    url=/orders/42/cancel    client=api
        ${resps}=    Send Requests Concurrently    requests=${{ [$pay, $cancel] }}
        ${order}=    GET    url=/orders/42    client=api
        Get Response JSON    ${order}    status    validate    value in ['PAID', 'CANCELLED']
        ```
        """
        if not isinstance(requests, list) or not requests:
            raise ValueError(
                "Send Requests Concurrently: requests must be a non-empty list of dictionaries."
            )
        if len(requests) > 1000:
            raise ValueError(
                f"Send Requests Concurrently: at most 1000 requests, got {len(requests)}."
            )
        return self._together("Send Requests Concurrently", requests, workers)

    _REQUEST_KEYS = (
        "params",
        "headers",
        "cookies",
        "auth",
        "timeout",
        "follow_redirects",
        "client",
        "expected_status",
        "json",
        "data",
        "content",
        "files",
    )

    def _resolve(self, where: str, index: int, item: Any) -> tuple[Any, str, dict[str, Any], str]:
        """Check one request dictionary and return its verb, url, options and a label."""
        verbs = {
            "GET": self.http_get,
            "POST": self.http_post,
            "PUT": self.http_put,
            "PATCH": self.http_patch,
            "DELETE": self.http_delete,
            "HEAD": self.http_head,
            "OPTIONS": self.http_options,
        }
        if not isinstance(item, dict):
            raise ValueError(
                f"{where}: item {index} must be a dictionary, got {type(item).__name__}."
            )
        unknown = sorted(set(item) - {"method", "url", *self._REQUEST_KEYS})
        if unknown:
            if {"retries", "retry_interval"} & set(unknown):
                raise ValueError(
                    f"{where}: item {index} has {', '.join(sorted({'retries', 'retry_interval'} & set(unknown)))}, "
                    "which is not supported: every request here is sent once, at the same moment as "
                    "the others. Use a verb keyword with retries= to retry one request."
                )
            raise ValueError(
                f"{where}: item {index} has unknown keys {', '.join(unknown)}. "
                f"Allowed: method, url, {', '.join(self._REQUEST_KEYS)}."
            )
        method = str(item.get("method", "")).strip().upper()
        verb = verbs.get(method)
        if verb is None:
            raise ValueError(
                f"{where}: item {index} method must be one of {', '.join(verbs)}, "
                f"got {item.get('method')!r}."
            )
        if not item.get("url"):
            raise ValueError(f"{where}: item {index} has no url.")
        alias = item.get("client")
        if alias:
            self._get_client(alias)  # an unknown client fails here, not inside a thread
        options = {
            k: v
            for k, v in item.items()
            if k in self._REQUEST_KEYS and v is not NOT_SET and (v is not None or k == "json")
        }
        extra = sorted(set(options) - set(inspect.signature(verb).parameters))
        if extra:
            raise ValueError(f"{where}: item {index}: {method} does not take {', '.join(extra)}.")
        return verb, item["url"], options, f"{method} {safe_url(item['url'])}"

    def _together(self, where: str, items: list[Any], workers: int) -> list[httpx2.Response]:
        if isinstance(workers, bool) or not isinstance(workers, int) or workers < 0:
            raise ValueError(
                f"{where}: workers must be 0 or a positive whole number, got {workers!r}."
            )
        jobs = []
        labels = []
        for index, item in enumerate(items):
            verb, url, options, label = self._resolve(where, index, item)
            jobs.append(lambda verb=verb, url=url, options=options: verb(url, **options))
            labels.append(label)
        logger.info(f"[Http] {where}: sending {len(jobs)} requests together")
        outcomes = run_together(jobs, min(workers, MAX_WORKERS) if workers else 0)
        return collect(where, outcomes, labels)

    @keyword("Set Request Rate", tags=["group:Load"])
    def set_request_rate(self, client: str, per_second: float) -> None:
        """
        Slow a client down so it stays under a service's rate limit.

        Every call on the client waits until it is its turn, so at most `per_second` calls begin in
        any second, evenly spaced. Use `0.5` for one call every two seconds. `0` removes the limit.
        It paces calls, including those from `Send Concurrently`; a retry of a failed call is paced
        by the retry policy instead. Closing the client removes it.

        **Arguments**

        - `client`: Name of the client.
        - `per_second`: Calls per second. `0` turns pacing off.

        **Examples:**

        ```robotframework
        Set Request Rate    client=api    per_second=5
        FOR    ${id}    IN RANGE    100
            GET    url=/items/${id}    client=api
        END
        Set Request Rate    client=api    per_second=0
        ```
        """
        self._get_client(client)
        rate = check_rate("Set Request Rate", per_second)
        if rate == 0:
            self._rates.pop(client, None)
            logger.info(f"[Http] Client '{client}' is no longer paced.")
        else:
            self._rates[client] = Throttle(rate)
            logger.info(f"[Http] Client '{client}' paced to {rate:g} calls per second.")

    @keyword("Get Rate Limit", tags=["group:Load"])
    def get_rate_limit(
        self,
        response: httpx2.Response,
        field: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> Any:
        """
        Read what a response says about the rate limit, and assert on it when an operator is given.

        Understands `X-RateLimit-Limit`, `-Remaining` and `-Reset`, the same names without `X-`, the
        `RateLimit: limit=, remaining=, reset=` header and `Retry-After`. A reset that is a clock time
        becomes seconds from the server's own `Date`. The result is a dictionary with `limit`,
        `remaining`, `used`, `reset_seconds` and `retry_after`; a value the server did not send is `None`.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `field`: One of `limit`, `remaining`, `used`, `reset_seconds` or `retry_after`. Empty returns the dictionary.
        - `assertion_operator`: Comparison to make, such as `==` or `>`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with. Text is converted to the type of the value found.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Get Rate Limit    ${resp}    limit    ==    100
        Get Rate Limit    ${limited}    retry_after    >    0
        ${left}=    Get Rate Limit    response=${resp}    field=remaining
        ```
        """
        response = _response(response, "Get Rate Limit")
        if field and field not in RATE_FIELDS:
            raise ValueError(
                f"Get Rate Limit: field must be one of {', '.join(RATE_FIELDS)}, got '{field}'."
            )
        info = rate_limit(response)
        value = info[field] if field else info
        label = f"Rate limit {field}" if field else "Rate limit"
        return check(value, assertion_operator, assertion_expected, label, message, response)

    @keyword("Summarize Responses", tags=["group:Load"])
    def summarize_responses(
        self,
        responses: list[httpx2.Response],
        path: str = "",
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
    ) -> Any:
        """
        Count statuses and measure times across many responses, and assert on the result when an operator is given.

        The summary is a dictionary: `count`; `statuses` (a count for each code, such as `"429": 3`);
        `by_class` (`"2xx"`, `"4xx"`...); and `min_ms`, `mean_ms`, `p50_ms`, `p95_ms`, `max_ms`.
        Use `path` (JMESPath) to pick one value; quote keys that start with a digit.

        **Arguments**

        - `responses`: A list of responses, such as the result of `Send Concurrently`.
        - `path`: A JMESPath expression such as `statuses."429"` or `by_class."2xx"`. Empty returns the summary.
        - `assertion_operator`: Comparison to make, such as `==` or `<=`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.

        **Examples:**

        ```robotframework
        Summarize Responses    ${resps}    by_class."2xx"    ==    1
        Summarize Responses    ${resps}    p95_ms    <    800
        ${summary}=    Summarize Responses    responses=${resps}
        ```
        """
        if not isinstance(responses, (list, tuple)):
            raise TypeError(
                "Summarize Responses needs a list of responses, such as the result of Send Concurrently."
            )
        value = _search(summarize(responses), path, "Summarize Responses")
        label = f"Responses {path}" if path else "Responses summary"
        return check(value, assertion_operator, assertion_expected, label, message)

    @keyword("Get All Pages", tags=["group:Pages"])
    def get_all_pages(
        self,
        url: str,
        assertion_operator: AssertionOperator | None = None,
        assertion_expected: Any = None,
        message: str | None = None,
        *,
        items: str = "",
        style: Literal["link", "next_url", "cursor", "page", "offset"] = "link",
        next_path: str = "",
        param: str = "",
        size_param: str = "limit",
        page_size: int = 0,
        start: int | None = None,
        max_pages: int = 100,
        max_items: int = 0,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "2xx",
    ) -> list:
        """
        Fetch every page of a list and return all the items together, and assert on them when an operator is given.

        It follows the server's own way of saying "there is more", chosen with `style`:

        | style | The server says | Needs |
        | --- | --- | --- |
        | `link` (default) | a `Link: <...>; rel="next"` header | nothing |
        | `next_url` | a URL in the body | `next_path`, such as `links.next` |
        | `cursor` | a token in the body, sent back as a query parameter | `next_path` (such as `meta.next`) and `param` (default `cursor`) |
        | `page` | nothing: numbered pages, stopping at an empty or short page | `param` (default `page`), `start` (default 1), ideally `page_size` |
        | `offset` | nothing: the offset grows by what was returned | `param` (default `offset`), `start` (default 0), ideally `page_size` |

        Paging stops when the server gives no next page, or at `max_items`. If `max_pages` is reached
        while the server still has more, the keyword fails instead of silently returning part of the
        data. A page whose cursor repeats, or whose next link goes to another host, is an error (the
        client's credentials are never sent elsewhere).

        **Arguments**

        - `url`: The first page. A path when `client` is given.
        - `assertion_operator`: Comparison to make on the list of items, such as `validate` or `contains`. Without it nothing is asserted.
        - `assertion_expected`: The value to compare with.
        - `message`: Text for the failure message, replacing the default.
        - `items`: JMESPath to the list in each page, such as `data` or `results`. Empty when the body is the list.
        - `style`: How to find the next page, from the table above.
        - `next_path`: JMESPath to the next URL or cursor in the body.
        - `param`: The query parameter that carries the cursor, page number or offset.
        - `size_param`: The query parameter for the page size (default `limit`), sent when `page_size` is given.
        - `page_size`: Items per page. For `page` and `offset` a shorter page ends the walk, saving a request.
        - `start`: First page number (`page`, default 1; use 0 for a zero-based API) or offset (`offset`, default 0).
        - `max_pages`: Safety limit on requests. Default 100.
        - `max_items`: Stop and return exactly this many items. `0` means all.
        - `params`, `headers`, `cookies`, `auth`, `timeout`, `follow_redirects`, `client`, `expected_status`: As for `GET`. Every page must pass `expected_status`, `2xx` by default.

        **Examples:**

        ```robotframework
        ${users}=    Get All Pages    url=/users    client=api    items=data    style=cursor    next_path=meta.next_cursor
        ${all}=    Get All Pages    url=/repos    client=api    # style=link, from the Link header
        ${next}=    Get All Pages    url=/items    client=api    items=results    style=next_url    next_path=links.next
        ${rows}=    Get All Pages    url=/rows    client=api    style=offset    page_size=50    max_items=500
        Get All Pages    /orders    validate    len(value) == 57    client=api    items=orders    style=page    page_size=20
        ```
        """
        where = f"Get All Pages {safe_url(url)}"
        if style not in STYLES:
            raise ValueError(f"{where}: style must be one of {', '.join(STYLES)}, got {style!r}.")
        for name, value in (
            ("max_pages", max_pages),
            ("max_items", max_items),
            ("page_size", page_size),
            ("start", 0 if start is None else start),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(
                    f"{where}: {name} must be 0 or a positive whole number, got {value!r}."
                )
        if max_pages < 1:
            raise ValueError(f"{where}: max_pages must be at least 1.")
        if style in ("next_url", "cursor") and not next_path:
            raise ValueError(
                f"{where}: style={style} needs next_path, the path to the next value in the body."
            )
        name = param or {"cursor": "cursor", "page": "page", "offset": "offset"}.get(style, "")
        first = start if start is not None else (1 if style == "page" else 0)

        def fetch(target: Any, query: dict | None) -> httpx2.Response:
            return self.http_get(
                target,
                params=query,
                headers=headers,
                cookies=cookies,
                auth=auth,
                timeout=timeout,
                follow_redirects=follow_redirects,
                client=client,
                expected_status=expected_status,
            )

        def search(value: Any, path: str) -> Any:
            return _search(value, path, "Get All Pages")

        found, pages = walk(
            fetch,
            url,
            style=style,
            items=items,
            search=search,
            next_path=next_path,
            param=name,
            size_param=size_param,
            page_size=page_size,
            start=first,
            max_pages=max_pages,
            max_items=max_items,
            params=params,
        )
        logger.info(
            f"[Http] {where}: {len(found)} items from {pages} page{'s' if pages != 1 else ''}"
        )
        return check(found, assertion_operator, assertion_expected, "Paged items", message)

    @keyword("Add Cleanup", tags=["group:Cleanup"])
    def add_cleanup(
        self,
        method: str,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "2xx, 404, 410",
        json: Any = NOT_SET,
        data: dict | None = None,
        content: str | bytes | None = None,
        files: Any = None,
    ) -> None:
        """
        Write down a request to send later, so the data a test creates is removed again.

        Nothing is sent now. Call it right after you create something, before any step that could
        fail: the removal is then sent at the end whether the test passed or failed. Typical use is
        `DELETE /users/${id}` after a `POST /users`.

        The requests are sent newest first, so a child is removed before its parent. They go out when
        you call `Run Cleanups` (put it in `[Teardown]`); if you forget, when the test ends. One
        added in a suite setup is sent at the end of the suite. Closing or replacing a client sends
        its cleanups first.

        A cleanup that fails does not stop the others: all are sent, then the failures are reported
        together, and a test that passed is failed so leftover data is not missed. A `404` or `410`
        counts as success (already gone); pass `expected_status` to change that.

        **Arguments**

        - `method`: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD` or `OPTIONS`; usually `DELETE`.
        - `url`: A full URL, or a path when `client` is given. Build it when you register, for example `/users/${id}`.
        - `params`, `headers`, `cookies`, `auth`, `timeout`, `follow_redirects`, `client`, `expected_status`: As for every verb.
        - `json`, `data`, `content`, `files`: The body, for a verb that takes one.

        **Examples:**

        ```robotframework
        # One thing created: write its delete on the list right after creating it.
        ${resp}=    POST    url=/users    client=api    json=${user}    expected_status=201
        ${id}=    Get Response JSON    response=${resp}    path=id
        Add Cleanup    method=DELETE    url=/users/${id}    client=api
        Get Response JSON    ${resp}    name    ==    Ada    # may fail; the user is still deleted
        [Teardown]    Run Cleanups

        # Two things, the second belongs to the first: the order is deleted before the user.
        Add Cleanup    method=DELETE    url=/users/${user_id}    client=api
        Add Cleanup    method=DELETE    url=/orders/${order_id}    client=api
        ```
        """
        item = {
            "method": method,
            "url": url,
            "params": params,
            "headers": headers,
            "cookies": cookies,
            "auth": auth,
            "timeout": timeout,
            "follow_redirects": follow_redirects,
            "client": client,
            "expected_status": expected_status,
            "json": json,
            "data": data,
            "content": content,
            "files": files,
        }
        self._resolve("Add Cleanup", 0, item)  # reject a mistake now, not at teardown
        self._cleanups.append((self._test, item))
        logger.info(f"[Http] Cleanup registered: {str(method).upper()} {safe_url(url)}")

    @keyword("Run Cleanups", tags=["group:Cleanup"])
    def run_cleanups(self, scope: Literal["test", "all"] = "test") -> int:
        """
        Send the requests written down with `Add Cleanup`, newest first, and return how many were sent.

        Put it in `[Teardown]`. Every cleanup is tried even if one fails; the failures are then
        reported together. Each cleanup is sent once, so calling this again, or letting the end of
        the test do it, sends nothing more.

        **Arguments**

        - `scope`: `test` (default) runs those registered in the current test, `all` runs every pending one, including from a suite setup.

        **Examples:**

        ```robotframework
        # In a test: send the deletes written down with Add Cleanup, newest first.
        [Teardown]    Run Cleanups

        # In a suite: also send the ones added in the suite setup.
        Suite Teardown    Run Cleanups    scope=all
        ```
        """
        if scope not in ("test", "all"):
            raise ValueError(f"Run Cleanups: scope must be test or all, got {scope!r}.")
        ran = len([1 for owner, _ in self._cleanups if scope == "all" or owner == self._test])
        problem = self._run_cleanups(
            lambda owner, item: scope == "all" or owner == self._test, "Run Cleanups"
        )
        if problem:
            raise AssertionError(problem)
        return ran

    @keyword("Clear Cleanups", tags=["group:Cleanup"])
    def clear_cleanups(self) -> int:
        """
        Throw away every pending cleanup without sending it, and return how many were dropped.

        Use it when the data is already gone, or when you want to keep it, for example to look at
        the data of a failed test.

        **Examples:**

        ```robotframework
        # Keep what this test created on the server so you can look at it.
        Add Cleanup    method=DELETE    url=/orders/${order_id}    client=api
        Clear Cleanups
        ```
        """
        dropped = len(self._cleanups)
        self._cleanups.clear()
        return dropped

    def _run_cleanups(self, select: Any, where: str) -> str | None:
        """Send the selected cleanups newest first; the text of the failures, or ``None``."""
        chosen = [entry for entry in self._cleanups if select(*entry)]
        if not chosen:
            return None
        self._cleanups = [entry for entry in self._cleanups if entry not in chosen]
        failures = []
        for _, item in reversed(chosen):
            label = f"{str(item.get('method')).upper()} {safe_url(item.get('url'))}"
            try:
                verb, url, options, label = self._resolve(where, 0, item)
                verb(url, **options)
            except Exception as exc:  # noqa: BLE001 - every cleanup runs; failures are reported together
                failures.append(
                    f"  {label}: {str(exc).splitlines()[0] if str(exc) else type(exc).__name__}"
                )
        logger.info(f"[Http] {len(chosen)} cleanups sent, {len(failures)} failed")
        if not failures:
            return None
        return (
            f"{where}: {len(failures)} of {len(chosen)} cleanups failed, so data may be left behind:\n"
            + "\n".join(failures)
        )

    # Robot listener hooks: a safety net so a forgotten Run Cleanups does not leave data behind.

    @not_keyword
    def start_test(self, data: Any, result: Any) -> None:
        self._test = data.full_name

    @not_keyword
    def end_test(self, data: Any, result: Any) -> None:
        owner = data.full_name
        problem = self._run_cleanups(lambda who, item: who == owner, "End of test")
        self._test = ""
        if self._har is not None:
            # A test that ended (often by failing) before `Stop HAR Recording`. The entries are
            # already on disk; closing the recorder keeps the next test's recording working.
            logger.info(f"[HAR] The test ended with its recording open; saved: {self._har.path}")
            self._har = None
        if problem:
            logger.warn(problem)
            if result.passed:
                result.status = "FAIL"
                result.message = problem

    @not_keyword
    def end_suite(self, data: Any, result: Any) -> None:
        problem = self._run_cleanups(lambda who, item: who == "", "End of suite")
        if problem:
            logger.warn(problem)
            if result.passed:
                result.status = "FAIL"
                result.message = problem

    @keyword("Log Response", tags=["group:Diagnostics"])
    def log_response(
        self,
        response: httpx2.Response,
        log_body: bool = True,
        max_body_length: int = 2000,
        unmask_secrets: bool | None = None,
    ) -> None:
        """
        Write a structured summary of the response to the Robot Framework log.

        JSON bodies have known-sensitive fields (`password`, `token`, `secret`, `authorization`,
        ...) masked before logging, as headers are, but this is a best-effort check on key names,
        not a guarantee: a non-JSON body (HTML, XML, plain text) is logged as it is, and a JSON field
        holding a credential under an unrecognised name will not be caught. Pass
        `log_body=${FALSE}` for responses you know carry sensitive data under unlisted field names.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `log_body`: Include the response body in the log entry.
        - `max_body_length`: Truncate body at this character count.
        - `unmask_secrets`: `${TRUE}` shows real credentials in this entry and `${FALSE}` masks
          them, whatever the library-wide setting is. Left out, the entry follows the library
          setting, which is off unless you turned it on. An unmasked entry holds secrets: do not
          share the log.

        **Examples:**

        ```robotframework
        ${resp}=    GET    url=/users/1    client=api
        Log Response    response=${resp}
        Log Response    response=${resp}    log_body=${FALSE}
        Log Response    response=${resp}    max_body_length=500
        ```
        """
        if unmask_secrets:
            logger.warn("[Http] Log Response: credentials are NOT masked in this entry.")
        with unmasking(unmask_secrets):
            logger.info(
                format_response(_response(response, "Log Response"), log_body, max_body_length)
            )

    @keyword("Log Request", tags=["group:Diagnostics"])
    def log_request(
        self,
        response: httpx2.Response,
        log_body: bool = True,
        max_body_length: int = 2000,
        unmask_secrets: bool | None = None,
    ) -> None:
        """
        Write the request that produced a response to the Robot Framework log.

        Shows the method, the URL and the headers as they were sent, including the ones the
        client and the library added, and the body. Credentials are masked as they are in
        `Log Response` and in a HAR file, including names added with `Mask Sensitive Names`.
        A multipart upload shows its headers but not its files.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `log_body`: Include the request body in the log entry.
        - `max_body_length`: Truncate the body at this character count.
        - `unmask_secrets`: `${TRUE}` shows real credentials in this entry and `${FALSE}` masks
          them, whatever the library-wide setting is. Left out, the entry follows the library
          setting, which is off unless you turned it on. An unmasked entry holds secrets: do not
          share the log.

        **Examples:**

        ```robotframework
        ${resp}=    POST    url=/orders    client=api    json=${order}
        Log Request     response=${resp}
        Log Response    response=${resp}
        ```
        """
        request = request_of(_response(response, "Log Request"))
        if request is None:
            raise ValueError("Log Request: this response has no request to show.")
        if unmask_secrets:
            logger.warn("[Http] Log Request: credentials are NOT masked in this entry.")
        with unmasking(unmask_secrets):
            logger.info(format_request(request, log_body, max_body_length))

    @keyword("Get cURL Command", tags=["group:Diagnostics"])
    def get_curl_command(
        self, response: httpx2.Response, unmask_secrets: bool | None = None
    ) -> str:
        """
        Return a `curl` command that repeats the request that produced the response.

        Credentials are masked by default, so the command is safe to paste into a ticket or a chat.
        Put the real values in before you run it. A multipart upload is not reproduced and a
        comment says so. When a call fails its status check or a getter assertion fails, the same
        masked command is written to the log automatically.

        **Arguments**

        - `response`: Response from a verb keyword.
        - `unmask_secrets`: `${TRUE}` puts the real credentials in the command and `${FALSE}` masks
          them, whatever the library-wide setting is. Left out, the command follows the library
          setting, which is off unless you turned it on. Run an unmasked command yourself, but do
          not log it, attach it or share it.

        **Examples:**

        ```robotframework
        ${resp}=    GET    url=/orders/7    client=api
        ${curl}=    Get cURL Command    response=${resp}
        Log    ${curl}
        ```
        """
        request = request_of(_response(response, "Get cURL Command"))
        if request is None:
            raise ValueError("Get cURL Command: this response has no request to show.")
        if unmask_secrets:
            logger.warn("[Http] Get cURL Command: the command holds real credentials.")
        with unmasking(unmask_secrets):
            return curl_command(request)

    @keyword("Set Trace Headers", tags=["group:Diagnostics"])
    def set_trace_headers(
        self, request_id_header: str | None = "X-Request-ID", traceparent: bool = True
    ) -> None:
        """
        Add a new request id and a W3C `traceparent` to every call from now on.

        Each call gets its own random values, which the log line of the call shows. Give them to
        the people who run the service and they can find the exact request in their logs and traces.
        A header you set on the call yourself is never replaced. A retry of one call keeps its ids.

        **Arguments**

        - `request_id_header`: Name of the header that carries a random id; `${NONE}` leaves it out.
        - `traceparent`: Also send a `traceparent` header (W3C Trace Context, sampled).

        **Examples:**

        ```robotframework
        Set Trace Headers
        Set Trace Headers    request_id_header=X-Correlation-ID    traceparent=${FALSE}
        ```
        """
        if not request_id_header and not traceparent:
            raise ValueError(
                "Set Trace Headers: nothing to send. Give a request_id_header or traceparent=${TRUE}, "
                "or use Clear Trace Headers."
            )
        self._trace = TraceSetting(request_id_header or None, traceparent)

    @keyword("Clear Trace Headers", tags=["group:Diagnostics"])
    def clear_trace_headers(self) -> None:
        """
        Stop adding trace headers.

        **Examples:**

        ```robotframework
        Clear Trace Headers
        ```
        """
        self._trace = None

    @keyword("Mask Sensitive Names", tags=["group:Diagnostics"])
    def mask_sensitive_names(self, *names: str, reset: bool = False) -> None:
        """
        Also mask these names in logs, cURL commands, error messages and HAR files.

        Credentials with common names (`password`, `token`, `authorization`, `cookie`, `api key` ...)
        are always masked. Add the names your service uses, such as `X-Tenant-Key` or `ssn`. A name
        matches a header, a query parameter, a form field or a JSON field, ignoring case, spaces,
        dashes and underscores. The names stay in force for the whole run.

        **Arguments**

        - `names`: Names to mask.
        - `reset`: Forget the names added earlier first. With no names, this clears them all.

        **Examples:**

        ```robotframework
        Mask Sensitive Names    X-Tenant-Key    national_id
        Mask Sensitive Names    reset=${TRUE}
        ```
        """
        mask_names(names, reset=reset)

    # ══════════════════════════════════════════════════════════════════════════
    # RETRIES AND POLLING
    # ══════════════════════════════════════════════════════════════════════════

    @keyword("Set Retry Policy", tags=["group:Retries and Polling"])
    def set_retry_policy(
        self,
        backoff: float = 1.0,
        max_interval: timedelta = timedelta(seconds=60),
        jitter: bool = False,
        retry_after: bool = True,
    ) -> None:
        """
        Set how long every retry and every `Wait Until Response` waits between attempts.

        Without this keyword the wait is the fixed `retry_interval` or `every` you gave, and a
        server's `Retry-After` header is followed. Calling it again replaces the policy, and calling
        it with no arguments puts the defaults back.

        The wait before attempt *n + 1* is `interval * backoff ** (n - 1)`, never more than
        `max_interval`. With `jitter` a wait is a random 50 to 100 percent of that time, so many
        clients do not retry in step. A `Retry-After` header on a response, in seconds or as an HTTP
        date, replaces the computed wait for that retry; it is limited to `max_interval`.

        **Arguments**

        - `backoff`: Factor each wait grows by. `1` (default) keeps the wait fixed; `2` doubles it.
        - `max_interval`: Longest single wait, as seconds or a Robot time. Default 60 seconds.
        - `jitter`: Randomise each wait. Off by default.
        - `retry_after`: Follow `Retry-After` on a response. On by default.

        **Examples:**

        ```robotframework
        Set Retry Policy    backoff=2    max_interval=30s    jitter=${TRUE}
        GET    url=/reports/1    client=api    expected_status=200    retries=5    retry_interval=1s
        Set Retry Policy
        ```
        """
        if isinstance(backoff, bool) or not isinstance(backoff, (int, float)) or backoff < 1:
            raise ValueError(
                f"Set Retry Policy: backoff must be a number of 1 or more, got {backoff!r}."
            )
        self._policy = RetryPolicy(
            backoff=float(backoff),
            max_interval=seconds(max_interval, "max_interval"),
            jitter=bool(jitter),
            retry_after=bool(retry_after),
        )

    @keyword("Wait Until Response", tags=["group:Retries and Polling"])
    def wait_until_response(
        self,
        method: str,
        url: str,
        what: Literal["status", "header", "cookie", "body", "json"],
        assertion_operator: AssertionOperator,
        assertion_expected: Any = None,
        path: str = "",
        within: timedelta = timedelta(seconds=60),
        every: timedelta = timedelta(seconds=1),
        *,
        params: dict | None = None,
        headers: dict | None = None,
        cookies: dict | None = None,
        auth: tuple[str, Secret | str] | None = None,
        timeout: timedelta | dict | None = None,
        follow_redirects: bool | None = None,
        client: str | None = None,
        expected_status: int | str | list[int | str] = "ANY",
        json: Any = NOT_SET,
        data: dict | None = None,
        content: str | bytes | None = None,
        files: Any = None,
    ) -> httpx2.Response:
        """
        Send a request again and again until its response is what you are waiting for.

        Use it when a result is not ready at once: a job that moves from `PENDING` to `DONE`, a
        record that appears after a delay, a service that is still starting. The response that
        satisfied the check is returned. If `within` passes first, the keyword fails and says what it
        was waiting for, the last problem and the last response.

        Every attempt is a normal call, so it appears in the log and in a HAR file. A wrong status, a
        timeout, a refused connection and a body that is not JSON yet all count as "not yet". A
        mistake in the request itself, such as an unknown option, fails at once. Waits follow
        `Set Retry Policy`, so backoff, jitter and `Retry-After` apply.

        **Arguments**

        - `method`: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD` or `OPTIONS`.
        - `url`: A full URL, or a path when `client` is given.
        - `what`: What to check: `status`, `header`, `cookie`, `body` or `json`.
        - `assertion_operator`: Comparison to make, such as `==`, `contains` or `validate`.
        - `assertion_expected`: The value to compare with.
        - `path`: The header or cookie name for `header` and `cookie`; a JMESPath for `json`.
        - `within`: How long to keep trying, as seconds or a Robot time. Default 60 seconds.
        - `every`: Wait between attempts. Default 1 second; grows with the backoff of `Set Retry Policy`.
        - `params`, `headers`, `cookies`, `auth`, `timeout`, `follow_redirects`, `client`, `expected_status`: As for every verb. `timeout` limits one attempt, not the whole wait.
        - `json`, `data`, `content`, `files`: The body, for a verb that takes one. See `POST`.

        There is no `retries`: `within` and `every` repeat the call, and `Set Retry Policy` shapes the waits.

        **Examples:**

        ```robotframework
        ${job}=    Wait Until Response    GET    /jobs/${id}    json    ==    DONE
        ...    path=status    client=api    within=2 min    every=5s
        Wait Until Response    GET    /health    status    ==    200    client=api    within=30s
        Wait Until Response    GET    /orders/${id}    header    contains    ready
        ...    path=X-State    client=api
        ```
        """
        where = f"Wait Until Response {method.upper()} {safe_url(url)}"
        verbs = {
            "GET": self.http_get,
            "POST": self.http_post,
            "PUT": self.http_put,
            "PATCH": self.http_patch,
            "DELETE": self.http_delete,
            "HEAD": self.http_head,
            "OPTIONS": self.http_options,
        }
        verb = verbs.get(str(method).strip().upper())
        if verb is None:
            raise ValueError(f"{where}: method must be one of {', '.join(verbs)}, got {method!r}.")
        if what not in WHAT:
            raise ValueError(f"{where}: what must be one of {', '.join(WHAT)}, got {what!r}.")
        needs_path(what, path, where)
        given = {
            "params": params,
            "headers": headers,
            "cookies": cookies,
            "auth": auth,
            "timeout": timeout,
            "follow_redirects": follow_redirects,
            "client": client,
            "expected_status": expected_status,
            "json": json,
            "data": data,
            "content": content,
            "files": files,
        }
        # Only what was given goes on, so a GET is not handed a body option it does not take.
        request = {
            k: v
            for k, v in given.items()
            if v is not NOT_SET and (v is not None or k == "json")  # json=None is a JSON null
        }
        unsupported = sorted(request.keys() - set(inspect.signature(verb).parameters))
        if unsupported:
            raise ValueError(
                f"{where}: {method.upper()} does not take {', '.join(unsupported)}. "
                "Put values in params, or use POST, PUT or PATCH for a body."
            )
        if client:
            self._get_client(client)  # an unknown alias is a mistake, not "not yet"
        total = seconds(within, "within")
        interval = seconds(every, "every")
        operator = getattr(assertion_operator, "value", assertion_operator)
        expected_text = "" if assertion_expected is None else f" {assertion_expected}"
        label = f"{what}{' ' + path if path else ''} {operator}{expected_text}"
        return wait_until(
            where=f"[Http] {method.upper()} {safe_url(url)}",
            condition=label,
            send_once=lambda: verb(url, **request),
            satisfied=lambda r: evaluate(r, what, path, assertion_operator, assertion_expected),
            within=total,
            every=interval,
            policy=self._policy,
        )


def _text(value: Any) -> str | None:
    """A credential as text, or ``None`` when it was not given."""
    return None if value is None else str(value)


def _pick(local: dict[str, Any]) -> dict[str, Any]:
    """The arguments of a verb keyword, ready to pass on: everything but ``self`` and ``url``."""
    return {k: v for k, v in local.items() if k not in ("self", "url", "__class__")}


_METHOD_DOCS = {
    "http_get": (
        "Send an HTTP GET request and return the `Response`. GET takes no body: put values in `params`.",
        (),
        "${resp}=    GET    url=https://api.example.com/users\n"
        '${resp}=    GET    url=/users    client=api    params=${{ {"page": 2} }}\n'
        "${resp}=    GET    url=/users/42    client=api    expected_status=200",
    ),
    "http_post": (
        "Send an HTTP POST request and return the `Response`. Give one body style: `json`, `data`, `content`, or `files`.",
        ("json", "data", "content", "files"),
        '${resp}=    POST    url=/users    client=api    json=${{ {"name": "Alice"} }}\n'
        '${resp}=    POST    url=/login    client=api    data=${{ {"user": "alice", "password": "s3cr3t"} }}\n'
        "${resp}=    POST    url=/import    client=api    content=id,name\\n1,Ada\n"
        '...    headers=${{ {"Content-Type": "text/csv"} }}\n'
        '${resp}=    POST    url=/documents    client=api    files=${{ {"file": "report.pdf"} }}\n'
        '...    data=${{ {"kind": "pdf"} }}    expected_status=201',
    ),
    "http_put": (
        "Send an HTTP PUT request and return the `Response`. Give one body style: `json`, `data`, `content`, or `files`.",
        ("json", "data", "content", "files"),
        '${resp}=    PUT    url=/users/42    client=api    json=${{ {"name": "Alice B"} }}',
    ),
    "http_patch": (
        "Send an HTTP PATCH request and return the `Response`. Give one body style: `json`, `data`, `content`, or `files`.",
        ("json", "data", "content", "files"),
        '${resp}=    PATCH    url=/users/42    client=api    json=${{ {"email": "new@example.com"} }}',
    ),
    "http_delete": (
        "Send an HTTP DELETE request and return the `Response`. A body is optional: `json` or `content`.",
        ("json", "content"),
        "${resp}=    DELETE    url=/users/42    client=api    expected_status=204\n"
        '${resp}=    DELETE    url=/orders    client=api    json=${{ {"ids": [1, 2, 3]} }}',
    ),
    "http_head": (
        "Send an HTTP HEAD request and return the `Response`, which has headers and no body.",
        (),
        "${resp}=    HEAD    url=/files/report.pdf    client=api\n"
        "Get Response Header    ${resp}    Content-Length    >    0",
    ),
    "http_options": (
        "Send an HTTP OPTIONS request and return the `Response`.",
        (),
        "${resp}=    OPTIONS    url=/users    client=api\n"
        "Get Response Header    ${resp}    Allow    contains    GET",
    ),
}

for _name, (_summary, _body, _examples) in _METHOD_DOCS.items():
    getattr(HTTPX, _name).__doc__ = _verb_doc(_summary, _body, _examples)
