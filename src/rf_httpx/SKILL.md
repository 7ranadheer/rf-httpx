---
name: rfhttpx
description: Use when writing, editing, or reviewing Robot Framework API tests that import the RFHTTPX library — HTTP clients, GET/POST/PUT/PATCH/DELETE calls, JSON body/query assertions, auth, and schema checks. Trigger on ".robot"/".resource" files that use "Library RFHTTPX", or when asked to automate a REST API test.
---

# RFHTTPX API Testing

RFHTTPX is a Robot Framework library for REST API testing, built on
`httpx2`. One keyword per HTTP verb; the arguments are httpx's own (`json`, `data`,
`content`, `files`, `params`, `headers`, `cookies`, `auth`, `timeout`, `follow_redirects`).
Follow these conventions so generated tests are correct on the first try.

## 1. Client setup

Create a client once, in `Suite Setup`, and name it with `client=` on each call:

```robotframework
Suite Setup       Create HTTP Client    client=api    base_url=${BASE_URL}
Suite Teardown    Close All HTTP Clients
```

Authenticated client:

```robotframework
Suite Setup    Run Keywords
...    Create HTTP Client    client=api    base_url=${BASE_URL}
...    AND    Set Bearer Token    client=api    token=$API_TOKEN
```

`$API_TOKEN` (no braces) keeps the value out of the log. A call with a full URL needs no
client: `GET    url=https://example.com/health`.

## 2. Request bodies: one style per call

POST, PUT and PATCH take one of `json=`, `data=`, `content=` or `files=`. DELETE takes `json=`
or `content=`. GET, HEAD and OPTIONS take none: use `params=`.

| Argument | Sent as | Content-Type |
| --- | --- | --- |
| `json=` (dict, list, or JSON text) | JSON | `application/json`, added for you |
| `data=` (dict) | form fields | `application/x-www-form-urlencoded` |
| `files=` (and optionally `data=`) | multipart | `multipart/form-data`, boundary added for you |
| `content=` (text or bytes) | exactly as given | none: set it in `headers=` |

```robotframework
${resp}=    POST    url=/users    client=api    json=${{ {"name": "Alice"} }}
${resp}=    POST    url=/login    client=api    data=${{ {"user": "alice", "password": "s3cr3t"} }}
${resp}=    POST    url=/import   client=api    content=id,name\n1,Ada
...    headers=${{ {"Content-Type": "text/csv"} }}
${resp}=    POST    url=/documents    client=api    files=${{ {"file": "report.pdf"} }}
...    data=${{ {"kind": "pdf"} }}
```

Mixing styles (other than `data=` with `files=`) is an error that names the call. Do not set a
`multipart/form-data` Content-Type yourself: the library adds the boundary.

`json=` takes a real object (`${body}` built with `Create Dictionary`, or `${{ {...} }}`) or
JSON text, which is checked and sent as written. For a body that is not JSON use `content=`.

## 3. Verbs

```robotframework
${resp}=    GET       url=/users/1    client=api
${resp}=    GET       url=/users      client=api    params=${{ {"page": 2, "limit": 10} }}
${resp}=    POST      url=/users      client=api    json=${body}
${resp}=    PUT       url=/users/1    client=api    json=${updated}
${resp}=    PATCH     url=/users/1    client=api    json=${partial}
${resp}=    DELETE    url=/users/1    client=api    expected_status=204
```

## 4. Status checks, retries, redirects

- Any status is accepted by default, so a 404 is a response you can assert on.
- `expected_status=2xx` (or `200`, `200-299`, `200, 404`, a list) fails the call at once, with the
  response body in the message. Use it where a wrong status makes the rest of the test pointless.
- `retries=3` makes up to three more attempts after a connection error, a timeout, or a status
  that does not match `expected_status`. `retry_interval=500ms` sets the wait (default 1s).
  A `Retry-After` header on a response sets the wait. `Set Retry Policy    backoff=2    jitter=${TRUE}`
  changes every retry's waits.
- A result that is not ready yet is not a failure. Do not poll with `retries`; use
  `Wait Until Response    GET    /jobs/${id}    json    ==    DONE    path=status    client=api    within=2 min    every=5s`
  (`what` is `status`, `header`, `cookie`, `body` or `json`; it returns the response that passed).
- Redirects are **not** followed by default, so a 301 can be asserted. Pass
  `follow_redirects=${TRUE}` on the call or the client to follow them.
