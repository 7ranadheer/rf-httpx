# Guide

Send HTTP requests, check response data and keep opt-in HAR evidence with a Robot Framework library built on httpx2.
{ .lead }

| Page | Covers |
| --- | --- |
| [Requests](requests.md) | Methods, bodies, redirects, timeouts, TLS and proxies |
| [Responses and assertions](responses.md) | Getters, inline assertions, status checks, retries and polling |
| [Authentication and secrets](authentication.md) | Bearer, basic, OAuth2, signing, masking |
| [Test workflows](workflows.md) | Pagination, cleanup, concurrency and rate limits |
| [Debugging and evidence](debugging.md) | Logging, HAR recording, error messages, FAQ |
| [Task index](tasks.md) | "I want to..." mapped to the keyword |

## Run your first test

### 1. Before you start

| Need | Details |
| --- | --- |
| Install | `pip install rf-httpx`, see [Install](../get-started.md#install). |
| An API | Any HTTP service you may call. The examples use `https://httpbingo.org`, a public test service, so you can try them without setting anything up. |

### 2. Save the example

Save as `tests/rfhttpx.robot`.

```robotframework
*** Settings ***
Library           RFHTTPX
Suite Setup       RFHTTPX.Create HTTP Client    client=api    base_url=${API_URL}
Suite Teardown    RFHTTPX.Close All HTTP Clients
Test Setup        RFHTTPX.Start HAR Recording
Test Teardown     RFHTTPX.Stop HAR Recording

*** Variables ***
${API_URL}    %{API_URL=https://httpbingo.org}

*** Test Cases ***
Get Request Succeeds
    ${response}=    RFHTTPX.GET    url=/get    client=api
    RFHTTPX.Get Response Status    ${response}    ==    200
    RFHTTPX.Get Response JSON    ${response}    url    contains    /get
```

### 3. Run and inspect

```sh
robot --outputdir results/rfhttpx tests/rfhttpx.robot
```

Expect one passing test and a HAR file under `results/rfhttpx/har/`. Open `results/rfhttpx/log.html` for the keyword steps.

<div class="admonition note" markdown="1">
<p class="admonition-title">Note</p>

An unavailable server is a connection failure, not an application assertion.

</div>


## Calls compared with Python

RFHTTPX is a thin layer over [httpx2](https://pypi.org/project/httpx2/), so the argument names are the ones Python developers already know. A request returns the `httpx2.Response`. Robot's rules decide the rest: named arguments go after the URL, and values typed on the line are converted to the argument's type (`timeout=5s` becomes five seconds, `headers={"X-Id": "7"}` becomes a dictionary).

| Python with httpx2 | Robot Framework with RFHTTPX |
| --- | --- |
| `client.get("/users", params={"page": 2})` | `GET    url=/users    client=api    params={"page": 2}` |
| `client.post("/orders", json={"sku": "A1"})` | `POST    url=/orders    client=api    json=${{ {"sku": "A1"} }}` |
| `client.post("/login", data={"user": "ann"})` | `POST    url=/login    client=api    data={"user": "ann"}` |
| `client.post("/import", content=text, headers={"Content-Type": "text/csv"})` | `POST    url=/import    client=api    content=${text}    headers={"Content-Type": "text/csv"}` |
| `client.post("/up", files={"file": open("a.pdf", "rb")})` | `POST    url=/up    client=api    files={"file": "a.pdf"}` |
| `client.put("/orders/7", json=body)` | `PUT    url=/orders/7    client=api    json=${body}` |
| `client.delete("/orders/7")` | `DELETE    url=/orders/7    client=api` |
| `client.get(url, follow_redirects=True, timeout=5)` | `GET    url=${url}    follow_redirects=${TRUE}    timeout=5s` |
| `assert r.status_code == 200` | `Get Response Status    ${r}    ==    200` |
| `assert r.json()["name"] == "Alice"` | `Get Response JSON    ${r}    name    ==    Alice` |

RFHTTPX adds what httpx2 does not have: `expected_status`, `retries`, `retry_interval`, the inline assertions, secrets, HAR recording and the checks that name the call when an argument is wrong.

## Clients and base URLs

A client is an `httpx2.Client`, which is what RequestsLibrary calls a session, and the name is what you later pass as `client=`. It keeps the base URL, default headers, authentication, cookies and an open connection, so a suite sets them once in Suite Setup and every call reuses them. Name the client on each call with `client=`.

```robotframework
*** Settings ***
Suite Setup       Create HTTP Client    client=api    base_url=https://api.example.com
...                   headers={"Accept": "application/json"}    timeout=60s
Suite Teardown    Close All HTTP Clients

*** Test Cases ***
List Users
    ${resp}=    GET    url=/users    client=api
```

| `Create HTTP Client` argument | Meaning |
| --- | --- |
| `client`, `base_url` | The name you pass as `client=`, and the root URL. A path such as `/users` or `users` is appended to it. The URL must start with `http://` or `https://`. |
| `headers` | Sent on every call. A value may be a Robot `Secret`. A header on a call overrides the same header here. |
| `auth` | `(username, password)` for HTTP Basic. The password may be `$PASSWORD`, `%PASSWORD` or a `Secret`. |
| `verify`, `cert` | TLS settings. See *TLS, certificates and proxies*. |
| `timeout` | The default wait for this client: seconds, a Robot time such as `60s`, or `{"connect": 2, "read": 60}`. 30 seconds when omitted. |
| `proxy` | A proxy URL. |
| `follow_redirects` | Follow redirects on every call of this client. Off by default. |
| `http2` | Use HTTP/2 where the server offers it. |

- **Cookies persist.** A cookie set by one response is sent on the next call of the same client, so a login call keeps a test logged in.
- **A full URL needs no client.** `GET    url=https://example.com/health` works without one. Such a call uses a fresh connection and keeps no cookies.
- **A path without a client is an error** that says to pass `client=` or write the full URL.
- **Several clients** can exist at once, for example `auth` and `shop`. Creating a client under a name that exists replaces the old client and logs a warning.
- **Close clients** in teardown with `Close HTTP Client    client=api` or `Close All HTTP Clients`. A client left open keeps its connection.
