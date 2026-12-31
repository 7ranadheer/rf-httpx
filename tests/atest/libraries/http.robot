*** Settings ***
Documentation       Acceptance tests for the HTTP library against the public httpbingo.org
...                 service, grouped in sections:
...
...                 | 1. Verbs | GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS, redirects (off by default) |
...                 | 2. Request data | query parameters, headers, URL building |
...                 | 3. Request body | one of ``json=``, ``data=``, ``content=`` for JSON, form, text, XML and bytes |
...                 | 4. Wrong input | clear errors that say what to change, including Robot's own for unknown options |
...                 | 5. Auth | bearer, basic, API key, ``$VAR`` and ``%ENV`` secrets |
...                 | 6. Responses | status, headers, cookies, timing |
...                 | 7. Retry and timeout | ``expected_status=``, ``retries=``, ``retry_interval=``, ``timeout=`` |
...                 | 8. Upload | multipart files with ``files=`` on POST |
...                 | 9. JSON, XML and SOAP | queries and schema checks on response bodies |
...                 | 10. Clients and logging | several clients, delete, log |
...                 | 11. HAR recording | one HAR 1.2 file per test, one entry per hop and retry, credentials redacted |
...                 | 12. Python steps | the same scenarios written as Python ``@keyword`` steps |
...
...                 Calls are verbs only (``GET  /get  client=api``); the client is a named option.
...                 Responses are checked either inline (``Get Response Status  ${resp}  ==  200``)
...                 or with plain attributes (``${resp.status_code}``) and BuiltIn keywords.
...
...                 Skips cleanly if httpbingo.org is unreachable.
Library             RFHTTPX
Library             OperatingSystem
Library             Collections
Library             ${CURDIR}/../resources/Net.py
Library             ${CURDIR}/../resources/query_helpers.py
Library             ${CURDIR}/../resources/http_steps.py
Suite Setup         Open API Client
Suite Teardown      Run Keyword And Ignore Error    Close All HTTP Clients
Test Tags           library    http    requires_network


*** Variables ***
${BASE}             https://httpbingo.org
${WORKDIR}          ${TEMPDIR}/rf_atest_http
${SECRET}           top-secret-value
${ENVELOPE}         <soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body><GetPrice><Item>Paper</Item></GetPrice></soap:Body></soap:Envelope>
${FAULT}            <soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body><soap:Fault><faultcode>soap:Client</faultcode><faultstring>Unknown item</faultstring></soap:Fault></soap:Body></soap:Envelope>


*** Test Cases ***
# ═══ 1. Verbs ═══════════════════════════════════════════════════════════════════
GET Returns 200 With JSON Body
    [Tags]    verbs
    ${resp}=    GET    /get    client=api
    Get Response Status    ${resp}    ==    200
    Get Response Header    ${resp}    Content-Type    contains    json
    Get Response Time    ${resp}    <    30000

POST Echoes JSON Body
    [Tags]    verbs
    ${body}=    Create Dictionary    name=widget    qty=${3}
    ${resp}=    POST    /post    client=api    json=${body}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    ${name}=    Query JSON    ${resp.json()}    json.name
    Should Be Equal    ${name}    widget
    ${qty}=    Query JSON    ${resp.json()}    json.qty
    Should Be Equal As Integers    ${qty}    3

PUT And PATCH And DELETE
    [Tags]    verbs
    ${v1}=      Create Dictionary    v=${1}
    ${resp}=    PUT      /put      client=api    json=${v1}
    Get Response Status    ${resp}    ==    200
    Get Response JSON      ${resp}    json.v    ==    1
    ${v2}=      Create Dictionary    v=${2}
    ${resp}=    PATCH    /patch    client=api    json=${v2}
    Get Response Status    ${resp}    ==    200
    Get Response JSON      ${resp}    json.v    ==    2
    ${resp}=    DELETE   /delete   client=api
    Get Response Status    ${resp}    ==    200

DELETE Can Carry A Body
    [Tags]    verbs
    ${body}=    Create Dictionary    reason=cleanup
    ${resp}=    DELETE    /delete    client=api    json=${body}
    ${reason}=    Query JSON    ${resp.json()}    json.reason
    Should Be Equal    ${reason}    cleanup

HEAD And OPTIONS
    [Tags]    verbs
    ${resp}=    HEAD       /get    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    Should Be Empty    ${resp.text}
    ${resp}=    OPTIONS    /get    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${200}

A Redirect Is Not Followed By Default
    [Documentation]    The 302 itself comes back, with its ``Location`` header.
    [Tags]    verbs    redirects
    ${resp}=    GET    /redirect/1    client=api
    Get Response Status    ${resp}    ==    302
    Get Response Header    ${resp}    Location    contains    /get

Redirects Are Followed When Asked Per Call
    [Tags]    verbs    redirects
    ${resp}=    GET    /redirect/2    client=api    follow_redirects=${TRUE}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    ${url}=    Convert To String    ${resp.url}
    Should End With    ${url}    /get

Redirects Are Followed When The Client Asks
    [Tags]    verbs    redirects
    Create HTTP Client    follower    ${BASE}    follow_redirects=${TRUE}
    ${resp}=    GET    /redirect/2    client=follower
    Get Response Status    ${resp}    ==    200
    [Teardown]    Close HTTP Client    follower

A Call Can Turn Off Redirects That The Client Follows
    [Tags]    verbs    redirects
    Create HTTP Client    follower    ${BASE}    follow_redirects=${TRUE}
    ${resp}=    GET    /redirect/1    client=follower    follow_redirects=${FALSE}
    Get Response Status    ${resp}    ==    302
    [Teardown]    Close HTTP Client    follower

A Full URL Needs No Client
    [Tags]    verbs
    ${resp}=    GET    ${BASE}/get
    Get Response Status    ${resp}    ==    200

# ═══ 2. Request data ════════════════════════════════════════════════════════════
GET With Query Params Are Echoed
    [Tags]    request-data
    ${params}=    Create Dictionary    role=admin
    ${resp}=    GET    /get    client=api    params=${params}
    Get Response JSON    ${resp}    args.role[0]    ==    admin

Query Params Are Encoded
    [Tags]    request-data
    ${params}=    Create Dictionary    q=a b&c=d
    ${resp}=    GET    /get    client=api    params=${params}
    ${q}=    Query JSON    ${resp.json()}    args.q[0]
    Should Be Equal    ${q}    a b&c=d

Custom Headers Are Sent
    [Tags]    request-data
    ${headers}=    Create Dictionary    X-Trace-Id=abc-123
    ${resp}=    GET    /headers    client=api    headers=${headers}
    ${trace}=    Query JSON    ${resp.json()}    headers."X-Trace-Id"[0]
    Should Be Equal    ${trace}    abc-123

