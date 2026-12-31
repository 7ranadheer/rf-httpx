# Task index

A named client (RequestsLibrary calls it a session) owns the base URL, common headers and connection settings. A request returns a response that your test reads with a getter keyword or asserts on. End HAR recording in teardown so failed assertions still retain evidence.
{ .lead }

## Clients and requests

| Task | Keyword |
| --- | --- |
| Create a named client reused by later requests | [Create HTTP Client](../keywords.md#create-http-client) |
| Send a GET request | [GET](../keywords.md#get) |
| Send JSON, form fields, raw text or a file | [POST](../keywords.md#post) with `json=`, `data=`, `content=` or `files=` |
| Update or delete a resource | [PUT](../keywords.md#put), [PATCH](../keywords.md#patch), [DELETE](../keywords.md#delete) |
| Check a header or a link without a body | [HEAD](../keywords.md#head), [OPTIONS](../keywords.md#options) |
| Fail a call unless it returns a status such as `2xx` | `expected_status=2xx` on any request |
| Close every client (use in Suite Teardown) | [Close All HTTP Clients](../keywords.md#close-all-http-clients) |

## Assertions on a response

| Task | Keyword |
| --- | --- |
| Assert on a status | [Get Response Status](../keywords.md#get-response-status) |
| Assert on a value in an XML or SOAP body | [Get Response XML](../keywords.md#get-response-xml) |
| Check a SOAP fault | [Get SOAP Fault](../keywords.md#get-soap-fault) |
| Assert on a value in a JSON body | [Get Response JSON](../keywords.md#get-response-json) |
| Assert on a header, a cookie, the body text or the timing | [Get Response Header](../keywords.md#get-response-header), [Get Response Cookie](../keywords.md#get-response-cookie), [Get Response Body](../keywords.md#get-response-body), [Get Response Time](../keywords.md#get-response-time) |
| Check every response against the API's OpenAPI description | [Load OpenAPI Spec](../keywords.md#load-openapi-spec), [Assert Response Matches OpenAPI](../keywords.md#assert-response-matches-openapi) |
| Read a header the server sent twice (`Link`, `Via`) | [Get Response Header Values](../keywords.md#get-response-header-values) |
| Check a cookie's `HttpOnly`, `Secure`, `SameSite` or `Max-Age` | [Get Response Set Cookie](../keywords.md#get-response-set-cookie), [Get Response Set Cookies](../keywords.md#get-response-set-cookies) |
| See every redirect hop | [Get Redirect Chain](../keywords.md#get-redirect-chain) |
| Download a file from a response | [Save Response Body](../keywords.md#save-response-body) |
| Check the shape of a body against a contract | [Assert JSON Schema](../keywords.md#assert-json-schema) |
| Compare a whole body with an expected one, ignoring ids and timestamps | [Assert JSON Match](../keywords.md#assert-json-match) |

## Retries, polling and pages

| Task | Keyword |
| --- | --- |
| Retry a flaky call, or poll until a job finishes | `retries=` and `retry_interval=` on any request |
| Read every page of a list | [Get All Pages](../keywords.md#get-all-pages) |
| Keep asking until a result is ready | [Wait Until Response](../keywords.md#wait-until-response) |
| Back off, add jitter or follow Retry-After on retries | [Set Retry Policy](../keywords.md#set-retry-policy) |

## Concurrency and cleanup

| Task | Keyword |
| --- | --- |
| Delete the data a test created, even when it fails | [Add Cleanup](../keywords.md#add-cleanup), [Run Cleanups](../keywords.md#run-cleanups) |
| Look for a race: many identical requests at the same moment | [Send Concurrently](../keywords.md#send-concurrently) |
| Race two different actions (pay while cancelling) | [Send Requests Concurrently](../keywords.md#send-requests-concurrently) |
| Stay under a service's rate limit | [Set Request Rate](../keywords.md#set-request-rate) |
| Read `X-RateLimit-*` and `Retry-After` | [Get Rate Limit](../keywords.md#get-rate-limit) |
| Count statuses and measure times over many responses | [Summarize Responses](../keywords.md#summarize-responses) |

## Secrets and debugging

| Task | Keyword |
| --- | --- |
| Keep a token out of the log | [Set Bearer Token](../keywords.md#set-bearer-token) with `$TOKEN` |
| Print a response to the log | [Log Response](../keywords.md#log-response) |
| Print the request that was sent | [Log Request](../keywords.md#log-request) |
| Get a command that repeats a request | [Get cURL Command](../keywords.md#get-curl-command) |
| Tag every call so the service team can find it in their logs | [Set Trace Headers](../keywords.md#set-trace-headers) |
| Hide fields that are secret in your service | [Mask Sensitive Names](../keywords.md#mask-sensitive-names) |
| See the real credentials while you debug | `unmask_secrets` (off unless you set it) on [Log Request](../keywords.md#log-request), [Log Response](../keywords.md#log-response), [Get cURL Command](../keywords.md#get-curl-command) and [Start HAR Recording](../keywords.md#start-har-recording), or the library switch |

## HAR evidence

| Task | Keyword |
| --- | --- |
| Record requests to a unique HAR 1.2 file under Robot's output directory | [Start HAR Recording](../keywords.md#start-har-recording) |
| Finish recording and return the HAR path | [Stop HAR Recording](../keywords.md#stop-har-recording) |

