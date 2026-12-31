# Keywords

RFHTTPX 0.1.0 has 59 keywords. This page is generated from the library: run `python scripts/gen_reference.py` to refresh it.

## The library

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

| Argument | Type | Default |
| --- | --- | --- |
| `unmask_secrets` | `bool` | `False` |

## Groups

| Group | Keywords |
| --- | --- |
| [Client Management](#client-management) | 6 |
| [Client Authentication](#client-authentication) | 9 |
| [HTTP Requests](#http-requests) | 7 |
| [Getters](#getters) | 13 |
| [Assertions](#assertions) | 2 |
| [Contract](#contract) | 3 |
| [Retries and Polling](#retries-and-polling) | 2 |
| [Pages](#pages) | 1 |
| [Load](#load) | 5 |
| [Cleanup](#cleanup) | 3 |
| [Diagnostics](#diagnostics) | 6 |
| [Recording](#recording) | 2 |

## Client Management

| Keyword | Summary |
| --- | --- |
| [Close All HTTP Clients](#close-all-http-clients) | Close every client |
| [Close HTTP Client](#close-http-client) | Close a single named client and forget its name |
| [Create HTTP Client](#create-http-client) | Create a named client reused by every call that names it with `client=` |
| [Remove Client Header](#remove-client-header) | Remove one default header from an existing client |
| [Set Client Headers](#set-client-headers) | Add or replace default headers on an existing client, without creating it again |
| [Set Client Timeout](#set-client-timeout) | Change the default timeout of an existing client, without creating it again |

### Close All HTTP Clients

```robotframework
Close All HTTP Clients
```

Close every client. Call in Suite Teardown.

Pending cleanups from `Add Cleanup` run first, while the clients are still open.

**Examples:**

```robotframework
Suite Teardown    Close All HTTP Clients
```

### Close HTTP Client

```robotframework
Close HTTP Client    client: str
```

Close a single named client and forget its name.

Cleanups registered with `Add Cleanup` for this client run first, while it is still open.

**Arguments**

- `client`: Name of the client to close.

**Examples:**

```robotframework
Close HTTP Client    client=api
```

### Create HTTP Client

```robotframework
Create HTTP Client    client: str    base_url: str    headers: dict | None = None    auth: tuple[str, Secret | str] | None = None    verify: bool | str = True    cert: str | tuple[str, str] | None = None    timeout: timedelta | dict | None = None    proxy: str | None = None    follow_redirects: bool = False    http2: bool = False
```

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

### Remove Client Header

```robotframework
Remove Client Header    client: str    header: str
```

Remove one default header from an existing client. A header that is not there is ignored.

**Arguments**

- `client`: Name of the client.
- `header`: Header name, in any letter case.

**Examples:**

```robotframework
Remove Client Header    client=api    header=X-Tenant
```

### Set Client Headers

```robotframework
Set Client Headers    client: str    headers: dict
```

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

### Set Client Timeout

```robotframework
Set Client Timeout    client: str    timeout: timedelta | dict
```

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

## Client Authentication

| Keyword | Summary |
| --- | --- |
| [Clear Client Auth](#clear-client-auth) | Remove all auth credentials (Basic, Bearer, API key, OAuth2, SigV4 and HMAC signing) from an existing client |
| [Get OAuth2 Token](#get-oauth2-token) | Return the client's current access token as a Robot `Secret`, getting one first if needed |
| [Refresh OAuth2 Token](#refresh-oauth2-token) | Throw away the client's access token and get a new one now |
| [Set API Key](#set-api-key) | Set an API key header on an existing client |
| [Set AWS SigV4 Auth](#set-aws-sigv4-auth) | Sign every call of a client with AWS Signature Version 4 |
| [Set Basic Auth](#set-basic-auth) | Set HTTP Basic authentication on an existing client |
| [Set Bearer Token](#set-bearer-token) | Set an `Authorization: Bearer <token>` header on an existing client |
| [Set HMAC Signing](#set-hmac-signing) | Sign every call of a client with an HMAC, and put the signature in a header |
| [Set OAuth2 Auth](#set-oauth2-auth) | Authenticate every call of a client with an OAuth 2.0 access token |

### Clear Client Auth

```robotframework
Clear Client Auth    client: str
```

Remove all auth credentials (Basic, Bearer, API key, OAuth2, SigV4 and HMAC signing) from an existing client.

**Arguments**

- `client`: Name of the client.

**Examples:**

```robotframework
Clear Client Auth    client=api
```

### Get OAuth2 Token

```robotframework
Get OAuth2 Token    client: str
```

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

### Refresh OAuth2 Token

```robotframework
Refresh OAuth2 Token    client: str
```

Throw away the client's access token and get a new one now.

Normally this is not needed, because a token is renewed before it ends and after a 401.
Use it to test what the service does after a token is replaced.

**Arguments**

- `client`: Name of the client that uses `Set OAuth2 Auth`.

**Examples:**

```robotframework
Refresh OAuth2 Token    client=api
```

### Set API Key

```robotframework
Set API Key    client: str    api_key: Secret | str    header: str = X-API-Key
```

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

### Set AWS SigV4 Auth

```robotframework
Set AWS SigV4 Auth    client: str    access_key: str    secret_key: Secret | str    region: str    service: str    session_token: Secret | str | None = None
```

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

### Set Basic Auth

```robotframework
Set Basic Auth    client: str    username: str    password: Secret | str
```

Set HTTP Basic authentication on an existing client.

**Arguments**

- `client`: Name of the client.
- `username`: Username.
- `password`: Password. Write it as `$PASSWORD` (no braces) so the log shows the name and not the value. `%PASSWORD` reads an environment variable.

**Examples:**

```robotframework
Set Basic Auth    client=api    username=admin    password=$PASSWORD
```

### Set Bearer Token

```robotframework
Set Bearer Token    client: str    token: Secret | str
```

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

### Set HMAC Signing

```robotframework
Set HMAC Signing    client: str    secret: Secret | str    header: str = X-Signature    algorithm: Literal['sha1', 'sha256', 'sha384', 'sha512'] = sha256    message: str = {body}    encoding: Literal['hex', 'base64', 'base64url'] = hex    header_format: str = {signature}    timestamp_header: str | None = None    nonce_header: str | None = None
```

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
        - `message`: What is signed, as a template. Default `{body}`. Robot turns `
` into a new line.
        - `encoding`: `hex` (default), `base64` or `base64url`.
        - `header_format`: The header value. Default `{signature}`.
        - `timestamp_header`: Also send the timestamp in this header.
        - `nonce_header`: Also send the nonce in this header.

        **Examples:**

        ```robotframework
        Set HMAC Signing    client=api    secret=$WEBHOOK_SECRET
        Set HMAC Signing    client=api    secret=$SECRET    header=X-Hub-Signature-256    header_format=sha256={signature}
        Set HMAC Signing    client=api    secret=$SECRET    message={method}\n{path}\n{timestamp}\n{body}
        ...    timestamp_header=X-Timestamp    encoding=base64
        ```

### Set OAuth2 Auth

```robotframework
Set OAuth2 Auth    client: str    token_url: str    client_id: str    client_secret: Secret | str | None = None    grant_type: Literal['client_credentials', 'password', 'refresh_token'] = client_credentials    username: str | None = None    password: Secret | str | None = None    refresh_token: Secret | str | None = None    scope: str | None = None    audience: str | None = None    client_auth: Literal['basic', 'body'] = basic    extra: dict | None = None
```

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

## HTTP Requests

| Keyword | Summary |
| --- | --- |
| [DELETE](#delete) | Send an HTTP DELETE request and return the `Response` |
| [GET](#get) | Send an HTTP GET request and return the `Response` |
| [HEAD](#head) | Send an HTTP HEAD request and return the `Response`, which has headers and no body |
| [OPTIONS](#options) | Send an HTTP OPTIONS request and return the `Response` |
| [PATCH](#patch) | Send an HTTP PATCH request and return the `Response` |
| [POST](#post) | Send an HTTP POST request and return the `Response` |
| [PUT](#put) | Send an HTTP PUT request and return the `Response` |

### DELETE

```robotframework
DELETE    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    retries: int = 0    retry_interval: timedelta = 0:00:01    json: Any = NOT_SET    content: str | bytes | None = None
```

Send an HTTP DELETE request and return the `Response`. A body is optional: `json` or `content`.

**Arguments**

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
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second.
- `json`: A dict or list, sent as JSON with `Content-Type: application/json`. JSON text is checked and sent as written.
- `content`: Text or bytes, sent exactly as given. Set the `Content-Type` in `headers`.

**Examples:**

```robotframework
${resp}=    DELETE    url=/users/42    client=api    expected_status=204
${resp}=    DELETE    url=/orders    client=api    json=${{ {"ids": [1, 2, 3]} }}
```

### GET

```robotframework
GET    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    retries: int = 0    retry_interval: timedelta = 0:00:01
```

Send an HTTP GET request and return the `Response`. GET takes no body: put values in `params`.

**Arguments**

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
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second.

**Examples:**

```robotframework
${resp}=    GET    url=https://api.example.com/users
${resp}=    GET    url=/users    client=api    params=${{ {"page": 2} }}
${resp}=    GET    url=/users/42    client=api    expected_status=200
```

### HEAD

```robotframework
HEAD    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    retries: int = 0    retry_interval: timedelta = 0:00:01
```

Send an HTTP HEAD request and return the `Response`, which has headers and no body.

**Arguments**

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
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second.

**Examples:**

```robotframework
${resp}=    HEAD    url=/files/report.pdf    client=api
Get Response Header    ${resp}    Content-Length    >    0
```

### OPTIONS

```robotframework
OPTIONS    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    retries: int = 0    retry_interval: timedelta = 0:00:01
```

Send an HTTP OPTIONS request and return the `Response`.

**Arguments**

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
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second.

**Examples:**

```robotframework
${resp}=    OPTIONS    url=/users    client=api
Get Response Header    ${resp}    Allow    contains    GET
```

### PATCH

```robotframework
PATCH    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    retries: int = 0    retry_interval: timedelta = 0:00:01    json: Any = NOT_SET    data: dict | None = None    content: str | bytes | None = None    files: dict | list | None = None
```

Send an HTTP PATCH request and return the `Response`. Give one body style: `json`, `data`, `content`, or `files`.

**Arguments**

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
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second.
- `json`: A dict or list, sent as JSON with `Content-Type: application/json`. JSON text is checked and sent as written.
- `data`: A dictionary of form fields, sent as `application/x-www-form-urlencoded`. With `files`, they are sent as multipart fields.
- `content`: Text or bytes, sent exactly as given. Set the `Content-Type` in `headers`.
- `files`: Files to upload as `multipart/form-data`: a dictionary of field to path, `(path, content_type)` or `(filename, bytes, content_type)`. A list of `(field, file)` pairs repeats a field.

**Examples:**

```robotframework
${resp}=    PATCH    url=/users/42    client=api    json=${{ {"email": "new@example.com"} }}
```

### POST

```robotframework
POST    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    retries: int = 0    retry_interval: timedelta = 0:00:01    json: Any = NOT_SET    data: dict | None = None    content: str | bytes | None = None    files: dict | list | None = None
```

Send an HTTP POST request and return the `Response`. Give one body style: `json`, `data`, `content`, or `files`.

**Arguments**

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
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second.
- `json`: A dict or list, sent as JSON with `Content-Type: application/json`. JSON text is checked and sent as written.
- `data`: A dictionary of form fields, sent as `application/x-www-form-urlencoded`. With `files`, they are sent as multipart fields.
- `content`: Text or bytes, sent exactly as given. Set the `Content-Type` in `headers`.
- `files`: Files to upload as `multipart/form-data`: a dictionary of field to path, `(path, content_type)` or `(filename, bytes, content_type)`. A list of `(field, file)` pairs repeats a field.

**Examples:**

```robotframework
${resp}=    POST    url=/users    client=api    json=${{ {"name": "Alice"} }}
${resp}=    POST    url=/login    client=api    data=${{ {"user": "alice", "password": "s3cr3t"} }}
${resp}=    POST    url=/import    client=api    content=id,name\n1,Ada
...    headers=${{ {"Content-Type": "text/csv"} }}
${resp}=    POST    url=/documents    client=api    files=${{ {"file": "report.pdf"} }}
...    data=${{ {"kind": "pdf"} }}    expected_status=201
```

### PUT

```robotframework
PUT    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    retries: int = 0    retry_interval: timedelta = 0:00:01    json: Any = NOT_SET    data: dict | None = None    content: str | bytes | None = None    files: dict | list | None = None
```

Send an HTTP PUT request and return the `Response`. Give one body style: `json`, `data`, `content`, or `files`.

**Arguments**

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
- `retry_interval`: Wait between attempts, as seconds or a Robot time such as `500ms`. Default 1 second.
- `json`: A dict or list, sent as JSON with `Content-Type: application/json`. JSON text is checked and sent as written.
- `data`: A dictionary of form fields, sent as `application/x-www-form-urlencoded`. With `files`, they are sent as multipart fields.
- `content`: Text or bytes, sent exactly as given. Set the `Content-Type` in `headers`.
- `files`: Files to upload as `multipart/form-data`: a dictionary of field to path, `(path, content_type)` or `(filename, bytes, content_type)`. A list of `(field, file)` pairs repeats a field.

**Examples:**

```robotframework
${resp}=    PUT    url=/users/42    client=api    json=${{ {"name": "Alice B"} }}
```

## Getters

| Keyword | Summary |
| --- | --- |
| [Get Redirect Chain](#get-redirect-chain) | Return the redirects that led to a response, then the response itself, and assert on them when an operator is given |
| [Get Response Body](#get-response-body) | Return the response body as text, and assert on it when an operator is given |
| [Get Response Cookie](#get-response-cookie) | Return the value of a named cookie, or `None` if absent, and assert on it when an operator is given |
| [Get Response Header](#get-response-header) | Return the value of a named response header, or `None` if absent, and assert on it when an operator is given |
| [Get Response Header Values](#get-response-header-values) | Return every value of a header that the server sent more than once, in order |
| [Get Response JSON](#get-response-json) | Return the response body parsed as JSON, or one value from it, and assert on it when an operator is given |
| [Get Response Set Cookie](#get-response-set-cookie) | Return a cookie the server set, with its attributes, and assert on it when an operator is given |
| [Get Response Set Cookies](#get-response-set-cookies) | Return every cookie the server set, as a list of dictionaries, and assert on it when an operator is given |
| [Get Response Status](#get-response-status) | Return the HTTP status code as an integer, and assert on it when an operator is given |
| [Get Response Time](#get-response-time) | Return the response time in milliseconds, and assert on it when an operator is given |
| [Get Response XML](#get-response-xml) | Return one value from an XML or SOAP response body, and assert on it when an operator is given |
| [Get SOAP Fault](#get-soap-fault) | Return the SOAP fault in a response, or `None` when there is none, and assert on it when an operator is given |
| [Save Response Body](#save-response-body) | Write the response body to a file, exactly as received, and return the full path |

### Get Redirect Chain

```robotframework
Get Redirect Chain    response: Response    path: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Body

```robotframework
Get Response Body    response: Response    assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Cookie

```robotframework
Get Response Cookie    response: Response    name: str    assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Header

```robotframework
Get Response Header    response: Response    header: str    assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Header Values

```robotframework
Get Response Header Values    response: Response    header: str    assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response JSON

```robotframework
Get Response JSON    response: Response    path: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Set Cookie

```robotframework
Get Response Set Cookie    response: Response    name: str    attribute: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Set Cookies

```robotframework
Get Response Set Cookies    response: Response    path: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Status

```robotframework
Get Response Status    response: Response    assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response Time

```robotframework
Get Response Time    response: Response    assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Get Response XML

```robotframework
Get Response XML    response: Response    path: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None    namespaces: dict[str, str] | None = None    as_list: bool = False
```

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

### Get SOAP Fault

```robotframework
Get SOAP Fault    response: Response    field: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Save Response Body

```robotframework
Save Response Body    response: Response    path: str
```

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

## Assertions

| Keyword | Summary |
| --- | --- |
| [Assert JSON Match](#assert-json-match) | Assert that the response JSON matches an expected value, and list every difference |
| [Assert JSON Schema](#assert-json-schema) | Assert that the response body conforms to a JSON Schema |

### Assert JSON Match

```robotframework
Assert JSON Match    response: Any    expected: Any    path: str =     mode: Literal['subset', 'exact'] = subset    ignore: str | list[str] | None = None    ignore_order: bool = False    tolerance: float = 0.0    message: str | None = None
```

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

### Assert JSON Schema

```robotframework
Assert JSON Schema    response: Response    schema: dict
```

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

## Contract

| Keyword | Summary |
| --- | --- |
| [Assert Response Matches OpenAPI](#assert-response-matches-openapi) | Assert that a response, and the request that produced it, follow the OpenAPI description |
| [Get OpenAPI Operations](#get-openapi-operations) | List the operations in a loaded description, to drive a test for each one |
| [Load OpenAPI Spec](#load-openapi-spec) | Read an OpenAPI 3.0 or 3.1 description so responses can be checked against it |

### Assert Response Matches OpenAPI

```robotframework
Assert Response Matches OpenAPI    response: Response    spec: str = default    check_request: bool = True    message: str | None = None
```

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

### Get OpenAPI Operations

```robotframework
Get OpenAPI Operations    spec: str = default    tag: str | None = None
```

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

### Load OpenAPI Spec

```robotframework
Load OpenAPI Spec    source: Any    name: str = default
```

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

## Retries and Polling

| Keyword | Summary |
| --- | --- |
| [Set Retry Policy](#set-retry-policy) | Set how long every retry and every `Wait Until Response` waits between attempts |
| [Wait Until Response](#wait-until-response) | Send a request again and again until its response is what you are waiting for |

### Set Retry Policy

```robotframework
Set Retry Policy    backoff: float = 1.0    max_interval: timedelta = 0:01:00    jitter: bool = False    retry_after: bool = True
```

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

### Wait Until Response

```robotframework
Wait Until Response    method: str    url: str    what: Literal['status', 'header', 'cookie', 'body', 'json']    assertion_operator: AssertionOperator    assertion_expected: Any = None    path: str =     within: timedelta = 0:01:00    every: timedelta = 0:00:01    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    json: Any = NOT_SET    data: dict | None = None    content: str | bytes | None = None    files: Any = None
```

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

## Pages

| Keyword | Summary |
| --- | --- |
| [Get All Pages](#get-all-pages) | Fetch every page of a list and return all the items together, and assert on them when an operator is given |

### Get All Pages

```robotframework
Get All Pages    url: str    assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None    *    items: str =     style: Literal['link', 'next_url', 'cursor', 'page', 'offset'] = link    next_path: str =     param: str =     size_param: str = limit    page_size: int = 0    start: int | None = None    max_pages: int = 100    max_items: int = 0    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = 2xx
```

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

## Load

| Keyword | Summary |
| --- | --- |
| [Get Rate Limit](#get-rate-limit) | Read what a response says about the rate limit, and assert on it when an operator is given |
| [Send Concurrently](#send-concurrently) | Send the same request many times at the same moment and return every response, in order |
| [Send Requests Concurrently](#send-requests-concurrently) | Send different requests at the same moment and return every response, in order |
| [Set Request Rate](#set-request-rate) | Slow a client down so it stays under a service's rate limit |
| [Summarize Responses](#summarize-responses) | Count statuses and measure times across many responses, and assert on the result when an operator is given |

### Get Rate Limit

```robotframework
Get Rate Limit    response: Response    field: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

### Send Concurrently

```robotframework
Send Concurrently    method: str    url: str    count: int = 10    workers: int = 0    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = ANY    json: Any = NOT_SET    data: dict | None = None    content: str | bytes | None = None    files: Any = None
```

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

### Send Requests Concurrently

```robotframework
Send Requests Concurrently    requests: list[dict]    workers: int = 0
```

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

### Set Request Rate

```robotframework
Set Request Rate    client: str    per_second: float
```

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

### Summarize Responses

```robotframework
Summarize Responses    responses: list[Response]    path: str =     assertion_operator: AssertionOperator | None = None    assertion_expected: Any = None    message: str | None = None
```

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

## Cleanup

| Keyword | Summary |
| --- | --- |
| [Add Cleanup](#add-cleanup) | Write down a request to send later, so the data a test creates is removed again |
| [Clear Cleanups](#clear-cleanups) | Throw away every pending cleanup without sending it, and return how many were dropped |
| [Run Cleanups](#run-cleanups) | Send the requests written down with `Add Cleanup`, newest first, and return how many were sent |

### Add Cleanup

```robotframework
Add Cleanup    method: str    url: str    *    params: dict | None = None    headers: dict | None = None    cookies: dict | None = None    auth: tuple[str, Secret | str] | None = None    timeout: timedelta | dict | None = None    follow_redirects: bool | None = None    client: str | None = None    expected_status: int | str | list[int | str] = 2xx, 404, 410    json: Any = NOT_SET    data: dict | None = None    content: str | bytes | None = None    files: Any = None
```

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

### Clear Cleanups

```robotframework
Clear Cleanups
```

Throw away every pending cleanup without sending it, and return how many were dropped.

Use it when the data is already gone, or when you want to keep it, for example to look at
the data of a failed test.

**Examples:**

```robotframework
# Keep what this test created on the server so you can look at it.
Add Cleanup    method=DELETE    url=/orders/${order_id}    client=api
Clear Cleanups
```

### Run Cleanups

```robotframework
Run Cleanups    scope: Literal['test', 'all'] = test
```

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

## Diagnostics

| Keyword | Summary |
| --- | --- |
| [Clear Trace Headers](#clear-trace-headers) | Stop adding trace headers |
| [Get cURL Command](#get-curl-command) | Return a `curl` command that repeats the request that produced the response |
| [Log Request](#log-request) | Write the request that produced a response to the Robot Framework log |
| [Log Response](#log-response) | Write a structured summary of the response to the Robot Framework log |
| [Mask Sensitive Names](#mask-sensitive-names) | Also mask these names in logs, cURL commands, error messages and HAR files |
| [Set Trace Headers](#set-trace-headers) | Add a new request id and a W3C `traceparent` to every call from now on |

### Clear Trace Headers

```robotframework
Clear Trace Headers
```

Stop adding trace headers.

**Examples:**

```robotframework
Clear Trace Headers
```

### Get cURL Command

```robotframework
Get cURL Command    response: Response    unmask_secrets: bool | None = None
```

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

### Log Request

```robotframework
Log Request    response: Response    log_body: bool = True    max_body_length: int = 2000    unmask_secrets: bool | None = None
```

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

### Log Response

```robotframework
Log Response    response: Response    log_body: bool = True    max_body_length: int = 2000    unmask_secrets: bool | None = None
```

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

### Mask Sensitive Names

```robotframework
Mask Sensitive Names    *names: str    reset: bool = False
```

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

### Set Trace Headers

```robotframework
Set Trace Headers    request_id_header: str | None = X-Request-ID    traceparent: bool = True
```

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

## Recording

| Keyword | Summary |
| --- | --- |
| [Start HAR Recording](#start-har-recording) | Record RFHTTPX requests to a unique HAR 1.2 file under Robot's output directory |
| [Stop HAR Recording](#stop-har-recording) | Finish recording and return the HAR path |

### Start HAR Recording

```robotframework
Start HAR Recording    filename: str =     include_bodies: bool = False    max_body_bytes: int = 65536    unmask_secrets: bool | None = None
```

Record RFHTTPX requests to a unique HAR 1.2 file under Robot's output directory.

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

### Stop HAR Recording

```robotframework
Stop HAR Recording
```

Finish recording and return the HAR path. Existing recordings are retained.

**Examples:**

```robotframework
${har}=    Stop HAR Recording
```