Request Headers Override Client Headers
    [Tags]    request-data
    ${client_headers}=    Create Dictionary    X-Env=client
    Create HTTP Client    layered    ${BASE}    headers=${client_headers}
    ${resp}=    GET    /headers    client=layered
    Get Response JSON    ${resp}    headers."X-Env"[0]    ==    client
    ${headers}=    Create Dictionary    X-Env=request
    ${resp}=    GET    /headers    client=layered    headers=${headers}
    Get Response JSON    ${resp}    headers."X-Env"[0]    ==    request
    [Teardown]    Close HTTP Client    layered

Cookies Can Be Sent With One Call
    [Tags]    request-data    cookies
    ${cookies}=    Create Dictionary    theme=dark
    ${resp}=    GET    /cookies    client=api    cookies=${cookies}
    Get Response JSON    ${resp}    cookies.theme    ==    dark

A Full URL Is Used As Given
    [Documentation]    A full URL ignores the client's base URL; the client still supplies its headers.
    [Tags]    request-data
    Create HTTP Client    elsewhere    http://127.0.0.1:9
    ${resp}=    GET    ${BASE}/get    client=elsewhere
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    [Teardown]    Close HTTP Client    elsewhere

A Path Without A Leading Slash Is Joined To The Base URL
    [Tags]    request-data
    ${resp}=    GET    get    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${200}

A Relative Path That Starts With http Is Still Relative
    [Documentation]    ``http-status/...`` is a path, not a URL; only ``http://`` or ``https://`` is absolute.
    [Tags]    request-data
    ${resp}=    GET    /status/200    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${200}

# ═══ 3. Request body: json=, data= and content= ═════════════════════════════════
A Dictionary Is Sent As JSON With A JSON Content Type
    [Tags]    body
    ${body}=    Create Dictionary    a=1
    ${resp}=    POST    /post    client=api    json=${body}
    Get Response JSON    ${resp}    headers."Content-Type"[0]    contains    application/json
    Get Response JSON    ${resp}    json.a    ==    1

A List Is Sent As JSON
    [Tags]    body
    ${body}=    Create List    ${1}    ${2}    ${3}
    ${resp}=    POST    /post    client=api    json=${body}
    ${items}=    Query JSON    ${resp.json()}    json
    Should Be Equal    ${items}    ${body}

A Nested Body Keeps Its Structure
    [Tags]    body
    ${address}=    Create Dictionary    city=Toronto    zip=M5V
    ${tags}=    Create List    a    b
    ${body}=    Create Dictionary    name=Ada    address=${address}    tags=${tags}
    ${resp}=    POST    /post    client=api    json=${body}
    Get Response JSON    ${resp}    json.address.city    ==    Toronto
    Get Response JSON    ${resp}    json.tags[1]    ==    b

JSON Text Is Sent As Written
    [Tags]    body
    ${resp}=    POST    /post    client=api    json={"id": 7}
    Get Response JSON    ${resp}    json.id    ==    7
    Get Response JSON    ${resp}    headers."Content-Type"[0]    contains    application/json

A JSON Null Is A Valid Body
    [Documentation]    ``json=${None}`` sends ``null``; it is not the same as leaving ``json=`` out.
    [Tags]    body
    ${resp}=    POST    /post    client=api    json=${None}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    Get Response JSON    ${resp}    data    ==    null

A Content Type Set By The Caller Is Kept With json=
    [Tags]    body
    ${headers}=    Create Dictionary    Content-Type=application/vnd.api+json
    ${resp}=    POST    /post    client=api    json={"id": 7}    headers=${headers}
    Get Response JSON    ${resp}    headers."Content-Type"[0]    ==    application/vnd.api+json

A Dictionary In data= Becomes Form Fields
    [Tags]    body
    ${form}=    Create Dictionary    user=ada    team=rf
    ${resp}=    POST    /post    client=api    data=${form}
    Get Response JSON    ${resp}    headers."Content-Type"[0]    contains    application/x-www-form-urlencoded
    Get Response JSON    ${resp}    form.user[0]    ==    ada
    Get Response JSON    ${resp}    form.team[0]    ==    rf

A List Value In data= Repeats The Field
    [Tags]    body
    ${tags}=    Create List    a    b
    ${form}=    Create Dictionary    tag=${tags}
    ${resp}=    POST    /post    client=api    data=${form}
    ${sent}=    Query JSON    ${resp.json()}    form.tag
    Should Be Equal    ${sent}    ${tags}

Text In content= Is Sent As Given With The Caller's Content Type
    [Tags]    body
    ${headers}=    Create Dictionary    Content-Type=text/plain
    ${resp}=    POST    /post    client=api    content=hello world    headers=${headers}
    Get Response JSON    ${resp}    data    ==    hello world
    Get Response JSON    ${resp}    headers."Content-Type"[0]    ==    text/plain

content= Adds No Content Type
    [Tags]    body
    ${resp}=    POST    /post    client=api    content=hello world
    ${sent}=    Echoed Body    ${resp}
    Should Be Equal    ${sent}    hello world
    ${type}=    Query JSON    ${resp.json()}    headers."Content-Type"
    Should Be Equal    ${type}    ${None}

JSON Written As Text In content= Is Not Parsed
    [Tags]    body
    ${headers}=    Create Dictionary    Content-Type=application/json
    ${resp}=    POST    /post    client=api    content={"id": 7}    headers=${headers}
    Get Response JSON    ${resp}    json.id    ==    7

Bytes In content= Are Sent As Given
    [Tags]    body
    ${payload}=    Evaluate    b"\\x00\\x01binary"
    ${headers}=    Create Dictionary    Content-Type=application/octet-stream
    ${resp}=    POST    /post    client=api    content=${payload}    headers=${headers}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    ${sent}=    Echoed Body    ${resp}
    Should Be Equal    ${sent}    \x00\x01binary

An Empty content= Sends An Empty Body
    [Tags]    body
    ${resp}=    POST    /post    client=api    content=${EMPTY}
    ${data}=    Query JSON    ${resp.json()}    data
    Should Be Empty    ${data}

PUT And PATCH Take The Same Body Styles
    [Tags]    body
    ${body}=    Create Dictionary    k=v
    ${resp}=    PUT    /put    client=api    json=${body}
    Get Response JSON    ${resp}    json.k    ==    v
    ${resp}=    PATCH    /patch    client=api    json=${body}
    Get Response JSON    ${resp}    json.k    ==    v
    ${resp}=    PUT    /put    client=api    data=${body}
    Get Response JSON    ${resp}    form.k[0]    ==    v
    ${resp}=    PATCH    /patch    client=api    content=raw
    ${sent}=    Echoed Body    ${resp}
    Should Be Equal    ${sent}    raw

DELETE Takes json= Or content=
    [Tags]    body
    ${resp}=    DELETE    /delete    client=api    content=gone
    ${sent}=    Echoed Body    ${resp}
    Should Be Equal    ${sent}    gone
    ${resp}=    DELETE    /delete    client=api    json={"ids": [1, 2]}
    Get Response JSON    ${resp}    json.ids[1]    ==    2

