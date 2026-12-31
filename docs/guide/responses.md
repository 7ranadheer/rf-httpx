# Responses and assertions

Read a response, assert on it, and retry or poll until it is right.
{ .lead }

## Read and assert on the response

A request returns the response. Read it with a getter keyword, or use its attributes directly. A getter returns the value and, when you give it an operator, also asserts on it, as the Browser library does.

```robotframework
Get Response Status    ${resp}    ==    201
Get Response Header    ${resp}    Content-Type    contains    application/json
Get Response Cookie    ${resp}    session    starts    eyJ
Get Response Time      ${resp}    <=    500
Get Response Body      ${resp}    contains    Order accepted
Get Response JSON      ${resp}    items[0].id    >    0
${id}=     Get Response JSON    response=${resp}    path=id
${all}=    Get Response JSON    response=${resp}
```

| Getter | Returns |
| --- | --- |
| `Get Response Status` | The status code, as an integer. |
| `Get Response Header` | A header value, or `None` when it is absent. The name is not case sensitive. |
| `Get Response Cookie` | A cookie value from the response, or `None`. |
| `Get Response Time` | The time the call took, in milliseconds. |
| `Get Response Body` | The body as text. |
| `Get Response JSON` | The body parsed as JSON, or the one value a JMESPath expression selects. |

**Operators.** Pass the operator, then the expected value. Without an operator nothing is asserted.

| Operator | Meaning |
| --- | --- |
| `==` or `equal`, `!=` or `inequal` | Equal, not equal. |
| `<`, `>`, `<=`, `>=` | Numeric comparison. |
| `contains` or `*=`, `not contains` | The text or list contains the value, or not. |
| `starts` or `^=`, `ends` or `$=` | The text starts or ends with the value. |
| `matches` or `$` | The text matches a regular expression. |
| `validate` | A Python expression about the value, written with `value`, such as `value > 3 and value < 10`. |
| `then` | Passes the value to an expression and returns the result. |

Text you write is converted to the type of the value found. `Get Response JSON    ${resp}    qty    ==    3` matches the number 3, and `ok    ==    true` matches the boolean. Pass `message=` to replace the default failure text.

