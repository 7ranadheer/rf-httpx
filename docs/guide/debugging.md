# Debugging and evidence

Log a call, record HAR evidence, and decode error messages.
{ .lead }

## Logging and debugging a call

**What is logged by default.** Every call writes one line: method, full URL, status and the time in milliseconds. A call that fails the `expected_status` check, times out or cannot connect raises an error that names the method and URL.

**See both sides of a call.**

```robotframework
${resp}=    POST    url=/orders    client=api    json=${order}
Log Request     response=${resp}
Log Response    response=${resp}
```

`Log Request` shows the request as it was sent, including the headers the client and the library added. `Log Response` shows the URL, status, time, headers and body. Use `log_body=${FALSE}` for a body you know is sensitive, and `max_body_length=` to shorten a long one. A multipart upload shows its headers but never its files.

**Repeat a request by hand.** `Get cURL Command` returns a `curl` command for the request behind a response.

```robotframework
${curl}=    Get cURL Command    response=${resp}
Log    ${curl}
```

Credentials are masked, so the command is safe to paste into a ticket. Put the real values in before you run it. `unmask_secrets=${TRUE}` returns the real values for a command you will run yourself: do not log, attach or share that one. A multipart upload is not reproduced and a comment says so.

**A failure explains itself.** When a call fails its `expected_status` check, or a getter or `Assert JSON Schema` fails, the log gets a line starting "Reproduce with" and the same masked command. Open the failed step in `log.html` and copy it.

**Find the call in the service's logs.** `Set Trace Headers` adds a new random `X-Request-ID` and a W3C `traceparent` to every call that follows, and the log line of each call shows them. Give those ids to the team that runs the service. A header you set on the call yourself is never replaced, and a retry keeps the ids of its call. `Clear Trace Headers` stops it.

```robotframework
Set Trace Headers
Set Trace Headers    request_id_header=X-Correlation-ID    traceparent=${FALSE}
```

**Mask what is secret in your service.** Credentials with common names (`password`, `token`, `authorization`, `cookie`, API keys and similar) are always masked, in the log, in cURL commands, in error messages and in HAR files, by the same rules. `Mask Sensitive Names` adds your own.

```robotframework
Mask Sensitive Names    X-Tenant-Key    national_id
```

A name matches a header, a query parameter, a form field or a JSON field, ignoring case, spaces, dashes and underscores. `Mask Sensitive Names    reset=${TRUE}` forgets them again. Masking works on names, so a credential under an unlisted name is not caught, and a non-JSON body is shown as it is.

**Unmask secrets while you debug.** Masking hides the very value you need when a login or a signature fails. Pass `unmask_secrets=${TRUE}` to show the real credentials for one call:

```robotframework
Log Request     response=${resp}    unmask_secrets=${TRUE}
Log Response    response=${resp}    unmask_secrets=${TRUE}
${curl}=    Get cURL Command    response=${resp}    unmask_secrets=${TRUE}
${har}=     Start HAR Recording    filename=debug.har    unmask_secrets=${TRUE}
```

To unmask everything in a run, import the library with the argument or set an environment variable. The log, the cURL commands, the "Reproduce with" hint and HAR files then hold real values:

```robotframework
Library    RFHTTPX    unmask_secrets=${TRUE}
```

```bash
RFHTTPX_UNMASK_SECRETS=true robot tests/
```

A keyword's own `unmask_secrets` always wins over the library setting. Left out, a keyword follows the library, which masks unless you turned it on. Pass `${FALSE}` to keep one call masked in an unmasked run, or `${TRUE}` to unmask one call in a masked run:

```robotframework
Library    RFHTTPX    unmask_secrets=${TRUE}
...
Log Response    response=${resp}    unmask_secrets=${FALSE}    # this one stays masked
```

Every unmasked call and the library switch write a warning to the log. Remember what that means: `log.html`, `output.xml`, the report and any HAR file now contain working credentials, so use a test account and do not share them. On a CI runner (`CI` or `GITLAB_CI` is set) the library switch is ignored, so a debug setting left in a pipeline cannot print real tokens into job logs that many people can read. To allow it there on purpose as well, set `RFHTTPX_UNMASK_IN_CI=true`. The per-call `${TRUE}` is not restricted, so take it out of a test before you commit it.

For the whole story of a failing test, record the traffic with HAR below.

## Record and inspect API traffic

RFHTTPX records its own requests as HAR 1.2. Recording is opt-in and adds no dependencies.

```robotframework
*** Settings ***
Library           RFHTTPX
Suite Setup       Create HTTP Client    client=api    base_url=https://api.example.com
Suite Teardown    Close All HTTP Clients
Test Setup        Start HAR Recording    include_bodies=${TRUE}
Test Teardown     Stop HAR Recording

*** Test Cases ***
Read Health
    ${response}=    GET    url=/health    client=api
    Get Response Status    ${response}    ==    200
```

Run with `robot --outputdir results tests/`. Each test writes one HAR file under `results/har/`; the log holds a `[RFHTTPX HAR]` message with its relative path. Open the file in a browser's network panel or any HAR viewer.

## Capture controls

| Keyword or argument | Behaviour |
| --- | --- |
| `Start HAR Recording` | Start one recording for this RFHTTPX instance; returns its absolute path. |
| `filename=${EMPTY}` | Default: `har/runs/<execution-id>/<suite-name-and-hash>/<test-name-and-hash>/attempt-1.har`, relative to Robot's output directory. Optional filename/subfolders are scoped inside that test directory and receive the attempt suffix. |
| `include_bodies=${FALSE}` | Default: capture metadata only. Set true to include bounded JSON and form bodies. |
| `max_body_bytes=65536` | Per-body limit in bytes, from 1 to 1048576. Larger bodies are omitted, not truncated into invalid JSON. |
| `Stop HAR Recording` | Finish the recording and return its path. Use Test Teardown so it runs after failed assertions. |