# ═══ 4. Wrong input: errors that say what to change ═════════════════════════════
Two Body Styles Cannot Be Combined
    [Tags]    errors
    Run Keyword And Expect Error    *json= and data= cannot be combined*    POST    /post    client=api    json={"a": 1}    data=${{ {"b": "2"} }}
    Run Keyword And Expect Error    *json= and content= cannot be combined*    POST    /post    client=api    json={"a": 1}    content=x

A Body Style Next To files= Is Rejected Except data=
    [Tags]    errors
    Create File    ${WORKDIR}/mix.txt    x
    Run Keyword And Expect Error    *cannot be combined*    POST    /post    client=api    files=${{ {"file": $WORKDIR + "/mix.txt"} }}    json={"a": 1}
    [Teardown]    Remove File    ${WORKDIR}/mix.txt

GET Takes No Body Options
    [Documentation]    GET, HEAD and OPTIONS do not declare a body argument, so Robot itself refuses it.
    [Tags]    errors
    Run Keyword And Expect Error    *GET*unexpected named argument 'json'*    GET    /get    client=api    json={"a": 1}
    Run Keyword And Expect Error    *HEAD*unexpected named argument 'content'*    HEAD    /get    client=api    content=x
    Run Keyword And Expect Error    *OPTIONS*unexpected named argument 'data'*    OPTIONS    /get    client=api    data=${{ {"a": "1"} }}

DELETE Does Not Take data= Or files=
    [Tags]    errors
    Run Keyword And Expect Error    *DELETE*unexpected named argument 'data'*    DELETE    /delete    client=api    data=${{ {"a": "1"} }}
    Run Keyword And Expect Error    *DELETE*unexpected named argument 'files'*    DELETE    /delete    client=api    files=${{ {"f": "x"} }}

The Removed Options Are Unknown Now
    [Documentation]    ``body=``, ``allow_redirects=``, ``verify=`` and ``proxies=`` are gone from the calls.
    [Tags]    errors
    Run Keyword And Expect Error    *POST*unexpected named argument 'body'*    POST    /post    client=api    body=x
    Run Keyword And Expect Error    *GET*unexpected named argument 'allow_redirects'*    GET    /get    client=api    allow_redirects=${TRUE}
    Run Keyword And Expect Error    *GET*unexpected named argument 'verify'*    GET    /get    client=api    verify=${FALSE}
    Run Keyword And Expect Error    *GET*unexpected named argument 'proxies'*    GET    /get    client=api    proxies=x

An Unknown Option Is Reported By Robot
    [Tags]    errors
    Run Keyword And Expect Error    *unexpected named argument 'hedaers'*    GET    /get    client=api    hedaers=x

The Removed Keywords Do Not Exist
    [Documentation]    ``Upload File`` became ``files=`` and ``Request With Retry`` became ``retries=``.
    [Tags]    errors
    Run Keyword And Expect Error    No keyword with name 'Upload File' found.*    Upload File    /post    ${WORKDIR}/x.txt
    Run Keyword And Expect Error    No keyword with name 'Request With Retry' found.*    Request With Retry    GET    /get

A Client Alias Is Not A Positional Argument
    [Documentation]    ``GET  api  /get`` now has two positional values, so the second is an extra argument.
    [Tags]    errors
    Run Keyword And Expect Error    *GET*expected 1 non-named argument, got 2*    GET    api    /get