- A call waits at most 30 seconds. `timeout=5s`, or `timeout=${{ {"connect": 2, "read": 60} }}`.

## 5. Assertion patterns

The getters assert inline when you give an operator, as in the Browser library, and always
return the value:

```robotframework
Get Response Status    ${resp}    ==    200
Get Response Header    ${resp}    Content-Type    contains    application/json
Get Response Time      ${resp}    <=    500
Get Response Body      ${resp}    contains    Order accepted
Get Response JSON      ${resp}    name    ==    Alice
Get Response JSON      ${resp}    items[0].id    >    0
${id}=    Get Response JSON    response=${resp}    path=id
${all}=   Get Response JSON    response=${resp}
```

`Get Response JSON` takes a JMESPath expression. Text
expectations are converted to the type of the value found, so `== 3` matches the number 3.
A plain attribute works too: `Should Be Equal As Integers    ${resp.status_code}    200`.

Schema (contract) checks have no inline form:

```robotframework
${schema}=    Evaluate    json.loads(pathlib.Path(r"${EXECDIR}/data/schemas/user.json").read_text())    modules=json, pathlib
Assert JSON Schema    response=${resp}    schema=${schema}
```

To compare a whole body, use `Assert JSON Match` (see the guide). It defaults to `mode=subset`, so extra
fields in the response are fine; add `mode=exact` to forbid them, `ignore=id` or `ignore=items[*].updatedAt`
for values the server makes up, `ignore_order=${TRUE}` for arrays, `tolerance=0.01` for prices, and
placeholders such as `<uuid>`, `<datetime>`, `<any>` or `<regex:...>` in the expected value:

```robotframework
VAR    &{expected}    name=Alice    id=<uuid>
Assert JSON Match    response=${resp}    expected=${expected}    ignore=createdAt
```

For security checks on cookies use `Get Response Set Cookie    ${resp}    sid    http_only    ==    ${TRUE}`
(also `secure`, `same_site`, `max_age`); `Get Response Header Values` returns a repeated header as a list;
`Get Redirect Chain` shows each hop when the call used `follow_redirects=${TRUE}`; `Save Response Body`
writes a download to a file.

When the API has an OpenAPI description, check responses against it instead of writing schemas by hand:

```robotframework
Load OpenAPI Spec    source=${CURDIR}/openapi.yaml
${resp}=    GET    url=/pets/42    client=api
Assert Response Matches OpenAPI    response=${resp}
```

It finds the operation from the request, checks status, headers, content type and body (and the request
too unless `check_request=${FALSE}`), and lists every problem. Only `#/` references and OpenAPI 3.0/3.1 work.

For XML and SOAP bodies use `Get Response XML` (`Body/GetUserResponse/Name`, `//line[@sku='A1']`,
`order/@id`; namespace prefixes are ignored, `as_list=${TRUE}` to count) and `Get SOAP Fault` (`code`,
`reason`, `detail`). `Get Response JSON` is for JSON bodies only.

To test a race or a rate limit, send requests together instead of in a loop:

```robotframework
${resps}=    Send Concurrently    method=POST    url=/orders/42/pay    count=5    client=api    json=${payment}
Summarize Responses    ${resps}    by_class."2xx"    ==    1
Get Rate Limit    ${resps}[0]    remaining    >=    0
```

`Send Requests Concurrently` races different requests. `Set Request Rate    client=api    per_second=5` keeps a long suite
under a limit. Keep counts modest (tens, not thousands); this is not a load-testing tool.

For a whole list use `Get All Pages    url=/users    client=api    items=data    style=cursor    next_path=meta.next`
(`link`, `next_url`, `cursor`, `page`, `offset`) instead of a loop. Remove what a test creates with
`Add Cleanup    method=DELETE    url=/users/${id}    client=api` right after creating it, and `[Teardown]    Run Cleanups`;
cleanups run newest first and a 404 counts as already gone.

Soft assertions use RF's own `robot:continue-on-failure` tag on the whole test.

### Debugging a failing call