**JSON paths** are [JMESPath](https://jmespath.org/) expressions, the same as RFJSON's `Query JSON`: `name`, `items[0].id`, `users[?role == 'admin']`, `length(items)`. A path that matches nothing returns `None`. A path that is not valid is an error that names it. A body that is not JSON is an error that names the status, so a 502 page does not look like a mistake in your path.

**Response attributes** work with Robot's `BuiltIn` keywords when you prefer them:

| Attribute | Value |
| --- | --- |
| `${resp.status_code}`, `${resp.reason_phrase}` | `200`, `OK` |
| `${resp.is_success}`, `${resp.is_redirect}`, `${resp.is_client_error}`, `${resp.is_server_error}` | Booleans for the status class. |
| `${resp.headers}[Content-Type]`, `${resp.cookies}` | Headers and cookies. |
| `${resp.text}`, `${resp.content}`, `${resp.json()}` | The body as text, as bytes, and parsed. |
| `${resp.url}`, `${resp.history}`, `${resp.http_version}` | The final URL, the redirect hops that led to it, and the protocol. |

**Whole responses.** The getters above read one value. These read what is easy to miss:

| Need | How |
| --- | --- |
| Every value of a repeated header | `Get Response Header Values    response=${resp}    header=Link`. `Get Response Header` joins them with a comma. |
| A cookie with its flags | `Get Response Set Cookie    ${resp}    sid    http_only    ==    ${TRUE}`. Fields: `value`, `domain`, `path`, `expires`, `max_age`, `secure`, `http_only`, `same_site`. |
| Every cookie lacking a flag | `Get Response Set Cookies    ${resp}    [?!secure].name    ==    ${{ [] }}` (JMESPath over the list). |
| The path a request took | `GET    url=/old    follow_redirects=${TRUE}`, then `Get Redirect Chain    ${resp}    [*].status    ==    ${{ [301, 200] }}`. Each hop has `status`, `url` and `location`. |
| A downloaded file | `Save Response Body    response=${resp}    path=${OUTPUT DIR}/report.pdf` writes the bytes as received and returns the path. |

**XML and SOAP.** `Get Response XML` reads an XML body the way `Get Response JSON` reads JSON:

```robotframework
${resp}=    POST    url=/soap    client=api    content=${envelope}
...    headers=${{ {"Content-Type": "text/xml", "SOAPAction": "urn:GetUser"} }}
Get Response XML    ${resp}    Body/GetUserResponse/Name    ==    Alice
Get Response XML    ${resp}    //Role/@id    ==    ${{ ["r1", "r2"] }}
Get SOAP Fault      ${resp}    reason    contains    Invalid account
```

| Need | How |
| --- | --- |
| An element's text | `Body/GetUserResponse/Name`. A path starts at the root element; `Envelope/Body/...` and `//Name` also work. |
| An attribute | end the path with `/@id`, or `order/@id` |
| The n-th or a matching element | `line[2]`, `line[@sku='A1']` |
| Namespaces | prefixes are ignored by default, so `Body` matches `soap:Body` whatever prefix the service picked. Pass `namespaces=${map}` to match prefixes exactly. |
| A count | `//line    validate    len(value) == 2    as_list=${TRUE}` |
| A whole element | an element with attributes or children is a dictionary (`@attribute`, `#text`, children), the same shape `RFXML` uses |
| A SOAP 1.1 or 1.2 fault | `Get SOAP Fault` gives `code`, `reason` and `detail`, or `None`. Services send a fault with status 500, so check the status too. |

Values are text, so compare numbers with `validate    int(value) >= 18`. A nothing-found path returns `None`. Bodies that declare XML entities are refused. For a SOAP call, `POST` the envelope with `content=` and a `Content-Type` of `text/xml` (SOAP 1.1, plus `SOAPAction`) or `application/soap+xml` (SOAP 1.2).

**OpenAPI contract.** Load the API's description once, then check any response against it. The operation is found from the request, so you do not name it:

```robotframework
Suite Setup    Load OpenAPI Spec    source=${CURDIR}/openapi.yaml

Get A Pet Follows The Contract
    ${resp}=    GET    url=/pets/42    client=api
    Assert Response Matches OpenAPI    response=${resp}
```

| The check fails when | Example report line |
| --- | --- |
| The method and path are not in the description | `GET /v1/pet is not in the OpenAPI description 'default'. Closest in the description: GET /pets` |
| The status is not documented | `status 500 is not documented for POST (documented: 201, 204)` |
| The body breaks the schema | `response body $[0].id: '1' is not of type 'integer'` |
| The content type is not documented | `response content type 'text/html' is not documented for 200` |
| A documented header is missing or the wrong type | `response header 'X-Total' is required but missing` |
| The request breaks the description | `request body $: 'price' is a required property`, `request query 'limit': 1000 is greater than the maximum of 100` |

It reads OpenAPI 3.0 (`nullable`) and 3.1 from a file (JSON or YAML), a URL, text or a dictionary. Statuses match exactly, as `2XX` ranges or as `default`; paths match templates such as `/pets/{id}` and the base path of `servers`. References must stay inside the file (`#/components/...`), and Swagger 2.0 is not supported. Non-JSON bodies are checked for content type only. A body where the description documents none is reported. `check_request=${FALSE}` checks the response alone. `Get OpenAPI Operations` lists every operation (optionally by `tag`) so a test can loop over the whole API. Values under keys that look secret are masked in the report.

**Contracts.** `Assert JSON Schema    response=${resp}    schema=${schema}` checks the shape of the body against a JSON Schema dictionary, and names the path and the problem when it differs. It catches a field that changes type or disappears while the status stays 200.

**Comparing a whole body.** `Assert JSON Match    response=${resp}    expected=${expected}` checks the body against an expected dictionary or list and lists every difference with its path, not just the first.

| Need | How |
| --- | --- |
| The response may carry more than I list | the default, `mode=subset` |
| Fail on a key I did not list | `mode=exact` |
| Skip values the server makes up | `ignore=id`, `ignore=items[*].createdAt` or `ignore=**.etag` (`*` is one key or index, `**` is any depth) |
| Items arrive in any order | `ignore_order=${TRUE}` |
| Prices and ratios | `tolerance=0.01` |
| Part of the body | `path=items` (JMESPath, as in `Get Response JSON`) |
| A value of a kind, not an exact value | `<any>`, `<string>`, `<number>`, `<integer>`, `<boolean>`, `<array>`, `<object>`, `<uuid>`, `<datetime>`, `<date>`, `<regex:A-\d+>`, or `<missing>` for a key that must be absent |

```robotframework
VAR    &{expected}    name=Alice    id=<uuid>    created=<datetime>    role=admin
Assert JSON Match    response=${resp}    expected=${expected}

${page}=    Evaluate    json.loads(pathlib.Path("data/orders.json").read_text())    modules=json, pathlib
Assert JSON Match    response=${resp}    expected=${page}    mode=exact    ignore=items[*].updatedAt    ignore_order=${TRUE}
```

A failure reads `$.items[1].price: expected 25, got 30`, one line for each difference (the first 20 are shown). Arrays must have the same length unless `ignore_order` is on; with `ignore_order` in `subset` mode the response may hold extra items. Values under keys such as `password` or `token` are masked in the report. The keyword accepts an already parsed value too, so it works on the result of `Get Response JSON`.

A getter needs the response itself. Passing `${resp.json()}` or `${resp.text}` is an error that says which value to pass instead.

## Status checks, retries and polling

A call accepts any status by default, so a 404 or 500 is a response you can assert on. That keeps negative tests simple. Use `expected_status` where a wrong status makes the rest of the test pointless.

| `expected_status` | Accepts |
| --- | --- |
| `200` | That status only. |
| `2xx` | Any status in a class (`1xx` to `5xx`). |
| `200-299` | An inclusive range. |
| `200, 404` or a list | Any of several. |
| `ANY` | Everything. This is the default. |

A call that does not match fails at once with the method, URL, status and the start of the body in the message. Credential fields in a JSON body are masked there.

```text
GET https://api.example.com/orders returned 500 Internal Server Error, expected 2xx.
Body: {"error": "database unavailable"}
```

**Retries.** `retries=3` makes up to three more attempts after the first, so four in all. An attempt fails on a connection error, a timeout, or a status that does not match `expected_status`. A status is only retried when you set `expected_status`; with the default `ANY` only connection errors and timeouts are retried. `retry_interval` is the wait between attempts, as seconds or a Robot time such as `500ms`, and defaults to one second. Each retry is logged as a warning, and a body or file is sent again in full.

```robotframework
# Ride out a brief network failure
${resp}=    GET    url=/health    client=api    retries=2

# Retry a read that fails with a 5xx: up to 3 more tries, 2 seconds apart
${resp}=    GET    url=/report    client=api    expected_status=2xx    retries=3    retry_interval=2s
```

When the last attempt fails, the error says so: `returned 503 ... on attempt 4`, or `failed to connect (attempt 4)`.

**How long a retry waits.** By default every wait is `retry_interval`. If the server sends a `Retry-After` header, as a 429 or 503 usually does, the call waits that long instead, up to 60 seconds. `Set Retry Policy` changes the rules for every retry and every wait that follows.

```robotframework
Set Retry Policy    backoff=2    max_interval=30s    jitter=${TRUE}
```

| Argument | Effect |
| --- | --- |
| `backoff=2` | Each wait is twice the one before: 1s, 2s, 4s and so on. `1` (default) keeps it fixed. |
| `max_interval=30s` | No single wait is longer than this. Default 60 seconds. |
| `jitter=${TRUE}` | Each wait is a random 50 to 100 percent of its time, so many clients do not retry in step. |
| `retry_after=${FALSE}` | Ignore `Retry-After` headers. On by default. |

The log line of each retry shows why the wait was chosen: `Retrying in 2000 ms (backoff x2)` or `(server asked for 3s (Retry-After))`. `Set Retry Policy` with no arguments puts the defaults back.

**Wait until the answer changes.** A retry repeats a call that failed. A result that is not ready yet is not a failure, so use `Wait Until Response`. It sends the request again and again until the response passes a check, and returns that response.

```robotframework
${job}=    POST    url=/jobs    client=api    json=${payload}    expected_status=202
${id}=     Get Response JSON    response=${job}    path=id

${done}=    Wait Until Response    GET    /jobs/${id}    json    ==    DONE
...    path=status    client=api    within=2 min    every=5s
Get Response JSON    ${done}    result.total    >    0
```

`what` says what to check: `status`, `header`, `cookie`, `body` or `json`. `path` names the header or cookie, or gives a JMESPath for `json`. The operators are the ones the getters use, including `validate`. `within` is how long to keep trying (60 seconds by default) and `every` the wait between attempts (1 second, shaped by `Set Retry Policy`).

| A response that is not ready | Counts as |
| --- | --- |
| A status or body that does not pass the check | Not yet. |
| A status that does not match `expected_status` | Not yet. |
| A timeout, a refused connection, a body that is not JSON yet | Not yet. |
| A missing header, cookie or JSON value | Not yet. |
| An unknown option, a bad `what`, an unknown client | An error at once. |

If `within` passes, the keyword fails and says what it was waiting for, the number of attempts, the last problem and the last response:

```text
[Http] GET /jobs/42 did not become true within 120s (25 attempts).
Waiting for: json status == DONE
Last problem: Response JSON status 'RUNNING' (str) should be 'DONE' (str)
Last response: 200 OK
Body: {"status": "RUNNING"}
```

Every attempt is an ordinary call, so it shows in the log and in a HAR file. `timeout` limits one attempt, not the whole wait. `Wait Until Response` takes the same options as the verbs, such as `params`, `headers`, `json` and `client`, but not `retries`.

> **Tip.**
> A retry repeats the whole request. Retrying a POST that already changed something on the server can create it twice. Retry reads freely, and retry writes only when the API is idempotent.