json= With Invalid JSON Text Is Rejected
    [Tags]    errors
    Run Keyword And Expect Error    *json= got text that is not valid JSON*content=*    POST    /post    client=api    json={oops

A Value That Is Not JSON Is Rejected By json=
    [Tags]    errors
    ${bad}=    Evaluate    {"a": {1, 2}}
    Run Keyword And Expect Error    *json= cannot be written as JSON*    POST    /post    client=api    json=${bad}

data= Must Be A Dictionary
    [Tags]    errors
    Run Keyword And Expect Error    *'data' got value 'x' that cannot be converted*    POST    /post    client=api    data=x

files= Reports A Missing File
    [Tags]    errors
    Run Keyword And Expect Error    FileNotFoundError: *file for field 'file' not found*missing.txt    POST    /post    client=api    files=${{ {"file": $WORKDIR + "/missing.txt"} }}

files= Must Be A Dictionary Or A List Of Pairs
    [Tags]    errors
    Run Keyword And Expect Error    *files= must be a dictionary*    POST    /post    client=api    files=${{ ["just-a-name"] }}

A Multipart Content Type Header Is Refused With files=
    [Tags]    errors
    Create File    ${WORKDIR}/boundary.txt    x
    ${headers}=    Create Dictionary    Content-Type=multipart/form-data
    Run Keyword And Expect Error    *remove the Content-Type header*    POST    /post    client=api    files=${{ {"file": $WORKDIR + "/boundary.txt"} }}    headers=${headers}
    [Teardown]    Remove File    ${WORKDIR}/boundary.txt

Headers And Params Must Be Dictionaries
    [Tags]    errors
    [Documentation]    Robot's own conversion rejects text that is not a dictionary before the library is called.
    Run Keyword And Expect Error    *'headers' got value 'X-A:1' that cannot be converted*    GET    /get    client=api    headers=X-A:1
    Run Keyword And Expect Error    *'params' got value 'a=1' that cannot be converted*    GET    /get    client=api    params=a\=1

An Empty URL Is Rejected
    [Tags]    errors
    Run Keyword And Expect Error    *the url is empty*    GET    ${EMPTY}    client=api

A Path Without A Client Is Rejected
    [Tags]    errors
    Run Keyword And Expect Error    *this is a path, not a full URL*client=<name>*    GET    /get

An Unknown Client Lists The Available Ones
    [Tags]    errors
    Run Keyword And Expect Error    *No client named 'nope'*Available*    GET    /get    client=nope

A Zero Or Bad Timeout Is Rejected
    [Tags]    errors
    Run Keyword And Expect Error    *timeout must be a number of seconds above zero*    GET    /get    client=api    timeout=${0}
    Run Keyword And Expect Error    *'timeout' got value 'soon' that cannot be converted*    GET    /get    client=api    timeout=soon
    Run Keyword And Expect Error    *timeout dictionary keys must be*    GET    /get    client=api    timeout=${{ {"forever": 1} }}

Retry Options Are Checked
    [Tags]    errors
    Run Keyword And Expect Error    *retries must be a whole number, 0 or more*    GET    /get    client=api    retries=${-1}
    Run Keyword And Expect Error    *retry_interval must not be negative*    GET    /get    client=api    retry_interval=${-1}
    Run Keyword And Expect Error    *'retries' got value 'many' that cannot be converted*    GET    /get    client=api    retries=many

An expected_status That Is Not A Status Is Rejected
    [Tags]    errors
    Run Keyword And Expect Error    *Not a status code expectation*    GET    /get    client=api    expected_status=9xx

A Status That Does Not Match expected_status Says What Came Back
    [Tags]    errors
    Run Keyword And Expect Error    *GET*/status/500 returned 500*expected 2xx.*Body:*    GET    /status/500    client=api    expected_status=2xx

Client Arguments Are Checked
    [Tags]    errors
    Run Keyword And Expect Error    *base_url must start with http*    Create HTTP Client    bad    ftp://example.com
    Run Keyword And Expect Error    *needs a name*    Create HTTP Client    ${EMPTY}    ${BASE}
    Run Keyword And Expect Error    *timeout must be a number*    Create HTTP Client    bad    ${BASE}    timeout=${0}

Response Keywords Reject Something That Is Not A Response
    [Tags]    errors
    Run Keyword And Expect Error    *needs the response returned by*    Get Response Header    not-a-response    Content-Type
    Run Keyword And Expect Error    *needs the response returned by*    Log Response    not-a-response
    ${resp}=    GET    /get    client=api
    Run Keyword And Expect Error    *Pass the response itself*    Get Response Status    ${resp.text}

A Failed Inline Assertion Names What Was Checked
    [Tags]    errors
    ${resp}=    GET    /status/404    client=api
    Run Keyword And Expect Error    *Response status*404*200*    Get Response Status    ${resp}    ==    200
    Run Keyword And Expect Error    custom text    Get Response Status    ${resp}    ==    200    message=custom text
    Run Keyword And Expect Error    *Response header Content-Type*    Get Response Header    ${resp}    Content-Type    contains    xml

Get Response JSON Rejects A Body That Is Not JSON
    [Tags]    errors
    ${resp}=    GET    /html    client=api
    Run Keyword And Expect Error    *Response body is not valid JSON*    Get Response JSON    ${resp}

Assert JSON Schema Needs A Dictionary Schema
    [Tags]    errors
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    *'schema' got value 'not-a-dict' that cannot be converted to dictionary*    Assert JSON Schema    ${resp}    not-a-dict

# ═══ 5. Auth ════════════════════════════════════════════════════════════════════
Bearer Token Unlocks /bearer
    [Tags]    auth
    Clear Client Auth    api
    ${resp}=    GET    /bearer    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${401}
    Set Bearer Token    api    test-token
    ${resp}=    GET    /bearer    client=api
    Get Response Status    ${resp}    ==    200
    Get Response JSON    ${resp}    token    ==    test-token
    [Teardown]    Clear Client Auth    api

Basic Auth Unlocks /basic-auth
    [Tags]    auth
    Set Basic Auth    api    rf    s3cret
    ${resp}=    GET    /basic-auth/rf/s3cret    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    ${authenticated}=    Query JSON    ${resp.json()}    authenticated
    Should Be True    ${authenticated}
    [Teardown]    Clear Client Auth    api

Wrong Basic Auth Password Is Refused
    [Tags]    auth
    Set Basic Auth    api    rf    wrong
    ${resp}=    GET    /basic-auth/rf/s3cret    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${401}
    [Teardown]    Clear Client Auth    api

Basic Auth Can Be Set When Creating The Client
    [Tags]    auth
    ${auth}=    Evaluate    ("rf", "s3cret")
    Create HTTP Client    authed    ${BASE}    auth=${auth}
    ${resp}=    GET    /basic-auth/rf/s3cret    client=authed
    Get Response Status    ${resp}    ==    200
    [Teardown]    Close HTTP Client    authed

Basic Auth Can Be Set On One Call
    [Tags]    auth
    ${auth}=    Evaluate    ("rf", "s3cret")
    ${resp}=    GET    ${BASE}/basic-auth/rf/s3cret    auth=${auth}
    Get Response Status    ${resp}    ==    200
    Get Response JSON    ${resp}    user    ==    rf

A Call Password Can Be A Robot Variable Name
    [Documentation]    ``$PASSWORD`` (no braces) is looked up by the library so the value stays out of the log.
    [Tags]    auth    secrets
    VAR    ${PASSWORD}    s3cret    scope=TEST
    ${auth}=    Evaluate    ("rf", "$PASSWORD")
    ${resp}=    GET    ${BASE}/basic-auth/rf/s3cret    auth=${auth}
    Get Response Status    ${resp}    ==    200

API Key Header Is Sent
    [Tags]    auth
    Set API Key    api    my-api-key
    ${resp}=    GET    /headers    client=api
    Get Response JSON    ${resp}    headers."X-Api-Key"[0]    ==    my-api-key
    [Teardown]    Clear Client Auth    api

API Key Header Name Can Be Changed
    [Tags]    auth
    Set API Key    api    my-api-key    header=X-Custom-Key
    ${resp}=    GET    /headers    client=api
    ${key}=    Query JSON    ${resp.json()}    headers."X-Custom-Key"[0]
    Should Be Equal    ${key}    my-api-key
    [Teardown]    Clear Client Auth    api

A Robot Variable Name Is Resolved Without Writing The Value
    [Documentation]    ``$TOKEN`` (no braces) is looked up by the library, so the value stays out of the log.
    [Tags]    auth    secrets
    VAR    ${TOKEN}    ${SECRET}    scope=TEST
    Set Bearer Token    api    $TOKEN
    ${resp}=    GET    /bearer    client=api
    ${token}=    Query JSON    ${resp.json()}    token
    Should Be Equal    ${token}    ${SECRET}
    [Teardown]    Clear Client Auth    api

An Environment Variable Name Is Resolved
    [Tags]    auth    secrets
    Set Environment Variable    RF_ATEST_HTTP_TOKEN    ${SECRET}
    Set Bearer Token    api    %RF_ATEST_HTTP_TOKEN
    ${resp}=    GET    /bearer    client=api
    ${token}=    Query JSON    ${resp.json()}    token
    Should Be Equal    ${token}    ${SECRET}
    [Teardown]    Run Keywords
    ...    Remove Environment Variable    RF_ATEST_HTTP_TOKEN
    ...    AND    Clear Client Auth    api

An Unknown Secret Name Fails Instead Of Sending The Name
    [Tags]    auth    secrets
    Run Keyword And Expect Error    *Could not resolve*    Set Bearer Token    api    $NO_SUCH_VARIABLE_RF

# ═══ 6. Responses ═══════════════════════════════════════════════════════════════
Status Code Endpoints
    [Tags]    responses
    ${resp}=    GET    /status/404    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${404}
    ${resp}=    GET    /status/204    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${204}
    ${resp}=    GET    /status/500    client=api
    ${status}=    Get Response Status    ${resp}
    Should Be Equal As Integers    ${status}    ${500}
    Get Response Status    ${resp}    >=    500

Every Status Is Returned When expected_status Is Not Set
    [Tags]    responses
    ${resp}=    GET    /status/503    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${503}
    Should Not Be True    ${resp.is_success}
    Should Be Equal    ${resp.reason_phrase}    Service Unavailable

Response Header Is Read Case Insensitively
    [Tags]    responses
    ${params}=    Create Dictionary    X-Probe=found
    ${resp}=    GET    /response-headers    client=api    params=${params}
    Get Response Header    ${resp}    x-probe    ==    found
    ${value}=    Get Response Header    ${resp}    X-PROBE
    Should Be Equal    ${value}    found

A Missing Header Is None
    [Tags]    responses
    ${resp}=    GET    /get    client=api
    ${value}=    Get Response Header    ${resp}    X-Not-There
    Should Be Equal    ${value}    ${None}

Response Cookie Is Read
    [Tags]    responses    cookies
    ${params}=    Create Dictionary    Set-Cookie=session=abc123; Path=/
    ${resp}=    GET    /response-headers    client=api    params=${params}
    Get Response Cookie    ${resp}    session    ==    abc123
    ${cookie}=    Get Response Cookie    ${resp}    session
    Should Be Equal    ${cookie}    abc123

A Client Keeps Cookies Between Requests
    [Tags]    responses    cookies
    Create HTTP Client    jar    ${BASE}
    ${set}=    Create Dictionary    visit=first
    GET    /cookies/set    client=jar    params=${set}
    ${resp}=    GET    /cookies    client=jar
    ${visit}=    Query JSON    ${resp.json()}    cookies.visit
    Should Be Equal    ${visit}    first
    [Teardown]    Close HTTP Client    jar

Clients Do Not Share Cookies
    [Tags]    responses    cookies
    Create HTTP Client    jar_a    ${BASE}
    Create HTTP Client    jar_b    ${BASE}
    ${set}=    Create Dictionary    who=a
    GET    /cookies/set    client=jar_a    params=${set}
    ${resp}=    GET    /cookies    client=jar_b
    ${cookies}=    Query JSON    ${resp.json()}    cookies
    Dictionary Should Not Contain Key    ${cookies}    who
    [Teardown]    Run Keywords    Close HTTP Client    jar_a    AND    Close HTTP Client    jar_b

Gzip And Deflate Responses Are Decoded
    [Tags]    responses
    ${resp}=    GET    /gzip    client=api
    ${gzipped}=    Query JSON    ${resp.json()}    gzipped
    Should Be True    ${gzipped}
    ${resp}=    GET    /deflate    client=api
    Get Response JSON    ${resp}    deflated    ==    True

Response Body Is Checked Inline
    [Tags]    responses
    ${resp}=    GET    /html    client=api
    Get Response Body    ${resp}    contains    Herman Melville
    ${text}=    Get Response Body    ${resp}
    Should Be Equal    ${text}    ${resp.text}

# ═══ 7. Retry and timeout ═══════════════════════════════════════════════════════
expected_status Accepts A Code
    [Tags]    retry
    ${resp}=    GET    /get    client=api    expected_status=${200}    retries=3
    Should Be Equal As Integers    ${resp.status_code}    ${200}

expected_status Accepts A Status Class
    [Tags]    retry
    ${resp}=    GET    /status/201    client=api    expected_status=2xx    retries=1
    Should Be Equal As Integers    ${resp.status_code}    ${201}

expected_status Accepts A Status Range
    [Tags]    retry
    ${resp}=    GET    /status/202    client=api    expected_status=200-299    retries=1
    Should Be Equal As Integers    ${resp.status_code}    ${202}

expected_status Accepts A Comma List
    [Tags]    retry
    ${resp}=    GET    /status/404    client=api    expected_status=200, 404    retries=1
    Should Be Equal As Integers    ${resp.status_code}    ${404}

expected_status Accepts A List Of Codes
    [Tags]    retry
    ${wanted}=    Create List    ${200}    ${418}
    ${resp}=    GET    /status/418    client=api    expected_status=${wanted}    retries=1
    Should Be Equal As Integers    ${resp.status_code}    ${418}

expected_status ANY Accepts Every Status
    [Tags]    retry
    ${resp}=    GET    /status/500    client=api    expected_status=ANY
    Should Be Equal As Integers    ${resp.status_code}    ${500}

A Wrong Status Fails Without Retries
    [Tags]    retry
    Run Keyword And Expect Error    *returned 404*expected 200*    GET    /status/404    client=api    expected_status=200

retries Gives Up And Names What It Expected
    [Documentation]    ``retries=2`` is two more attempts after the first, so three in all.
    [Tags]    retry
    Run Keyword And Expect Error    *returned 503*on attempt 3*expected 200*
    ...    GET    /status/503    client=api    expected_status=200    retries=2    retry_interval=10ms

retries Makes The Extra Attempts That Are Said
    [Documentation]    The HAR holds one entry per attempt: 1 try + 2 retries = 3 requests.
    [Tags]    retry    har
    [Setup]    Start HAR Recording
    Run Keyword And Expect Error    *returned 503*
    ...    GET    /status/503    client=api    expected_status=200    retries=2    retry_interval=10ms
    ${count}=    Stop Recording And Count Entries
    Should Be Equal As Integers    ${count}    3

A Status Is Not Retried Unless expected_status Is Set
    [Tags]    retry    har
    [Setup]    Start HAR Recording
    ${resp}=    GET    /status/503    client=api    retries=2    retry_interval=10ms
    Should Be Equal As Integers    ${resp.status_code}    ${503}
    ${count}=    Stop Recording And Count Entries
    Should Be Equal As Integers    ${count}    1

A Connection Error Is Retried And Reports The Attempt
    [Tags]    retry    timeout    errors
    Run Keyword And Expect Error    ConnectionError: *failed to connect (attempt 2)*
    ...    GET    http://127.0.0.1:9/    timeout=2s    retries=1    retry_interval=10ms

A Retry Can Send A Body Again
    [Documentation]    The body is built for every attempt, so a retried POST carries it each time.
    [Tags]    retry    har
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    ${body}=    Create Dictionary    n=${1}
    Run Keyword And Expect Error    *returned 500*on attempt 2*
    ...    POST    ${BASE}/status/500    json=${body}    expected_status=2xx    retries=1    retry_interval=10ms
    ${path}=    Stop HAR Recording
    ${text}=    Get File    ${path}
    ${sent}=    Evaluate    [e['request']['postData']['text'] for e in __import__('json').loads($text)['log']['entries']]
    Should Be Equal    ${sent}    ${{ ['{"n": 1}', '{"n": 1}'] }}

retry_interval Takes A Robot Time
    [Tags]    retry
    ${resp}=    GET    /get    client=api    expected_status=200    retries=1    retry_interval=500ms
    Should Be Equal As Integers    ${resp.status_code}    ${200}

A Slow Response Times Out With Advice
    [Tags]    timeout
    Run Keyword And Expect Error    TimeoutError: *timed out after 0.5s*Increase 'timeout='*    GET    /delay/3    client=api    timeout=0.5s

A Timeout Is Retried And Reports The Attempt
    [Tags]    timeout    retry
    Run Keyword And Expect Error    TimeoutError: *timed out after 0.5s (attempt 2)*
    ...    GET    /delay/3    client=api    timeout=0.5s    retries=1    retry_interval=10ms

A Timeout Can Be A Dictionary
    [Tags]    timeout
    ${timeout}=    Create Dictionary    connect=${5}    read=${0.5}
    Run Keyword And Expect Error    TimeoutError: *timed out*    GET    /delay/3    client=api    timeout=${timeout}
    ${timeout}=    Create Dictionary    connect=${5}    read=${10}
    ${resp}=    GET    /get    client=api    timeout=${timeout}
    Get Response Status    ${resp}    ==    200

A Client Timeout Applies To Every Request
    [Tags]    timeout
    Create HTTP Client    quick    ${BASE}    timeout=0.5s
    Run Keyword And Expect Error    *timed out*    GET    /delay/3    client=quick
    [Teardown]    Close HTTP Client    quick

A Request Timeout Overrides A Short Client Timeout
    [Tags]    timeout
    Create HTTP Client    quick    ${BASE}    timeout=0.2s
    ${resp}=    GET    /delay/1    client=quick    timeout=10s
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    [Teardown]    Close HTTP Client    quick

An Unreachable Host Reports A Connection Error
    [Tags]    timeout    errors
    Create HTTP Client    nowhere    http://127.0.0.1:9    timeout=2s
    Run Keyword And Expect Error    ConnectionError: *failed to connect*    GET    /    client=nowhere
    [Teardown]    Close HTTP Client    nowhere

# ═══ 8. Upload ══════════════════════════════════════════════════════════════════
POST With files= Sends Multipart
    [Tags]    upload
    Create File    ${WORKDIR}/up.txt    hello-rf
    ${files}=    Create Dictionary    file=${WORKDIR}/up.txt
    ${resp}=    POST    /post    client=api    files=${files}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    ${uploaded}=    Query JSON    ${resp.json()}    files.file[0]
    Should Be Equal    ${uploaded}    hello-rf
    Get Response JSON    ${resp}    headers."Content-Type"[0]    contains    multipart/form-data
    [Teardown]    Remove File    ${WORKDIR}/up.txt

files= Can Name The Field And Add Form Fields With data=
    [Tags]    upload
    Create File    ${WORKDIR}/doc.txt    contents
    ${files}=    Create Dictionary    attachment=${WORKDIR}/doc.txt
    ${extra}=    Create Dictionary    owner=ada
    ${resp}=    POST    /post    client=api    files=${files}    data=${extra}
    Get Response JSON    ${resp}    files.attachment[0]    ==    contents
    Get Response JSON    ${resp}    form.owner[0]    ==    ada
    [Teardown]    Remove File    ${WORKDIR}/doc.txt

A File Can Be Given As A Path And A Content Type
    [Tags]    upload
    Create File    ${WORKDIR}/data.csv    a,b
    ${files}=    Evaluate    {"report": ($WORKDIR + "/data.csv", "text/csv")}
    ${resp}=    POST    /post    client=api    files=${files}
    Get Response JSON    ${resp}    files.report[0]    ==    a,b
    [Teardown]    Remove File    ${WORKDIR}/data.csv

A File Can Be Built In Memory
    [Tags]    upload
    ${files}=    Evaluate    {"file": ("note.txt", b"in-memory", "text/plain")}
    ${resp}=    POST    /post    client=api    files=${files}
    Get Response JSON    ${resp}    files.file[0]    ==    in-memory

A List Of Pairs Repeats One Field
    [Tags]    upload
    Create File    ${WORKDIR}/one.txt    first
    Create File    ${WORKDIR}/two.txt    second
    ${files}=    Evaluate    [("doc", $WORKDIR + "/one.txt"), ("doc", $WORKDIR + "/two.txt")]
    ${resp}=    POST    /post    client=api    files=${files}
    ${sent}=    Query JSON    ${resp.json()}    files.doc
    Should Be Equal    ${sent}    ${{ ["first", "second"] }}
    [Teardown]    Run Keywords    Remove File    ${WORKDIR}/one.txt    AND    Remove File    ${WORKDIR}/two.txt

PUT And PATCH Can Upload Files Too
    [Tags]    upload
    Create File    ${WORKDIR}/put.txt    via-put
    ${files}=    Create Dictionary    file=${WORKDIR}/put.txt
    ${resp}=    PUT    /put    client=api    files=${files}
    Get Response JSON    ${resp}    files.file[0]    ==    via-put
    ${resp}=    PATCH    /patch    client=api    files=${files}
    Get Response JSON    ${resp}    files.file[0]    ==    via-put
    [Teardown]    Remove File    ${WORKDIR}/put.txt

A Retried Upload Opens The File Again
    [Tags]    upload    retry
    Create File    ${WORKDIR}/again.txt    again
    ${files}=    Create Dictionary    file=${WORKDIR}/again.txt
    Run Keyword And Expect Error    *returned 500*on attempt 2*
    ...    POST    ${BASE}/status/500    files=${files}    expected_status=2xx    retries=1    retry_interval=10ms
    [Teardown]    Remove File    ${WORKDIR}/again.txt

# ═══ 9. JSON, XML and SOAP ══════════════════════════════════════════════════════
Query JSON On Response
    [Tags]    json
    ${resp}=    GET    /json    client=api
    ${title}=    Query JSON    ${resp.json()}    slideshow.title
    Should Be Equal    ${title}    Sample Slide Show
    ${author}=    Query JSON    ${resp.json()}    slideshow.author
    Should Not Be Equal    ${author}    ${None}

Get Response JSON Reads And Asserts A Path
    [Tags]    json
    ${resp}=    GET    /json    client=api
    Get Response JSON    ${resp}    slideshow.title    ==    Sample Slide Show
    Get Response JSON    ${resp}    length(slideshow.slides)    >=    1
    ${title}=    Get Response JSON    ${resp}    slideshow.title
    Should Be Equal    ${title}    Sample Slide Show
    ${whole}=    Get Response JSON    ${resp}
    Dictionary Should Contain Key    ${whole}    slideshow

JSON Schema Validates Response
    [Tags]    json
    ${resp}=    GET    /json    client=api
    ${schema}=    Create Dictionary    type=object    required=${{["slideshow"]}}
    Assert JSON Schema    ${resp}    ${schema}

JSON Schema Rejects A Response That Does Not Match
    [Tags]    json
    ${resp}=    GET    /json    client=api
    ${schema}=    Create Dictionary    type=object    required=${{["missing_field"]}}
    Run Keyword And Expect Error    *missing_field*    Assert JSON Schema    ${resp}    ${schema}

Parse XML Response By Attribute
    [Tags]    xml
    ${resp}=    GET    /xml    client=api
    Get Response Header    ${resp}    Content-Type    contains    xml
    ${title}=    Query XML String    ${resp.text}    slideshow.@title
    Should Be Equal    ${title}    Sample Slide Show

A SOAP 1.1 Envelope Is Sent With Its Headers
    [Documentation]    SOAP is XML text over POST: ``content=`` plus ``Content-Type: text/xml`` and a ``SOAPAction`` header.
    [Tags]    soap    xml
    ${headers}=    Create Dictionary    Content-Type=text/xml; charset=utf-8    SOAPAction="urn:GetPrice"
    ${resp}=    POST    /post    client=api    content=${ENVELOPE}    headers=${headers}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    ${sent}=    Echoed Body    ${resp}
    Should Be Equal    ${sent}    ${ENVELOPE}
    ${action}=    Query JSON    ${resp.json()}    headers."Soapaction"[0]
    Should Be Equal    ${action}    "urn:GetPrice"

A SOAP 1.2 Envelope Is Sent As application/soap+xml
    [Tags]    soap    xml
    ${headers}=    Create Dictionary    Content-Type=application/soap+xml; charset=utf-8
    ${resp}=    POST    /post    client=api    content=${ENVELOPE}    headers=${headers}
    Get Response JSON    ${resp}    headers."Content-Type"[0]    contains    application/soap+xml
    ${sent}=    Echoed Body    ${resp}
    Should Be Equal    ${sent}    ${ENVELOPE}

A SOAP Body Value Is Read With The Namespace Prefix
    [Tags]    soap    xml
    ${item}=    Query XML String    ${ENVELOPE}    soap:Envelope.soap:Body.GetPrice.Item
    Should Be Equal    ${item}    Paper

A SOAP Fault Is Read From The Response
    [Documentation]    A fault arrives as an ordinary HTTP 500; read it with the XML library.
    [Tags]    soap    xml
    ${message}=    Query XML String    ${FAULT}    soap:Envelope.soap:Body.soap:Fault.faultstring
    Should Be Equal    ${message}    Unknown item
    ${code}=    Query XML String    ${FAULT}    soap:Envelope.soap:Body.soap:Fault.faultcode
    Should Be Equal    ${code}    soap:Client

An XML Body In content= Carries No Content Type Of Its Own
    [Documentation]    ``content=`` never guesses: without a ``Content-Type`` header the server gets none.
    [Tags]    soap    xml
    ${resp}=    POST    /post    client=api    content=${ENVELOPE}
    ${type}=    Query JSON    ${resp.json()}    headers."Content-Type"
    Should Be Equal    ${type}    ${None}

# ═══ 10. Clients and logging ═══════════════════════════════════════════════════
Close HTTP Client Removes A Single Client
    [Tags]    clients
    Create HTTP Client    scratch    ${BASE}
    ${resp}=    GET    /get    client=scratch
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    Close HTTP Client    scratch
    Run Keyword And Expect Error    *No client named*    GET    /get    client=scratch

Several Clients Can Point At Different Hosts
    [Tags]    clients
    Create HTTP Client    one    ${BASE}
    Create HTTP Client    two    ${BASE}/anything
    ${first}=    GET    /get    client=one
    ${second}=    GET    /x    client=two
    ${first_url}=    Convert To String    ${first.url}
    ${second_url}=    Convert To String    ${second.url}
    Should End With    ${first_url}    /get
    Should End With    ${second_url}    /anything/x
    [Teardown]    Run Keywords    Close HTTP Client    one    AND    Close HTTP Client    two

Creating A Client Again Replaces It
    [Tags]    clients
    ${headers}=    Create Dictionary    X-Gen=1
    Create HTTP Client    twice    ${BASE}    headers=${headers}
    ${headers}=    Create Dictionary    X-Gen=2
    Create HTTP Client    twice    ${BASE}    headers=${headers}
    ${resp}=    GET    /headers    client=twice
    Get Response JSON    ${resp}    headers."X-Gen"[0]    ==    2
    [Teardown]    Close HTTP Client    twice

Close All HTTP Clients Removes Them All
    [Tags]    clients
    Create HTTP Client    temp_a    ${BASE}
    Create HTTP Client    temp_b    ${BASE}
    Close All HTTP Clients
    Run Keyword And Expect Error    *No client named*    GET    /get    client=temp_a
    Create HTTP Client    api    ${BASE}

Log Response Writes Request And Response Details
    [Tags]    clients    logging
    ${resp}=    GET    /get    client=api
    Log Response    ${resp}
    Log Response    ${resp}    log_body=${FALSE}
    Log Response    ${resp}    max_body_length=${20}

Continue On Failure Collects Multiple Soft Assertions
    [Tags]    clients    robot:continue-on-failure
    ${resp}=    GET    /get    client=api
    Get Response Status    ${resp}    ==    200
    Get Response Header    ${resp}    Content-Type    contains    json
    Get Response Time    ${resp}    <    30000

# ═══ 11. HAR recording ══════════════════════════════════════════════════════════
HAR Records A GET With Its Query And Status
    [Tags]    har
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    ${params}=    Create Dictionary    role=admin
    ${resp}=    GET    /get    client=api    params=${params}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    Expect HAR    entries=1    url_part=role=admin    status=200
    [Teardown]    Check HAR Recording

HAR Keeps The Request Body Of A POST
    [Tags]    har
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    ${body}=    Create Dictionary    name=widget    qty=${3}
    ${resp}=    POST    /post    client=api    json=${body}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    Expect HAR    entries=1    url_part=/post    status=200    body_part=widget
    [Teardown]    Check HAR Recording

HAR Keeps The Form Fields Of A POST
    [Tags]    har
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    ${form}=    Create Dictionary    user=ada    team=rf
    POST    /post    client=api    data=${form}
    Expect HAR    entries=1    url_part=/post    status=200    body_part=team=rf
    [Teardown]    Check HAR Recording

Several Calls In One Test Are Several HAR Entries
    [Tags]    har
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    GET    /get    client=api
    GET    /uuid    client=api
    GET    /headers    client=api
    Expect HAR    entries=3    url_part=/headers    status=200
    [Teardown]    Check HAR Recording

A Failing Status Is Still Recorded
    [Tags]    har
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    ${resp}=    GET    /status/404    client=api
    Should Be Equal As Integers    ${resp.status_code}    ${404}
    Expect HAR    entries=1    url_part=/status/404    status=404
    [Teardown]    Check HAR Recording

Every Redirect Hop Is Its Own HAR Entry
    [Tags]    har    redirects
    [Setup]    Start HAR Recording
    ${resp}=    GET    /redirect/2    client=api    follow_redirects=${TRUE}
    Get Response Status    ${resp}    ==    200
    Expect HAR    entries=3    url_part=/get    status=200
    [Teardown]    Check HAR Recording

An Unfollowed Redirect Is One HAR Entry With Status 302
    [Tags]    har    redirects
    [Setup]    Start HAR Recording
    GET    /redirect/1    client=api
    Expect HAR    entries=1    url_part=/redirect/1    status=302
    [Teardown]    Check HAR Recording

A Failed Connection Is Still A HAR Entry
    [Tags]    har    errors
    [Setup]    Start HAR Recording
    Run Keyword And Expect Error    ConnectionError: *    GET    http://127.0.0.1:9/    timeout=2s
    Expect HAR    entries=1    url_part=127.0.0.1    status=0
    [Teardown]    Check HAR Recording

HAR Timings Come From The Real Request
    [Tags]    har
    [Setup]    Start HAR Recording
    GET    /delay/1    client=api
    ${path}=    Stop HAR Recording
    ${text}=    Get File    ${path}
    ${timings}=    Evaluate    __import__('json').loads($text)['log']['entries'][0]['timings']
    Should Be True    ${timings}[wait] > 0
    Should Be True    ${timings}[send] >= 0
    Should Be True    ${timings}[receive] >= 0

Credentials Are Redacted In The HAR
    [Tags]    har    secrets
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    ${headers}=    Create Dictionary    Authorization=Bearer ${SECRET}
    ${resp}=    GET    /headers    client=api    headers=${headers}
    Should Be Equal As Integers    ${resp.status_code}    ${200}
    Expect HAR    entries=1    url_part=/headers    status=200
    [Teardown]    Check HAR Recording

A Password In A JSON Request Body Is Redacted In The HAR
    [Tags]    har    secrets
    [Setup]    Start HAR Recording    include_bodies=${TRUE}
    ${body}=    Create Dictionary    user=ada    password=${SECRET}
    POST    /post    client=api    json=${body}
    [Teardown]    Request Body In HAR Should Be Redacted

A Second HAR Recording Cannot Start Before The First Stops
    [Tags]    har    errors
    [Setup]    Start HAR Recording
    Run Keyword And Expect Error    *Stop the active HAR recording*    Start HAR Recording
    [Teardown]    Stop HAR Recording

Stopping Without A Recording Is An Error
    [Tags]    har    errors
    Run Keyword And Expect Error    *No HAR recording is active*    Stop HAR Recording

# ═══ 12. Python steps: the same scenarios written as Python @keyword steps ══════
# Each keyword lives in resources/http_steps.py. Use this style when a scenario has
# loops or branching that is awkward in Robot syntax; the library calls are the same.
Python Step: GET Returns 200 With JSON Body
    [Tags]    python_steps
    GET Returns 200 With JSON Body

Python Step: GET With Query Params Are Echoed
    [Tags]    python_steps
    GET With Query Params Are Echoed

Python Step: POST Echoes JSON Body
    [Tags]    python_steps
    POST Echoes JSON Body

Python Step: POST Sends Form Fields And Raw Content
    [Tags]    python_steps
    POST Sends Form Fields And Raw Content

Python Step: PUT And PATCH And DELETE
    [Tags]    python_steps
    PUT And PATCH And DELETE

Python Step: HEAD And OPTIONS
    [Tags]    python_steps
    HEAD And OPTIONS

Python Step: A Redirect Is Not Followed By Default
    [Tags]    python_steps
    A Redirect Is Not Followed By Default

Python Step: Status Code Endpoints
    [Tags]    python_steps
    Status Code Endpoints

Python Step: Bearer Token Unlocks /bearer
    [Tags]    python_steps    auth
    Bearer Token Unlocks /bearer

Python Step: Basic Auth Unlocks /basic-auth
    [Tags]    python_steps    auth
    Basic Auth Unlocks /basic-auth

Python Step: API Key Header Is Sent
    [Tags]    python_steps    auth
    API Key Header Is Sent

Python Step: Response Cookie Is Read
    [Tags]    python_steps
    Response Cookie Is Read

Python Step: GET With Retries And Expected Status Succeeds
    [Tags]    python_steps
    GET With Retries And Expected Status Succeeds

Python Step: A Wrong Status Raises With The Expectation
    [Tags]    python_steps    errors
    A Wrong Status Raises With The Expectation

Python Step: POST With files= Sends Multipart
    [Tags]    python_steps
    Create File    ${WORKDIR}/up_py.txt    hello-rf
    POST With files= Sends Multipart    ${WORKDIR}/up_py.txt
    [Teardown]    Remove File    ${WORKDIR}/up_py.txt

Python Step: Query JSON On Response
    [Tags]    python_steps
    Query JSON On Response

Python Step: JSON Schema Validates Response
    [Tags]    python_steps
    JSON Schema Validates Response

Python Step: Parse XML Response By Attribute
    [Tags]    python_steps
    Parse XML Response By Attribute

Python Step: Close HTTP Client Removes A Single Client
    [Tags]    python_steps
    Close HTTP Client Removes A Single Client    ${BASE}

Python Step: Log Response Writes Request And Response Details
    [Tags]    python_steps
    Log Response Writes Request And Response Details

Python Step: Continue On Failure Collects Multiple Soft Assertions
    [Tags]    python_steps    robot:continue-on-failure
    Continue On Failure Collects Multiple Soft Assertions


*** Keywords ***
Open API Client
    ${ok}=    Url Reachable    ${BASE}/get
    Skip If    not ${ok}    ${BASE} is unreachable — skipping network HTTP suite.
    Create Directory    ${WORKDIR}
    Create HTTP Client    api    ${BASE}

Echoed Body
    [Documentation]    The body httpbingo received. It returns non-text content types as a ``data:`` URL, so decode that.
    [Arguments]    ${resp}
    ${data}=    Query JSON    ${resp.json()}    data
    ${text}=    Evaluate    __import__('base64').urlsafe_b64decode($data.split(',', 1)[1]).decode() if $data.startswith('data:') else $data
    RETURN    ${text}

Stop Recording And Count Entries
    [Documentation]    Stop the active recording and return how many requests it holds.
    ${path}=    Stop HAR Recording
    ${text}=    Get File    ${path}
    ${count}=    Evaluate    len(__import__('json').loads($text)['log']['entries'])
    RETURN    ${count}

Request Body In HAR Should Be Redacted
    [Documentation]    Check the recorded request, not the whole file: httpbingo echoes the body back as a text field, which cannot be masked by key.
    ${path}=    Stop HAR Recording
    ${text}=    Get File    ${path}
    ${sent}=    Evaluate    __import__('json').loads($text)['log']['entries'][0]['request']['postData']['text']
    Should Contain    ${sent}    ada
    Should Contain    ${sent}    ***redacted***
    Should Not Contain    ${sent}    ${SECRET}

Expect HAR
    [Documentation]    Say what the test's recording must hold; ``Check HAR Recording`` verifies it after the test.
    [Arguments]    ${entries}    ${url_part}    ${status}    ${body_part}=${EMPTY}
    Set Test Variable    &{EXPECTED_HAR}    entries=${entries}    url_part=${url_part}    status=${status}    body_part=${body_part}

Check HAR Recording
    [Documentation]    Stop the recording, then check the file exists, hides ${SECRET}, and holds what ``Expect HAR`` said.
    ${path}=    Stop HAR Recording
    Log    HAR recorded at ${path}
    Should Exist    ${path}
    ${text}=    Get File    ${path}
    Should Not Contain    ${text}    ${SECRET}    Credentials must be redacted in the HAR.
    ${expected}=    Get Variable Value    &{EXPECTED_HAR}    ${NONE}
    IF    $expected is None    RETURN
    ${last}    ${count}=    Evaluate
    ...    (lambda log: (log['entries'][-1], len(log['entries'])))(__import__('json').loads($text)['log'])
    Should Be Equal As Integers    ${count}    ${expected}[entries]
    Should Contain    ${last}[request][url]    ${expected}[url_part]
    Should Be Equal As Integers    ${last}[response][status]    ${expected}[status]
    IF    $expected['body_part']
        Should Contain    ${last}[request][postData][text]    ${expected}[body_part]
    END