Start/stop messages show the recording path and request count in `log.html`, and every recorded request includes a clickable HAR download link. Use **Show detailed log** to see these messages in the report. Multiple recordings in the same test attempt receive `-part-2`, `-part-3`, etc.

Requests are saved atomically after each request, so failures before Stop still leave evidence. Every retry and every redirect hop is its own entry. You can also record suite-wide: start in Suite Setup and stop in Suite Teardown. Report previews associate requests with their exact test; suite-setup requests appear with the suite fixture.

> **Review artifacts before sharing.**
> Authorization, cookies, known API-key/secret headers, secret query parameters and credential-named JSON/form fields are masked. Cookies are omitted as structured values. Bodies may still contain personal or business data. Redaction is a safeguard, not a guarantee that an archive is safe to publish.

## Preview limits and what is not captured

The report embeds the preview, so it works offline and inside an iframe without fetching the HAR or loading a third-party viewer. Previews support up to 500 requests per test and 64 KiB per JSON/form body, from HAR files up to 20 MiB. Other bodies are omitted, and the original HAR remains downloadable.

- Multipart uploads are never read for recording. Binary/HTML/XML bodies are not captured.
- Timings come from the connection's own events: connect, TLS, send, wait and receive. A request that reuses a connection shows connect and TLS as unavailable. DNS is part of connect and is not reported separately.
- Only RFHTTPX calls are captured, not browser traffic or other Python HTTP clients. HAR recording is for diagnostics, not replay.

## Reruns, history and retention

New executions get separate directories. Keep the HAR next to its output XML.

```text
results/
  output.xml
  har/runs/<execution-id>/
    Customer-API-<identity>/
      Read-customer-<identity>/
        attempt-1.har
        attempt-2.har               # only if that test was retried
```

- A test run again by a tool that sets `RF_HAR_ATTEMPT` writes `attempt-2.har` in the same execution directory. Retries made with `retries=` are separate HTTP entries within the same HAR, not new test attempts.
- One `robot` invocation shares one execution ID across its suites. `RF_HAR_EXECUTION_ID` lets a wrapper pick the ID, for example to group several invocations.
- Each execution directory holds a small ownership file (`.rf-har-run.json`) that marks it as written by the library, so a cleanup tool can leave HAR files you put there yourself alone.

## Error messages and what to change

| Message contains | Cause | Change |
| --- | --- | --- |
| `this is a path, not a full URL` | A path such as `/users` with no client. | Add `client=api`, or write the full URL. |
| `No client named` | No client was created under that name, or was deleted. | Call `Create HTTP Client` first. The message lists the names that exist. |
| `cannot be combined` | Two body styles in one call, such as `json=` with `content=`. | Keep one. `data=` may accompany `files=`. |
| `does not send a body` | `json=`, `data=` or similar on GET, HEAD or OPTIONS (a Robot error about an unexpected argument). | Use `params=`, or POST, PUT or PATCH. |
| `json= got text that is not valid JSON` | Text given to `json=` does not parse. | Fix the text. For a body that is not JSON use `content=`. |
| `data= must be a dictionary` | Text given to `data=`. | Pass a dictionary, or use `content=` for text. |
| `remove the Content-Type header` | `multipart/form-data` set by hand with `files=`. | Delete the header; the boundary is added for you. |
| `returned 404 Not Found, expected 2xx` | `expected_status` did not match. | Check the URL, or expect that status. The body is in the message. |
| `failed to connect` | Nothing is listening, DNS failed, or TLS or the proxy failed. | Check the host, port and network. Start the server. |
| `timed out after 30s` | The server took longer than the limit. | Raise `timeout=` on the call or the client. |
| `too many redirects` | A redirect loop with `follow_redirects=${TRUE}`. | Fix the server, or stop following and assert on the redirect. |
| `not valid JSON (the response was 502 ...)` | The body is not JSON, often an error page. | Look at the status first; add `expected_status=2xx`. |
| `needs the response returned by` | A getter was given `${resp.json()}` or `${resp.text}`. | Pass `${resp}`. |
| `unexpected named argument` | A removed or misspelt option such as `body=`, `allow_redirects=` or `verify=` on a call. | `verify`, `cert` and `proxy` belong to `Create HTTP Client`. |

## Questions and troubleshooting

### Will recording capture every network request?

No. RFHTTPX records its own calls, not browser traffic or other HTTP clients. Bodies are excluded by default; enabling them requires reviewing capture and masking rules.

### How do I see the real token or password in the log?

Pass `unmask_secrets=${TRUE}` to `Log Request`, `Log Response`, `Get cURL Command` or `Start HAR Recording`, or turn it on for the whole run with `Library    RFHTTPX    unmask_secrets=${TRUE}` or `RFHTTPX_UNMASK_SECRETS=true`. It is ignored on CI unless `RFHTTPX_UNMASK_IN_CI=true` is also set. Treat the log and HAR file as secret afterwards.

### Can I reuse a response in a later keyword?

Yes. A response is a value: store it in a variable, return it from a user keyword, and pass it to any getter later. Keep atomic calls (which send) in resource files and assertions in the tests, so the same call serves many checks.

### Does a passing example mean my application has passed?

No. Configure the target and independently approved expectations, then run the suite and inspect its actual result.

### Where do I inspect failures and artifacts?

Open Robot's `log.html` and `report.html` for outcomes, and the HAR files under `har/` for the traffic. Review them before sharing.