- `Log Request    response=${resp}` and `Log Response    response=${resp}` show both sides; credentials are masked.
- `Get cURL Command    response=${resp}` returns a masked `curl` command that repeats the request. A failed status check or getter assertion already writes one to the log ("Reproduce with"). `unmask_secrets=${TRUE}` (on `Log Request`, `Log Response`, `Get cURL Command`, `Start HAR Recording`, or `Library    RFHTTPX    unmask_secrets=${TRUE}`) shows real credentials for debugging. Never commit it or use it in a shared log; on CI the library switch is ignored.
- `Set Trace Headers` (in Suite Setup) adds `X-Request-ID` and `traceparent` to every call so the service team can find it. `Clear Trace Headers` stops it.
- `Mask Sensitive Names    X-Tenant-Key    national_id` masks the service's own secret fields everywhere.

## 6. API resource template (atomic calls, no assertions)

```robotframework
*** Settings ***
Documentation    Atomic HTTP calls for {Domain}. No assertions.
Library          RFHTTPX

*** Variables ***
${USERS_BASE}    /api/v1/users

*** Keywords ***
Get User By ID
    [Arguments]    ${id}
    ${resp}=    GET    url=${USERS_BASE}/${id}    client=api
    RETURN    ${resp}

Create User
    [Arguments]    ${name}    ${email}    ${role}=viewer
    ${body}=    Create Dictionary    name=${name}    email=${email}    role=${role}
    ${resp}=    POST    url=${USERS_BASE}    client=api    json=${body}
    RETURN    ${resp}
```

Keep assertions out of the resource file: assert only in the test file.

## 7. Test file: cover negative and auth cases, not just the happy path

```robotframework
*** Settings ***
Documentation     API tests for {Domain}. All assertions here.
Resource          ${EXECDIR}/resources/commons.resource
Suite Setup       Run Keywords
...               Create HTTP Client    client=api    base_url=${BASE_URL}
...               AND    Set Bearer Token    client=api    token=$API_TOKEN
Suite Teardown    Close All HTTP Clients
Test Timeout      1 minute

*** Test Cases ***
GET User Returns 200
    [Tags]    smoke    users    api
    ${resp}=    Get User By ID    ${VALID_USER_ID}
    Get Response Status    ${resp}    ==    200
    Get Response JSON      ${resp}    id    ==    ${VALID_USER_ID}

POST User Returns 201
    [Tags]    smoke    users    api
    ${resp}=    Create User    New User    new_${EPOCH}@test.local
    Get Response Status    ${resp}    ==    201
    ${id}=    Get Response JSON    response=${resp}    path=id
    Delete User    ${id}                                     # cleanup

GET Non-Existent User Returns 404
    [Tags]    negative    users    api
    ${resp}=    Get User By ID    nonexistent_xyz_${EPOCH}
    Get Response Status    ${resp}    ==    404

POST Without Auth Returns 401
    [Tags]    negative    security    api
    Clear Client Auth    client=api
    ${resp}=    Create User    Test    test@test.local
    Get Response Status    ${resp}    ==    401
    Set Bearer Token    client=api    token=$API_TOKEN                    # restore for cleanup
```

## 8. Common pitfalls

- For OAuth2 use `Set OAuth2 Auth    client=api    token_url=/oauth/token    client_id=$CLIENT_ID    client_secret=$CLIENT_SECRET` once; the token is fetched, renewed and replaced after a 401 on its own. Do not copy tokens by hand. Pass secrets as `$NAME` so they stay out of the log. `Set AWS SigV4 Auth` and `Set HMAC Signing` sign every call on the client; `Clear Client Auth` removes any of them.
- Arguments typed as dictionaries (`params=`, `headers=`, `cookies=`, `data=`, `files=`) accept
  inline text such as `headers={"X-Id": "7"}`, which Robot converts. `json=` is different: text
  given to it is sent as written (and must be valid JSON), so `json={"name": "Alice"}` works
  and `json=name=Alice` is an error. For a real object use a variable or `${{ {...} }}`.
- A path such as `/users` needs `client=api`. A full URL does not.
- `body=`, `allow_redirects=`, `Upload File` and `Request With Retry` no longer exist: use
  `json=`/`content=`, `follow_redirects=`, `files=` and `retries=`.
- Pass the response itself to the getters (`Get Response Status    response=${resp}`), not `${resp.json()}`.
- Client `base_url` must start with `http://` or `https://`.
- Set `Suite Teardown    Close All HTTP Clients`: leaked clients leak connections.
- A redirect comes back as the response (301, 302) unless you follow it.

## Discovering the full keyword set

- `robotcode libdoc RFHTTPX list` (or `python -m robot.libdoc RFHTTPX list`) lists every
  available keyword.
