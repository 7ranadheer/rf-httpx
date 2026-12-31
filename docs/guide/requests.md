# Requests

Methods, bodies, redirects, timeouts and TLS.
{ .lead }

## Send a request

There is one keyword per HTTP verb. Every verb takes the same options after the URL, and they are all named arguments.

| Keyword | Takes a body | Typical use |
| --- | --- | --- |
| `GET` | No | Read a resource, search with `params=`. |
| `POST` | `json`, `data`, `content`, `files` | Create a resource, log in, upload a file. |
| `PUT` | `json`, `data`, `content`, `files` | Replace a resource. |
| `PATCH` | `json`, `data`, `content`, `files` | Change part of a resource. |
| `DELETE` | `json`, `content` | Remove a resource. Some APIs take a list of ids in the body. |
| `HEAD` | No | Read headers and the status, without the body. |
| `OPTIONS` | No | Ask which methods a path allows. |

| Option | Meaning |
| --- | --- |
| `params` | Query string, as a dictionary. It is encoded for you: `{"q": "a b&c"}` becomes `?q=a+b%26c`. A list value repeats the name. |
| `headers` | Headers for this call. Values may be a `Secret`. |
| `cookies` | Cookies for this call, as a dictionary. |
| `auth` | `(username, password)` for HTTP Basic on this call only. |
| `timeout` | Seconds, a Robot time such as `5s`, or `{"connect": 2, "read": 10}`. The client's value, or 30 seconds. |
| `follow_redirects` | Follow a redirect to its target. Off by default. |
| `client` | The name the client was created with. |
| `expected_status`, `retries`, `retry_interval` | See *Status checks, retries and polling*. |

GET, HEAD and OPTIONS take no body. Passing one is a Robot error, because the keyword has no such argument; put values in `params`.

## Send a request body

POST, PUT and PATCH take one body style. DELETE takes `json` or `content`. Choose the style by what the server expects.

| Argument | Sent as | Content-Type |
| --- | --- | --- |
| `json` (a dict, a list, or JSON text) | JSON | `application/json`, unless you set one. |
| `data` (a dict) | Form fields | `application/x-www-form-urlencoded`. |
| `files` (a dict of field to path), with or without `data` | Multipart | `multipart/form-data`, with a boundary the library adds. |
| `content` (text or bytes) | Exactly as given | None. Set it in `headers`. |

Combining styles, other than `data` with `files`, is an error that names the call.

**JSON.** Pass a dictionary or list, or JSON text. A dictionary built in the suite is serialised for you; text is checked to be valid JSON and sent as written, which suits payloads read from a file.

```robotframework
${resp}=    POST    url=/orders    client=api    json=${{ {"sku": "A1", "qty": 2} }}
${text}=    Get File    payloads/order.json
${resp}=    POST    url=/orders    client=api    json=${text}
${resp}=    POST    url=/orders    client=api    json={"sku": "A1", "qty": 2}
```

`json=${NONE}` sends the JSON value `null`. Leaving `json` out sends no body.

**Form fields.** `data` is a dictionary. A list value repeats the field.

```robotframework
${resp}=    POST    url=/login    client=api    data={"user": "ann", "password": "s3cr3t"}
```

**Raw content.** Use `content` for text or bytes that are not JSON or form fields, such as CSV or XML, and say what it is in `headers`.

```robotframework
${resp}=    POST    url=/import    client=api    content=id,name\n1,Ada
...    headers={"Content-Type": "text/csv"}
```

**Files.** `files` is a dictionary of form field to file. Give a path, a `(path, content_type)` pair, or an in-memory `(filename, bytes, content_type)`. For one field sent several times, give a list of `(field, file)` pairs. `data` adds ordinary form fields to the same upload.

```robotframework
${resp}=    POST    url=/documents    client=api    files={"file": "report.pdf"}
...    data={"kind": "pdf"}    expected_status=201
${resp}=    POST    url=/documents    client=api    files=${{ {"file": ("note.txt", b"hello", "text/plain")} }}
${resp}=    POST    url=/gallery    client=api    files=${{ [("img", "a.png"), ("img", "b.png")] }}
```

The library opens each file for one attempt and closes it, and a retry sends the file again from the start. A file that does not exist is an error that names the field and the path, and nothing is sent. Do not set a `multipart/form-data` Content-Type yourself: the boundary would be lost, so the library refuses it.

**SOAP and XML.** SOAP is XML text sent with POST. Send the envelope as `content` with the headers the service expects, then read the reply, for example with Robot's own XML library.

```robotframework
${resp}=    POST    url=/PriceService    client=soap    content=${envelope}
...    headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": "GetPrice"}
${price}=    Query XML String    ${resp.text}    Envelope.Body.GetPriceResponse.Price
```

RFHTTPX does not read WSDL files or sign messages. A fault comes back as an ordinary response, usually with status 500, that you check with RFXML.

## Redirects and timeouts

**Redirects are not followed by default.** A `301` or `302` comes back as the response, so a test can assert that a page redirects and where to.

```robotframework
${resp}=    GET    url=/old    client=api
Get Response Status    ${resp}    ==    301
Get Response Header    ${resp}    Location    ==    /new

${resp}=    GET    url=/old    client=api    follow_redirects=${TRUE}
Get Response Status    ${resp}    ==    200
```

Set `follow_redirects=${TRUE}` on a client to follow redirects on all of its calls, and `follow_redirects=${FALSE}` on a call to decline for that call. After following, `${resp.history}` lists the hops. A redirect loop is an error.

**Timeouts.** A call waits at most 30 seconds. Pass a number of seconds, a Robot time, or a dictionary to set the limit for connecting, writing, reading and waiting for a free connection separately.

```robotframework
${resp}=    GET    url=/report    client=api    timeout=120s
${resp}=    GET    url=/report    client=api    timeout={"connect": 2, "read": 120}
```

| Dictionary key | Limit on |
| --- | --- |
| `connect` | Opening the connection. |
| `read` | Waiting for the server to send data. This is the one that matters for a slow report. |
| `write` | Sending the request. |
| `pool` | Waiting for a free connection. |
| `timeout` | The default for the keys you leave out. |

A timeout raises `TimeoutError` with the limit in the message. It is a connection failure, not an assertion on the application.

## TLS, certificates and proxies

- **Verification** uses the operating system's trust store, so a certificate authority your company installed on the machine is trusted without more setup.
- **A private authority** that is not installed: `Create HTTP Client    client=api    base_url=${URL}    verify=/path/to/ca.pem`.
- **Switching verification off** for a test environment: `verify=${FALSE}`. Do not do this against a real service.
- **Client certificates** for mutual TLS: `cert=/path/to/client.pem`, or `cert=('/path/client.crt', '/path/client.key')`.
- **Proxies:** `proxy=http://proxy.example.com:8080` on the client. When you pass none, the `HTTP_PROXY`, `HTTPS_PROXY` and `NO_PROXY` environment variables apply.
- **HTTP/2:** `http2=${TRUE}` on the client uses it where the server offers it. `${resp.http_version}` shows what was used.

A TLS failure is a connection error that says to check the host, port, DNS and TLS or proxy setup.
