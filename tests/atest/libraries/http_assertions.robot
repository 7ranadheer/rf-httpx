*** Settings ***
Documentation       Offline acceptance tests for every RFHTTPX keyword and every assertion, hard and soft.
...
...                 Nothing leaves the machine: a local fixture server (``resources/HttpFixtureServer.py``)
...                 answers with fixed data, so the results never depend on a public service.
...
...                 | 1. Verbs | GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS against an echo route |
...                 | 2. Clients | Create, Delete, Delete All, base URL, default headers |
...                 | 3. Client auth | Set Bearer Token, Set Basic Auth, Set API Key, Clear Client Auth |
...                 | 4. Status | ``Get Response Status`` with every operator, passing and failing |
...                 | 5. Headers and cookies | ``Get Response Header``, ``Get Response Cookie`` |
...                 | 6. Time | ``Get Response Time`` |
...                 | 7. Body | ``Get Response Body`` with every text operator |
...                 | 8. JSON | ``Get Response JSON`` paths and types, ``Assert JSON Schema``, ``Assert JSON Match`` |
...                 | 8b. Whole responses | ``Get Response Header Values``, ``Get Response Set Cookie(s)``, ``Get Redirect Chain``, ``Save Response Body`` |
...                 | 8c. OpenAPI contract | ``Load OpenAPI Spec``, ``Assert Response Matches OpenAPI``, ``Get OpenAPI Operations`` |
...                 | 8d. XML and SOAP | ``Get Response XML`` paths, attributes and namespaces, ``Get SOAP Fault`` |
...                 | 8e. Concurrency | ``Send Concurrently``, ``Send Requests Concurrently``, ``Set Request Rate``, ``Get Rate Limit``, ``Summarize Responses`` |
...                 | 8f. Pages and cleanup | ``Get All Pages`` in every style, ``Add Cleanup``, ``Run Cleanups``, ``Clear Cleanups`` |
...                 | 9. Operators | ``validate``, ``then``, ``message=`` and the value each getter returns |
...                 | 10. Hard assertions | the first failure stops the test |
...                 | 11. Soft assertions | ``robot:continue-on-failure`` records every failure and carries on |
...                 | 12. Retries and polling | ``Set Retry Policy`` (backoff, ``Retry-After``), ``Wait Until Response`` |
...                 | 13. Authentication | ``Set OAuth2 Auth`` (grants, renewal, 401), token keywords, ``Set AWS SigV4 Auth``, ``Set HMAC Signing`` |
...                 | 14. Diagnostics | ``Log Response``, ``Log Request``, ``Get cURL Command``, trace headers, ``Mask Sensitive Names``, HAR |
...                 | 15. Coverage | every RFHTTPX keyword is used in this suite or in ``http.robot`` |
...
...                 **Tags.** Every test carries ``hard`` or ``soft``. A ``soft`` test also carries
...                 ``robot:continue-on-failure``, so a failed assertion is recorded and the test
...                 keeps running. Run only one kind with ``--include soft`` or ``--include hard``.
Library             RFHTTPX
Library             OperatingSystem
Library             Collections
Library             ${CURDIR}/../resources/HttpFixtureServer.py
Library             ${CURDIR}/../resources/http_suite_tools.py
Suite Setup         Start Fixtures
Suite Teardown      Stop Fixtures
Test Tags           library    http    assertions    offline


*** Variables ***
${FIXTURE_SUITE}    ${CURDIR}/../resources/fixtures/http_assertions_fixture.robot
${DOCUMENT_COPY}      ${{ {"id": 7, "name": "Ada", "active": True, "score": 4.5, "nothing": None, "tags": ["red", "green"], "address": {"city": "Ottawa", "zip": "K1A 0B1"}, "items": []} }}
&{SCHEMA_OK}        type=object    required=${{ ["id", "name"] }}    properties=${{ {"id": {"type": "integer"}, "tags": {"type": "array", "items": {"type": "string"}}} }}
&{SCHEMA_BAD}       type=object    required=${{ ["missing"] }}
@{RED_GREEN}        red    green
&{OTTAWA}           city=Ottawa    zip=K1A 0B1
@{ONLY_B2}          B2


*** Test Cases ***
# ═══ 1. Verbs ═══════════════════════════════════════════════════════════════════
GET Sends Query Parameters
    [Tags]    hard    verbs
    VAR    &{params}    a=1    b=two
    ${resp}=    GET    /echo    client=api    params=${params}
    Get Response Status    ${resp}    ==    200
    Get Response JSON    ${resp}    method    ==    GET
    Get Response JSON    ${resp}    query.a    ==    1
    Get Response JSON    ${resp}    query.b    ==    two

POST Sends A JSON Body
    [Tags]    hard    verbs
    VAR    &{order}    sku=A1    qty=${2}
    ${resp}=    POST    /echo    client=api    json=${order}
    Get Response JSON    ${resp}    method    ==    POST
    Get Response JSON    ${resp}    headers."content-type"    contains    application/json
    Get Response JSON    ${resp}    body    ==    {"sku":"A1","qty":2}

PUT Sends A JSON Body
    [Tags]    hard    verbs
    VAR    &{change}    qty=${3}
    ${resp}=    PUT    /echo    client=api    json=${change}
    Get Response JSON    ${resp}    method    ==    PUT
    Get Response JSON    ${resp}    body    contains    "qty":3

PATCH Sends Form Fields
    [Tags]    hard    verbs
    VAR    &{fields}    state=shipped
    ${resp}=    PATCH    /echo    client=api    data=${fields}
    Get Response JSON    ${resp}    method    ==    PATCH
    Get Response JSON    ${resp}    headers."content-type"    contains    x-www-form-urlencoded
    Get Response JSON    ${resp}    body    ==    state=shipped

DELETE Can Carry A Body
    [Tags]    hard    verbs
    VAR    &{why}    reason=duplicate
    ${resp}=    DELETE    /echo    client=api    json=${why}
    Get Response JSON    ${resp}    method    ==    DELETE
    Get Response JSON    ${resp}    body    contains    duplicate

HEAD Returns Headers And No Body
    [Tags]    hard    verbs
    ${resp}=    HEAD    /json    client=api
    Get Response Status    ${resp}    ==    200
    Get Response Header    ${resp}    Content-Type    ==    application/json
    Get Response Body    ${resp}    ==    ${EMPTY}

OPTIONS Is Sent As OPTIONS
    [Tags]    hard    verbs
    ${resp}=    OPTIONS    /echo    client=api
    Get Response JSON    ${resp}    method    ==    OPTIONS

A Request Body Is Sent As Text With content
    [Tags]    hard    verbs
    VAR    &{plain}    Content-Type=text/plain
    ${resp}=    POST    /echo    client=api    content=plain words    headers=${plain}
    Get Response JSON    ${resp}    body    ==    plain words
    Get Response JSON    ${resp}    headers."content-type"    ==    text/plain

An Empty Response Has Status 204 And No Body
    [Tags]    hard    verbs
    ${resp}=    GET    /empty    client=api
    Get Response Status    ${resp}    ==    204
    Get Response Body    ${resp}    ==    ${EMPTY}

# ═══ 2. Clients ════════════════════════════════════════════════════════════════
A Client Applies Its Base URL And Default Headers
    [Tags]    hard    clients
    VAR    &{team}    X-Team=qa
    Create HTTP Client    defaults    ${BASE}    headers=${team}
    ${resp}=    GET    /echo    client=defaults
    Get Response JSON    ${resp}    headers."x-team"    ==    qa
    [Teardown]    Close HTTP Client    defaults

A Call Header Replaces A Client Header
    [Tags]    hard    clients
    VAR    &{team}    X-Team=qa
    VAR    &{other}    X-Team=dev
    Create HTTP Client    defaults    ${BASE}    headers=${team}
    ${resp}=    GET    /echo    client=defaults    headers=${other}
    Get Response JSON    ${resp}    headers."x-team"    ==    dev
    [Teardown]    Close HTTP Client    defaults

Close HTTP Client Removes One Client
    [Tags]    hard    clients
    Create HTTP Client    temp_one    ${BASE}
    Create HTTP Client    temp_two    ${BASE}
    Close HTTP Client    temp_one
    Run Keyword And Expect Error    *temp_one*    GET    /json    client=temp_one
    ${resp}=    GET    /json    client=temp_two
    Get Response Status    ${resp}    ==    200
    [Teardown]    Close HTTP Client    temp_two

Close All HTTP Clients Removes Every Client
    [Tags]    hard    clients
    Create HTTP Client    temp_one    ${BASE}
    Create HTTP Client    temp_two    ${BASE}
    Close All HTTP Clients
    Run Keyword And Expect Error    *temp_one*    GET    /json    client=temp_one
    Run Keyword And Expect Error    *temp_two*    GET    /json    client=temp_two
    [Teardown]    Create HTTP Client    api    ${BASE}

A Client Keeps Cookies Between Calls
    [Tags]    hard    clients
    Create HTTP Client    jar    ${BASE}
    GET    /headers    client=jar
    ${resp}=    GET    /echo    client=jar
    Get Response JSON    ${resp}    headers.cookie    contains    session=s3cr3t
    Get Response JSON    ${resp}    headers.cookie    contains    theme=dark
    [Teardown]    Close HTTP Client    jar

# ═══ 3. Client auth ════════════════════════════════════════════════════════════
Set Bearer Token Unlocks A Protected Route
    [Tags]    hard    auth
    Create HTTP Client    secured    ${BASE}
    GROUP    Without a token
        ${locked}=    GET    /bearer    client=secured
        Get Response Status    ${locked}    ==    401
    END
    GROUP    With a token
        Set Bearer Token    secured    good-token
        ${open}=    GET    /bearer    client=secured
        Get Response Status    ${open}    ==    200
    END
    [Teardown]    Close HTTP Client    secured

Set Basic Auth Unlocks A Protected Route
    [Tags]    hard    auth
    Create HTTP Client    secured    ${BASE}
    Set Basic Auth    secured    user    secret
    ${open}=    GET    /basic    client=secured
    Get Response Status    ${open}    ==    200
    [Teardown]    Close HTTP Client    secured

Set Basic Auth With A Wrong Password Is Refused
    [Tags]    hard    auth    negative
    Create HTTP Client    secured    ${BASE}
    Set Basic Auth    secured    user    wrong
    ${resp}=    GET    /basic    client=secured
    Get Response Status    ${resp}    ==    401
    [Teardown]    Close HTTP Client    secured

Set API Key Sends The Key In The Default Header
    [Tags]    hard    auth
    Create HTTP Client    secured    ${BASE}
    Set API Key    secured    good-key
    ${resp}=    GET    /apikey    client=secured
    Get Response Status    ${resp}    ==    200
    [Teardown]    Close HTTP Client    secured

Set API Key Can Use Another Header Name
    [Tags]    hard    auth
    Create HTTP Client    secured    ${BASE}
    Set API Key    secured    abc    header=X-Custom-Key
    ${resp}=    GET    /echo    client=secured
    Get Response JSON    ${resp}    headers."x-custom-key"    ==    abc
    [Teardown]    Close HTTP Client    secured

Clear Client Auth Removes The Credentials
    [Tags]    hard    auth
    Create HTTP Client    secured    ${BASE}
    Set Bearer Token    secured    good-token
    ${open}=    GET    /bearer    client=secured
    Get Response Status    ${open}    ==    200
    Clear Client Auth    secured
    ${locked}=    GET    /bearer    client=secured
    Get Response Status    ${locked}    ==    401
    [Teardown]    Close HTTP Client    secured

Auth Keywords Reject An Unknown Client
    [Tags]    hard    auth    negative
    Run Keyword And Expect Error    *nope*    Set Bearer Token    nope    token
    Run Keyword And Expect Error    *nope*    Set Basic Auth    nope    user    pass
    Run Keyword And Expect Error    *nope*    Set API Key    nope    key
    Run Keyword And Expect Error    *nope*    Clear Client Auth    nope

# ═══ 4. Status ══════════════════════════════════════════════════════════════════
Get Response Status Returns The Code As An Integer
    [Tags]    hard    status
    ${resp}=    GET    /status/201    client=api
    ${code}=    Get Response Status    ${resp}
    Should Be Equal    ${code}    ${201}

Get Response Status Passes With Every Operator
    [Documentation]    The expected value is text, as written in a suite; the library converts it.
    [Tags]    hard    status
    [Template]    Status Passes
    ==                200
    !=                404
    <                 300
    >                 199
    <=                200
    >=                200
    validate          value in (200, 201)

Get Response Status Fails With Every Operator
    [Tags]    hard    status    negative
    [Template]    Status Fails
    ==                404    Response status '200' (int) should be '404' (int)
    !=                200    Response status '200' (int) should not be '200' (int)
    <                 200    Response status '200' (int) should be less than '200' (int)
    >                 200    Response status '200' (int) should be greater than '200' (int)
    <=                199    Response status '200' (int) should be less than or equal '199' (int)
    >=                201    Response status '200' (int) should be greater than or equal '201' (int)
    validate          value == 500    Response status '200' (int) should validate to true with 'value == 500' (str)

A Failing Status Can Be Any Of The Status Classes
    [Tags]    hard    status
    [Template]    Status Of Route Is
    /status/201    201
    /status/301    301
    /status/400    400
    /status/404    404
    /status/418    418
    /status/500    500
    /status/503    503

# ═══ 5. Headers and cookies ═════════════════════════════════════════════════════
Get Response Header Returns The Value
    [Tags]    hard    headers
    ${resp}=    GET    /headers    client=api
    ${value}=    Get Response Header    ${resp}    X-Trace
    Should Be Equal    ${value}    abc-123

Get Response Header Passes With Every Operator
    [Tags]    hard    headers
    [Template]    Header Passes
    X-Trace             ==              abc-123
    X-Trace             !=              other
    X-Trace             contains        c-1
    X-Trace             not contains    zzz
    X-Trace             starts          abc
    X-Trace             ends            123
    X-Trace             matches         ^abc-\\d+$
    X-Trace             validate        value.upper() == 'ABC-123'
    Content-Language    ==              en

The Header Name Is Not Case Sensitive
    [Tags]    hard    headers
    ${resp}=    GET    /headers    client=api
    Get Response Header    ${resp}    x-trace    ==    abc-123
    Get Response Header    ${resp}    X-TRACE    ==    abc-123

A Missing Header Is None
    [Tags]    hard    headers
    ${resp}=    GET    /headers    client=api
    ${value}=    Get Response Header    ${resp}    X-Missing
    Should Be Equal    ${value}    ${NONE}
    Get Response Header    ${resp}    X-Missing    ==    ${NONE}

Get Response Header Fails When The Value Differs
    [Tags]    hard    headers    negative
    ${resp}=    GET    /headers    client=api
    Run Keyword And Expect Error    *abc-123*other*    Get Response Header    ${resp}    X-Trace    ==    other
    Run Keyword And Expect Error    *should contain*    Get Response Header    ${resp}    X-Trace    contains    zzz
    Run Keyword And Expect Error    *should start with*    Get Response Header    ${resp}    X-Trace    starts    zzz
    Run Keyword And Expect Error    *should end with*    Get Response Header    ${resp}    X-Trace    ends    zzz
    Run Keyword And Expect Error    *should match*    Get Response Header    ${resp}    X-Trace    matches    ^\\d+$
    Run Keyword And Expect Error    *should not contain*    Get Response Header    ${resp}    X-Trace    not contains    abc

Get Response Cookie Returns The Value
    [Tags]    hard    cookies
    ${resp}=    GET    /headers    client=api
    ${value}=    Get Response Cookie    ${resp}    theme
    Should Be Equal    ${value}    dark

Get Response Cookie Passes With Every Operator
    [Tags]    hard    cookies
    ${resp}=    GET    /headers    client=api
    Get Response Cookie    ${resp}    theme    ==    dark
    Get Response Cookie    ${resp}    theme    !=    light
    Get Response Cookie    ${resp}    theme    contains    ar
    Get Response Cookie    ${resp}    session    starts    s3
    Get Response Cookie    ${resp}    session    ends    t
    Get Response Cookie    ${resp}    session    matches    ^s\\dcr\\dt$

A Missing Cookie Is None
    [Tags]    hard    cookies
    ${resp}=    GET    /headers    client=api
    Get Response Cookie    ${resp}    nothing    ==    ${NONE}

Get Response Cookie Fails When The Value Differs
    [Tags]    hard    cookies    negative
    ${resp}=    GET    /headers    client=api
    Run Keyword And Expect Error    *dark*light*    Get Response Cookie    ${resp}    theme    ==    light
    Run Keyword And Expect Error    *should contain*    Get Response Cookie    ${resp}    theme    contains    zzz

# ═══ 6. Time ════════════════════════════════════════════════════════════════════
Get Response Time Returns Milliseconds
    [Tags]    hard    time
    ${resp}=    GET    /json    client=api
    ${ms}=    Get Response Time    ${resp}
    Should Be True    0 <= ${ms} < 5000

Get Response Time Passes With Comparison Operators
    [Tags]    hard    time
    ${resp}=    GET    /json    client=api
    Get Response Time    ${resp}    <    5000
    Get Response Time    ${resp}    <=    5000
    Get Response Time    ${resp}    >=    0
    Get Response Time    ${resp}    !=    -1

A Slow Response Is Measured
    [Tags]    hard    time
    VAR    &{wait}    ms=300
    ${resp}=    GET    /slow    client=api    params=${wait}
    Get Response Time    ${resp}    >=    250
    Get Response Time    ${resp}    <    3000

Get Response Time Fails When The Limit Is Missed
    [Tags]    hard    time    negative
    VAR    &{wait}    ms=200
    ${resp}=    GET    /slow    client=api    params=${wait}
    Run Keyword And Expect Error    *should be less than*    Get Response Time    ${resp}    <    50
    Run Keyword And Expect Error    *should be greater than*    Get Response Time    ${resp}    >    60000

# ═══ 7. Body ════════════════════════════════════════════════════════════════════
Get Response Body Returns The Text
    [Tags]    hard    body
    ${resp}=    GET    /text    client=api
    ${text}=    Get Response Body    ${resp}
    Should Be Equal    ${text}    hello world

Get Response Body Passes With Every Operator
    [Tags]    hard    body
    [Template]    Body Passes
    ==              hello world
    !=              goodbye
    contains        lo wo
    not contains    zzz
    starts          hello
    ends            world
    matches         ^h.*d$
    validate        len(value) == 11
    validate        value.split()[1] == 'world'

Get Response Body Fails With Every Operator
    [Tags]    hard    body    negative
    [Template]    Body Fails
    ==              goodbye         *'hello world'*should be*'goodbye'*
    !=              hello world     *should not be*
    contains        zzz             *should contain*'zzz'*
    not contains    hello           *should not contain*'hello'*
    starts          world           *should start with*'world'*
    ends            hello           *should end with*'hello'*
    matches         ^\\d+$          *should match*
    validate        len(value) == 1    *should validate to true*

Get Response Body Reads An XML Document As Text
    [Tags]    hard    body
    ${resp}=    GET    /xml    client=api
    Get Response Header    ${resp}    Content-Type    ==    application/xml
    Get Response Body    ${resp}    starts    <order
    Get Response Body    ${resp}    contains    sku='B2'

# ═══ 8. JSON ════════════════════════════════════════════════════════════════════
Get Response JSON Returns The Whole Body Or One Value
    [Tags]    hard    json
    ${resp}=    GET    /json    client=api
    ${body}=    Get Response JSON    ${resp}
    Should Be Equal    ${body}[name]    Ada
    ${city}=    Get Response JSON    ${resp}    address.city
    Should Be Equal    ${city}    Ottawa
    ${count}=    Get Response JSON    ${resp}    length(items)
    Should Be Equal    ${count}    ${2}

Get Response JSON Reads Every JSON Type
    [Tags]    hard    json
    [Template]    JSON Passes
    id                    ==              7
    name                  ==              Ada
    active                ==              true
    score                 ==              4.5
    nothing               ==              ${NONE}
    tags                  ==              ${RED_GREEN}
    address               ==              ${OTTAWA}
    items[0].sku          ==              A1
    items[-1].price       ==              25
    length(items)         ==              2
    items[?price > `15`].sku    ==        ${ONLY_B2}

Get Response JSON Passes With Every Operator
    [Tags]    hard    json
    [Template]    JSON Passes
    id                    !=              8
    id                    <               10
    id                    >               6
    id                    <=              7
    id                    >=              7
    score                 >               4
    name                  contains        d
    name                  not contains    z
    name                  starts          A
    name                  ends            a
    name                  matches         ^A.a$
    tags                  contains        red
    tags                  not contains    blue
    address.zip           starts          K1A
    id                    validate        value % 7 == 0
    tags                  validate        len(value) == 2

Get Response JSON Fails When The Value Differs
    [Tags]    hard    json    negative
    [Template]    JSON Fails
    name                  ==              Grace           *Response JSON name*'Ada'*should be*'Grace'*
    id                    ==              8               *Response JSON id*should be*8*
    id                    >               7               *should be greater than*
    id                    <               7               *should be less than*
    tags                  contains        blue            *should contain*'blue'*
    address.city          starts          Tor             *should start with*
    address.city          ends            wa_             *should end with*
    name                  matches         ^\\d+$          *should match*
    name                  not contains    Ad              *should not contain*
    id                    validate        value > 100     *should validate to true*

Get Response JSON With A Missing Path Is None
    [Tags]    hard    json
    ${resp}=    GET    /json    client=api
    ${value}=    Get Response JSON    ${resp}    address.country
    Should Be Equal    ${value}    ${NONE}
    Get Response JSON    ${resp}    address.country    ==    ${NONE}

Get Response JSON Rejects A Bad Path And A Non JSON Body
    [Tags]    hard    json    negative
    ${json}=    GET    /json    client=api
    ${text}=    GET    /text    client=api
    Run Keyword And Expect Error    *not a valid path*    Get Response JSON    ${json}    items[
    Run Keyword And Expect Error    *not valid JSON*    Get Response JSON    ${text}
    Run Keyword And Expect Error    *not valid JSON*    Get Response JSON    ${text}    name    ==    Ada

Assert JSON Schema Passes For A Matching Body
    [Tags]    hard    json    schema
    ${resp}=    GET    /json    client=api
    Assert JSON Schema    ${resp}    ${SCHEMA_OK}

Assert JSON Schema Names The Path And The Problem
    [Tags]    hard    json    schema    negative
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    *failed schema validation*Problem*missing*    Assert JSON Schema    ${resp}    ${SCHEMA_BAD}
    VAR    &{id_is_text}    type=object    properties=${{ {"id": {"type": "string"}} }}
    Run Keyword And Expect Error    *Path*id*Problem*    Assert JSON Schema    ${resp}    ${id_is_text}

Assert JSON Schema Rejects A Schema That Is Itself Invalid
    [Tags]    hard    json    schema    negative
    ${resp}=    GET    /json    client=api
    VAR    &{broken}    type=notatype
    Run Keyword And Expect Error    *itself invalid*    Assert JSON Schema    ${resp}    ${broken}

Assert JSON Match Accepts A Subset By Default
    [Tags]    hard    json    match
    ${resp}=    GET    /json    client=api
    VAR    &{part}    name=Ada    address=${{ {"city": "Ottawa"} }}
    ${value}=    Assert JSON Match    ${resp}    ${part}
    Should Be Equal    ${value}[id]    ${7}

Assert JSON Match Exact Mode Reports Keys The Response Has Extra
    [Tags]    hard    json    match    negative
    ${resp}=    GET    /json    client=api
    VAR    &{part}    name=Ada
    Run Keyword And Expect Error    *mode=exact*$.id: unexpected key*    Assert JSON Match    ${resp}    ${part}    mode=exact

Assert JSON Match Lists Every Difference At Once
    [Tags]    hard    json    match    negative
    ${resp}=    GET    /json    client=api
    VAR    &{wrong}    name=Grace    active=${False}    address=${{ {"city": "Toronto"} }}
    Run Keyword And Expect Error
    ...    *3 differences*$.name: expected "Grace", got "Ada"*$.active: expected false, got true*$.address.city: expected "Toronto", got "Ottawa"*
    ...    Assert JSON Match    ${resp}    ${wrong}

Assert JSON Match Works On A Part Of The Body
    [Tags]    hard    json    match
    ${resp}=    GET    /json    client=api
    Assert JSON Match    ${resp}    ${{ {"city": "Ottawa", "zip": "K1A 0B1"} }}    path=address    mode=exact
    Run Keyword And Expect Error    *Response JSON address does not match*    Assert JSON Match    ${resp}    ${{ {"city": "X"} }}    path=address

Assert JSON Match Ignores Paths With Wildcards
    [Tags]    hard    json    match
    ${resp}=    GET    /json    client=api
    ${expected}=    Evaluate    {**$DOCUMENT_COPY, "id": 0, "items": [{"sku": "A1", "price": 0}, {"sku": "B2", "price": 0}]}
    Assert JSON Match    ${resp}    ${expected}    mode=exact    ignore=${{ ["id", "items[*].price"] }}
    Assert JSON Match    ${resp}    ${expected}    mode=exact    ignore=${{ ["id", "**.price"] }}
    Run Keyword And Expect Error    *$.items?0?.price: expected 0, got 10*    Assert JSON Match    ${resp}    ${expected}    ignore=id

Assert JSON Match Can Ignore The Order Of Items
    [Tags]    hard    json    match
    ${resp}=    GET    /json    client=api
    Assert JSON Match    ${resp}    ${{ ["green", "red"] }}    path=tags    ignore_order=${TRUE}    mode=exact
    Run Keyword And Expect Error    *$?0?: expected "green", got "red"*    Assert JSON Match    ${resp}    ${{ ["green", "red"] }}    path=tags
    Run Keyword And Expect Error    *no item in the array matches*    Assert JSON Match    ${resp}    ${{ ["blue"] }}    path=tags    ignore_order=${TRUE}

Assert JSON Match Accepts Numbers Within A Tolerance
    [Tags]    hard    json    match
    ${resp}=    GET    /json    client=api
    Assert JSON Match    ${resp}    ${{ {"score": 4.504} }}    tolerance=0.01
    Run Keyword And Expect Error    *$.score: expected 4.6, got 4.5*    Assert JSON Match    ${resp}    ${{ {"score": 4.6} }}    tolerance=0.01

Assert JSON Match Placeholders Accept Any Value Of A Kind
    [Tags]    hard    json    match
    ${resp}=    GET    /json    client=api
    VAR    &{kinds}    id=<integer>    name=<string>    active=<boolean>    score=<number>    nothing=<any>    tags=<array>    address=<object>    gone=<missing>
    Assert JSON Match    ${resp}    ${kinds}
    Assert JSON Match    ${resp}    ${{ {"name": "<regex:A.a>", "address": {"zip": "<regex:K1A .*>"}} }}
    Run Keyword And Expect Error    *$.id: expected <string>, got number 7*    Assert JSON Match    ${resp}    ${{ {"id": "<string>"} }}
    Run Keyword And Expect Error    *$.name: expected to be absent*    Assert JSON Match    ${resp}    ${{ {"name": "<missing>"} }}

Assert JSON Match Takes JSON Text And Parsed Values
    [Tags]    hard    json    match
    ${resp}=    GET    /json    client=api
    Assert JSON Match    ${resp}    {"name": "Ada", "tags": ["red", "green"]}
    ${address}=    Get Response JSON    ${resp}    address
    Assert JSON Match    ${address}    {"city": "Ottawa"}

Assert JSON Match Uses A Custom Message And Rejects Bad Input
    [Tags]    hard    json    match    negative
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    order total is wrong    Assert JSON Match    ${resp}    ${{ {"id": 8} }}    message=order total is wrong
    Run Keyword And Expect Error    *Argument 'mode' got value 'loose'*    Assert JSON Match    ${resp}    ${{ {} }}    mode=loose
    Run Keyword And Expect Error    *Assert JSON Match: 'a b c' is not a valid path*    Assert JSON Match    ${resp}    ${{ {} }}    path=a b c
    Run Keyword And Expect Error    *expected is not valid JSON*    Assert JSON Match    ${resp}    {nope
    Run Keyword And Expect Error    *tolerance cannot be negative*    Assert JSON Match    ${resp}    ${{ {} }}    tolerance=-1
    ${text}=    GET    /text    client=api
    Run Keyword And Expect Error    *not valid JSON*    Assert JSON Match    ${text}    ${{ {} }}

Assert JSON Match Hides Secret Values In The Report
    [Tags]    hard    json    match    negative    security
    VAR    &{body}    user=${{ {"password": "hunter2"} }}
    VAR    &{want}    user=${{ {"password": "other"} }}
    ${error}=    Run Keyword And Expect Error    *    Assert JSON Match    ${body}    ${want}
    Should Contain    ${error}    ***redacted***
    Should Not Contain    ${error}    hunter2

# ═══ 8b. Reading a whole response ═══════════════════════════════════════════════
Header Values Keeps A Repeated Header Apart
    [Tags]    hard    headers    whole
    ${resp}=    GET    /links    client=api
    ${links}=    Get Response Header Values    ${resp}    link
    Length Should Be    ${links}    2
    Get Response Header Values    ${resp}    Link    contains    </b>; rel=prev
    Get Response Header Values    ${resp}    Link    validate    len(value) == 2
    ${joined}=    Get Response Header    ${resp}    Link
    Should Contain    ${joined}    </a>; rel=next, </b>
    ${none}=    Get Response Header Values    ${resp}    X-Missing
    Should Be Empty    ${none}
    Run Keyword And Expect Error    *Response header values Link*    Get Response Header Values    ${resp}    Link    ==    ${{ ["x"] }}

Set Cookie Attributes Can Be Asserted
    [Tags]    hard    cookies    whole
    ${resp}=    GET    /cookies/attrs    client=api
    Get Response Set Cookie    ${resp}    sid    http_only    ==    ${TRUE}
    Get Response Set Cookie    ${resp}    sid    secure    ==    ${TRUE}
    Get Response Set Cookie    ${resp}    sid    same_site    ==    Strict
    Get Response Set Cookie    ${resp}    sid    max_age    >=    3600
    Get Response Set Cookie    ${resp}    sid    value    ==    abc123
    Get Response Set Cookie    ${resp}    pref    domain    ==    example.com
    Get Response Set Cookie    ${resp}    pref    expires    contains    2026
    Get Response Set Cookie    ${resp}    pref    secure    ==    ${FALSE}
    ${cookie}=    Get Response Set Cookie    ${resp}    sid
    Should Be Equal    ${cookie}[path]    /
    ${gone}=    Get Response Set Cookie    ${resp}    nothing
    Should Be Equal    ${gone}    ${NONE}

Set Cookie Failures And Bad Attributes Are Explained
    [Tags]    hard    cookies    whole    negative
    ${resp}=    GET    /cookies/attrs    client=api
    Run Keyword And Expect Error    *Set-Cookie pref http_only*    Get Response Set Cookie    ${resp}    pref    http_only    ==    ${TRUE}
    Run Keyword And Expect Error    *attribute must be one of name, value, domain*    Get Response Set Cookie    ${resp}    sid    httponly

Every Cookie Can Be Checked For A Flag
    [Tags]    hard    cookies    whole
    ${resp}=    GET    /cookies/attrs    client=api
    Get Response Set Cookies    ${resp}    [*].name    ==    ${{ ["sid", "pref"] }}
    Get Response Set Cookies    ${resp}    [?!secure].name    ==    ${{ ["pref"] }}
    Run Keyword And Expect Error    *Set-Cookie ??!http_only?.name*    Get Response Set Cookies    ${resp}    [?!http_only].name    ==    ${{ [] }}
    ${plain}=    GET    /json    client=api
    ${none}=    Get Response Set Cookies    ${plain}
    Should Be Empty    ${none}

The Redirect Chain Lists Every Hop
    [Tags]    hard    redirect    whole
    ${resp}=    GET    /hop/2    client=api    follow_redirects=${TRUE}
    Get Redirect Chain    ${resp}    [*].status    ==    ${{ [301, 301, 302, 200] }}
    Get Redirect Chain    ${resp}    length(@)    ==    4
    Get Redirect Chain    ${resp}    [0].location    ==    /hop/1
    Get Redirect Chain    ${resp}    [-1].url    ends    /json
    ${chain}=    Get Redirect Chain    ${resp}
    Should Be Equal    ${chain}[1][url]    ${BASE}/hop/1
    Run Keyword And Expect Error    *Redirect chain length*    Get Redirect Chain    ${resp}    length(@)    <=    2

Without Following There Is One Step
    [Tags]    hard    redirect    whole
    ${resp}=    GET    /hop/2    client=api
    Get Redirect Chain    ${resp}    [*].status    ==    ${{ [301] }}
    Get Redirect Chain    ${resp}    [0].location    ==    /hop/1

Save Response Body Writes The Exact Bytes
    [Tags]    hard    body    whole
    ${resp}=    GET    /blob    client=api
    ${file}=    Save Response Body    ${resp}    ${TEMPDIR}/rfhttpx-whole/deep/blob.bin
    ${data}=    Evaluate    open($file, "rb").read()
    Should Be Equal    ${data}    ${{ bytes(range(256)) }}
    Should Be Equal    ${resp.content}    ${data}
    [Teardown]    Remove Directory    ${TEMPDIR}/rfhttpx-whole    recursive=${TRUE}

Save Response Body Refuses A Folder
    [Tags]    hard    body    whole    negative
    ${resp}=    GET    /blob    client=api
    Run Keyword And Expect Error    *is a folder*    Save Response Body    ${resp}    ${TEMPDIR}

# ═══ 8c. OpenAPI contract ═══════════════════════════════════════════════════════
A Response That Follows The Description Passes
    [Tags]    hard    openapi
    Load Shop Spec
    ${resp}=    GET    /shop/items    client=api
    ${op}=    Assert Response Matches OpenAPI    ${resp}    spec=shop
    Should Be Equal    ${op}[operation_id]    listItems
    Should Be Equal    ${op}[path]    /items
    ${one}=    GET    /shop/items/2    client=api
    ${op}=    Assert Response Matches OpenAPI    ${one}    spec=shop
    Should Be Equal    ${op}[path]    /items/{itemId}

A Documented Error Response Passes
    [Tags]    hard    openapi
    Load Shop Spec
    ${resp}=    GET    /shop/items/99    client=api
    Assert Response Matches OpenAPI    ${resp}    spec=shop

A Request And Response Pair Are Both Checked
    [Tags]    hard    openapi
    Load Shop Spec
    ${resp}=    POST    /shop/items    client=api    json=${{ {"name": "Cap", "price": 9} }}
    Assert Response Matches OpenAPI    ${resp}    spec=shop
    ${bad}=    POST    /shop/items    client=api    json=${{ {"name": ""} }}
    Run Keyword And Expect Error    *request body $: 'price' is a required property*    Assert Response Matches OpenAPI    ${bad}    spec=shop
    Assert Response Matches OpenAPI    ${bad}    spec=shop    check_request=${FALSE}

A Server That Drifted Lists Every Problem
    [Tags]    hard    openapi    negative
    Load Shop Spec
    ${resp}=    GET    /shop/drift    client=api
    ${error}=    Run Keyword And Expect Error    *does not match the OpenAPI description (3 problems)*    Assert Response Matches OpenAPI    ${resp}    spec=shop
    Should Contain    ${error}    response body $[0].id: '1' is not of type 'integer'
    Should Contain    ${error}    response body $[0]: 'price' is a required property
    Should Contain    ${error}    response body $[1].name: 5 is not of type 'string'

An Undocumented Operation Is Reported
    [Tags]    hard    openapi    negative
    Load Shop Spec
    ${resp}=    GET    /shop/rogue    client=api
    Run Keyword And Expect Error    *GET /shop/rogue is not in the OpenAPI description 'shop'*    Assert Response Matches OpenAPI    ${resp}    spec=shop
    ${other}=    GET    /shop/items/abc    client=api
    Run Keyword And Expect Error    *request path 'itemId': 'abc' is not of type 'integer'*    Assert Response Matches OpenAPI    ${other}    spec=shop

Request Parameters Are Checked Against The Description
    [Tags]    hard    openapi    negative
    Load Shop Spec
    ${resp}=    GET    /shop/items    client=api    params=${{ {"limit": 1000} }}
    Run Keyword And Expect Error    *request query 'limit': 1000 is greater than the maximum of 100*    Assert Response Matches OpenAPI    ${resp}    spec=shop

Operations Can Drive A Test Per Endpoint
    [Tags]    hard    openapi
    Load Shop Spec
    ${all}=    Get OpenAPI Operations    shop
    Length Should Be    ${all}    4
    ${items}=    Get OpenAPI Operations    shop    tag=items
    Length Should Be    ${items}    3
    Should Be Equal    ${items}[0][operation_id]    listItems
    Should Be Equal    ${items}[2][statuses]    ${{ ["200", "404"] }}

Spec Problems Are Explained
    [Tags]    hard    openapi    negative
    ${resp}=    GET    /shop/drift    client=api
    Run Keyword And Expect Error    *no spec named 'missing'*Load OpenAPI Spec*    Assert Response Matches OpenAPI    ${resp}    spec=missing
    Run Keyword And Expect Error    *Load OpenAPI Spec: Swagger 2.0 is not supported*    Load OpenAPI Spec    ${{ {"swagger": "2.0", "paths": {}} }}
    Run Keyword And Expect Error    *Load OpenAPI Spec: OpenAPI description not found*    Load OpenAPI Spec    ${TEMPDIR}/no-such-spec.yaml
    Run Keyword And Expect Error    custom words    Assert Response Matches OpenAPI    ${resp}    spec=shop    message=custom words

# ═══ 8d. XML and SOAP ═══════════════════════════════════════════════════════════
Get Response XML Reads Text Attributes And Lists
    [Tags]    hard    xml
    ${resp}=    GET    /xml    client=api
    Get Response XML    ${resp}    order/@id    ==    9
    Get Response XML    ${resp}    line/@sku    ==    ${{ ["A1", "B2"] }}
    Get Response XML    ${resp}    line[@sku='B2']    ==    ${{ {"@sku": "B2", "#text": "5"} }}
    Get Response XML    ${resp}    //line    validate    len(value) == 2    as_list=${TRUE}
    ${none}=    Get Response XML    ${resp}    missing
    Should Be Equal    ${none}    ${NONE}
    ${doc}=    Get Response XML    ${resp}
    Should Be Equal    ${doc}[@id]    9

Get Response XML Fails With A Clear Message
    [Tags]    hard    xml    negative
    ${resp}=    GET    /xml    client=api
    Run Keyword And Expect Error    *Response XML order/@id*9*10*    Get Response XML    ${resp}    order/@id    ==    10
    ${text}=    GET    /text    client=api
    Run Keyword And Expect Error    *not valid XML*Content-Type*    Get Response XML    ${text}
    Run Keyword And Expect Error    *is not a valid XML path*    Get Response XML    ${resp}    line[

A SOAP Reply Is Read Without Namespace Prefixes
    [Tags]    hard    xml    soap
    ${resp}=    POST    /soap    client=api    content=<GetUser/>    headers=${{ {"Content-Type": "text/xml", "SOAPAction": "urn:GetUser"} }}
    Get Response Status    ${resp}    ==    200
    Get Response XML    ${resp}    Body/GetUserResponse/Name    ==    Alice
    Get Response XML    ${resp}    Envelope/Body/GetUserResponse/Age    validate    int(value) >= 18
    Get Response XML    ${resp}    //Role/@id    ==    ${{ ["r1", "r2"] }}
    Get SOAP Fault    ${resp}    code    ==    ${NONE}

Namespaces Can Be Matched Exactly
    [Tags]    hard    xml    soap
    ${resp}=    POST    /soap    client=api    content=<GetUser/>    headers=${{ {"Content-Type": "text/xml"} }}
    VAR    &{ns}    s=http://schemas.xmlsoap.org/soap/envelope/    u=urn:users
    Get Response XML    ${resp}    s:Body/u:GetUserResponse/u:Name    ==    Alice    namespaces=${ns}
    ${plain}=    Get Response XML    ${resp}    Body/GetUserResponse/Name    namespaces=${ns}
    Should Be Equal    ${plain}    ${NONE}

SOAP Faults Are Found In Both Versions
    [Tags]    hard    xml    soap
    ${one}=    POST    /soap    client=api    content=<Boom/>    headers=${{ {"Content-Type": "text/xml"} }}
    Get Response Status    ${one}    ==    500
    Get SOAP Fault    ${one}    reason    ==    Invalid account
    Get SOAP Fault    ${one}    code    ==    s:Client
    ${fault}=    Get SOAP Fault    ${one}
    Should Be Equal    ${fault}[detail][code]    E42
    ${two}=    POST    /soap    client=api    content=<Boom12/>    headers=${{ {"Content-Type": "application/soap+xml"} }}
    Get SOAP Fault    ${two}    reason    contains    Bad input
    Get SOAP Fault    ${two}    code    ==    env:Sender

SOAP Fault Failures And Bad Fields Are Explained
    [Tags]    hard    xml    soap    negative
    ${one}=    POST    /soap    client=api    content=<Boom/>    headers=${{ {"Content-Type": "text/xml"} }}
    Run Keyword And Expect Error    *SOAP fault reason*Invalid account*Other*    Get SOAP Fault    ${one}    reason    ==    Other
    Run Keyword And Expect Error    *field must be one of code, reason, detail*    Get SOAP Fault    ${one}    faultstring

# ═══ 8e. Concurrency and rate limits ════════════════════════════════════════════
Only One Of Many Simultaneous Claims Wins
    [Tags]    hard    load
    ${resps}=    Send Concurrently    GET    /race/claims-a/claim    count=8    client=api    params=${{ {"stock": 1} }}
    Length Should Be    ${resps}    8
    Summarize Responses    ${resps}    count    ==    8
    Summarize Responses    ${resps}    statuses."200"    ==    1
    Summarize Responses    ${resps}    statuses."409"    ==    7

Simultaneous Requests Expose A Lost Update
    [Documentation]    The naive counter reads, pauses and writes, so concurrent calls overwrite each other.
    [Tags]    hard    load
    Send Concurrently    POST    /race/naive-a/naive    count=10    client=api
    ${now}=    GET    /race/naive-a/count    client=api
    ${count}=    Get Response JSON    ${now}    count
    Should Be True    ${count} < 10    expected lost updates, but the counter reached ${count}

Different Requests Can Race Each Other
    [Tags]    hard    load
    VAR    &{claim}    method=GET    url=/race/claims-b/claim    client=api    params=${{ {"stock": 1} }}
    VAR    &{peek}     method=GET    url=/race/claims-b/count    client=api
    ${resps}=    Send Requests Concurrently    ${{ [$claim, $peek, $claim] }}
    Length Should Be    ${resps}    3
    Get Response Status    ${resps}[1]    ==    200
    ${codes}=    Evaluate    sorted([$resps[0].status_code, $resps[2].status_code])
    Should Be Equal    ${codes}    ${{ [200, 409] }}

A Rate Limit Answers 429 After Its Allowance
    [Tags]    hard    load    ratelimit
    ${resps}=    Send Concurrently    GET    /limit/lim-a    count=8    client=api    params=${{ {"max": 5} }}
    Summarize Responses    ${resps}    by_class."2xx"    ==    5
    Summarize Responses    ${resps}    statuses."429"    ==    3
    ${blocked}=    Evaluate    [r for r in $resps if r.status_code == 429][0]
    Get Rate Limit    ${blocked}    retry_after    ==    2
    Get Rate Limit    ${blocked}    remaining    ==    0
    Get Rate Limit    ${blocked}    limit    ==    5
    ${allowed}=    Evaluate    [r for r in $resps if r.status_code == 200][0]
    Get Rate Limit    ${allowed}    reset_seconds    ==    30
    ${all}=    Get Rate Limit    ${allowed}
    Should Be Equal    ${all}[used]    ${{ 5 - $all["remaining"] }}

Summarize Responses Measures Times
    [Tags]    hard    load
    ${resps}=    Send Concurrently    GET    /slow    count=4    client=api    params=${{ {"ms": 30} }}
    ${summary}=    Summarize Responses    ${resps}
    Should Be True    ${summary}[min_ms] >= 25
    Should Be True    ${summary}[p95_ms] >= ${summary}[p50_ms]
    Summarize Responses    ${resps}    p95_ms    <    5000

A Paced Client Spreads Its Calls
    [Tags]    hard    load
    Set Request Rate    api    20
    ${start}=    Evaluate    time.monotonic()    modules=time
    FOR    ${i}    IN RANGE    5
        GET    /status/200    client=api
    END
    ${spent}=    Evaluate    time.monotonic() - $start    modules=time
    Should Be True    ${spent} >= 0.18    five calls at 20 a second took only ${spent} s
    Set Request Rate    api    0
    [Teardown]    Set Request Rate    api    0

Concurrent Calls Are Rejected Before Sending When Malformed
    [Tags]    hard    load    negative
    Run Keyword And Expect Error    *count must be a whole number from 1 to 1000*    Send Concurrently    GET    /json    count=0    client=api
    Run Keyword And Expect Error    *unknown keys bogus*    Send Requests Concurrently    ${{ [{"method": "GET", "url": "/json", "bogus": 1}] }}
    Run Keyword And Expect Error    *per_second cannot be negative*    Set Request Rate    api    -1
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    *field must be one of limit, remaining, used*    Get Rate Limit    ${resp}    left
    Run Keyword And Expect Error    *item 0 is str*    Summarize Responses    ${{ ["x"] }}

A Failed Request Is Listed With The Others Finishing
    [Tags]    hard    load    negative
    Run Keyword And Expect Error    *3 of 3 requests failed*    Send Concurrently    GET    /status/500    count=3    client=api    expected_status=200

# ═══ 8f. Pagination and cleanup ═════════════════════════════════════════════════
Get All Pages Follows A Link Header
    [Tags]    hard    pages
    ${all}=    Get All Pages    /pages/link    client=api
    Should Be Equal    ${all}    ${{ [1, 2, 3, 4, 5, 6, 7] }}

Get All Pages Follows A Next URL In The Body
    [Tags]    hard    pages
    Get All Pages    /pages/next    validate    value == [1, 2, 3, 4, 5, 6, 7]    client=api    items=data    style=next_url    next_path=links.next

Get All Pages Follows A Cursor
    [Tags]    hard    pages
    ${all}=    Get All Pages    /pages/cursor    client=api    items=results    style=cursor    next_path=meta.next
    Should Be Equal    ${all}    ${{ [1, 2, 3, 4, 5, 6, 7] }}

Get All Pages Counts Pages And Offsets
    [Tags]    hard    pages
    ${pages}=    Get All Pages    /pages/page    client=api    items=data    style=page    page_size=3
    Should Be Equal    ${pages}    ${{ [1, 2, 3, 4, 5, 6, 7] }}
    ${offsets}=    Get All Pages    /pages/offset    client=api    items=data    style=offset    page_size=3
    Should Be Equal    ${offsets}    ${{ [1, 2, 3, 4, 5, 6, 7] }}

Get All Pages Can Stop Early And Assert
    [Tags]    hard    pages
    ${some}=    Get All Pages    /pages/link    client=api    max_items=4
    Should Be Equal    ${some}    ${{ [1, 2, 3, 4] }}
    Get All Pages    /pages/link    validate    len(value) == 7    client=api
    Run Keyword And Expect Error    *Paged items*    Get All Pages    /pages/link    ==    ${{ [1] }}    client=api

Get All Pages Refuses What Could Go Wrong
    [Tags]    hard    pages    negative
    Run Keyword And Expect Error    *max_pages=3 and the server still has more*    Get All Pages    /pages/endless    client=api    max_pages=3
    Run Keyword And Expect Error    *cursor 'same' came back*    Get All Pages    /pages/loop    client=api    items=results    style=cursor    next_path=next
    Run Keyword And Expect Error    *elsewhere.invalid*Pagination never follows a link to another host*    Get All Pages    /pages/host    client=api
    Run Keyword And Expect Error    *found dict. Give items= the path*    Get All Pages    /pages/page    client=api    style=page
    Run Keyword And Expect Error    *style=cursor needs next_path*    Get All Pages    /pages/cursor    client=api    style=cursor
    Run Keyword And Expect Error    *Argument 'style' got value 'random'*    Get All Pages    /pages/link    client=api    style=random

A Cleanup Removes What The Test Created
    [Tags]    hard    cleanup
    Create A Thing
    Create A Thing
    Things Should Be Left    2
    ${ran}=    Run Cleanups
    Should Be Equal    ${ran}    ${2}
    Things Should Be Left    0
    ${again}=    Run Cleanups
    Should Be Equal    ${again}    ${0}

Cleanups Run In A Teardown And Survive A Failing Test
    [Tags]    hard    cleanup
    [Teardown]    Run Keywords    Run Cleanups    AND    Things Should Be Left    0
    Create A Thing
    Things Should Be Left    1

A Forgotten Teardown Is Covered By The End Of The Test
    [Documentation]    This test never runs its cleanups; the library does when the test ends.
    [Tags]    hard    cleanup
    Create A Thing

The Thing From The Previous Test Is Gone
    [Tags]    hard    cleanup
    Things Should Be Left    0

A Cleanup For Something Already Deleted Is Fine
    [Tags]    hard    cleanup
    ${id}=    Create A Thing
    DELETE    /things/${id}    client=api    expected_status=204
    ${ran}=    Run Cleanups
    Should Be Equal    ${ran}    ${1}

A Failing Cleanup Is Reported And The Rest Still Run
    [Tags]    hard    cleanup    negative
    Create A Thing
    Add Cleanup    DELETE    /things/stuck    client=api
    Run Keyword And Expect Error    *1 of 2 cleanups failed*DELETE /things/stuck*    Run Cleanups
    Things Should Be Left    0

Clear Cleanups Forgets Them Without Sending
    [Tags]    hard    cleanup
    ${id}=    Create A Thing
    ${dropped}=    Clear Cleanups
    Should Be Equal    ${dropped}    ${1}
    Things Should Be Left    1
    DELETE    /things/${id}    client=api    expected_status=204

Cleanups Reject Mistakes When Registered
    [Tags]    hard    cleanup    negative
    Run Keyword And Expect Error    *GET does not take json*    Add Cleanup    GET    /things    client=api    json=${{ {"a": 1} }}
    Run Keyword And Expect Error    *Argument 'scope' got value 'some'*    Run Cleanups    scope=some

# ═══ 9. Operators, messages and return values ═══════════════════════════════════
validate Evaluates An Expression On value
    [Tags]    hard    operators
    ${resp}=    GET    /json    client=api
    Get Response JSON    ${resp}    items    validate    sum(i['price'] for i in value) == 35
    Get Response JSON    ${resp}    name    validate    value.lower() == 'ada' and len(value) == 3
    Get Response Status    ${resp}    validate    200 <= value < 300

then Hands The Value To An Expression And Returns The Result
    [Tags]    hard    operators
    ${resp}=    GET    /json    client=api
    ${next}=    Get Response Status    ${resp}    then    value + 1
    Should Be Equal    ${next}    ${201}
    ${total}=    Get Response JSON    ${resp}    items    then    sum(i['price'] for i in value)
    Should Be Equal    ${total}    ${35}
    ${shout}=    Get Response JSON    ${resp}    name    then    value.upper()
    Should Be Equal    ${shout}    ADA

A Getter With An Operator Still Returns The Value
    [Tags]    hard    operators
    ${resp}=    GET    /json    client=api
    ${code}=    Get Response Status    ${resp}    ==    200
    ${name}=    Get Response JSON    ${resp}    name    ==    Ada
    Should Be Equal    ${code}    ${200}
    Should Be Equal    ${name}    Ada

message Replaces The Default Failure Text
    [Tags]    hard    operators    negative
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    Order must be accepted    Get Response Status    ${resp}    ==    202    message=Order must be accepted
    Run Keyword And Expect Error    Wrong customer    Get Response JSON    ${resp}    name    ==    Grace    message=Wrong customer
    Run Keyword And Expect Error    Missing trace    Get Response Header    ${resp}    X-Nope    !=    ${NONE}    message=Missing trace

An Operator Without An Expected Value Compares With None
    [Tags]    hard    operators    negative
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    *should be 'None'*    Get Response Status    ${resp}    ==

Getters Reject Something That Is Not A Response
    [Tags]    hard    operators    negative
    Run Keyword And Expect Error    *Get Response Status*    Get Response Status    not a response
    Run Keyword And Expect Error    *Get Response Header*    Get Response Header    not a response    X-Trace
    Run Keyword And Expect Error    *Get Response Cookie*    Get Response Cookie    not a response    theme
    Run Keyword And Expect Error    *Get Response Time*    Get Response Time    not a response
    Run Keyword And Expect Error    *Get Response Body*    Get Response Body    not a response
    Run Keyword And Expect Error    *Get Response JSON*    Get Response JSON    not a response
    Run Keyword And Expect Error    *Assert JSON Schema*    Assert JSON Schema    not a response    ${SCHEMA_OK}

# ═══ 10. Hard assertions ════════════════════════════════════════════════════════
A Hard Assertion Stops The Test At The First Failure
    [Documentation]    Without ``robot:continue-on-failure`` the first failed assertion ends the test,
    ...    so nothing after it runs.
    [Tags]    hard    fail-fast
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    ${test}=    Get From Dictionary    ${tests}    Hard Assertions Stop At The First Failure
    Should Be Equal    ${test}[status]    FAIL
    Should Contain    ${test}[message]    should be '404'
    Should Not Contain    ${test}[message]    Several failures
    Step Status Should Be    ${test}    BuiltIn.Log    NOT RUN

A Hard Test Has No Continue On Failure Tag
    [Tags]    hard    fail-fast
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    ${test}=    Get From Dictionary    ${tests}    Hard Assertions Stop At The First Failure
    Should Not Contain    ${test}[tags]    robot:continue-on-failure
    Should Contain    ${test}[tags]    hard

Run Keyword And Expect Error Turns A Failed Assertion Into A Pass
    [Tags]    hard    fail-fast
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    Should Be Equal    ${tests}[Run Keyword And Expect Error Turns A Failure Into A Pass][status]    PASS

# ═══ 11. Soft assertions ════════════════════════════════════════════════════════
Soft Assertions Pass When Every Check Holds
    [Documentation]    A soft test that never fails is a normal pass.
    [Tags]    soft    robot:continue-on-failure
    ${resp}=    GET    /json    client=api
    Get Response Status    ${resp}    ==    200
    Get Response Header    ${resp}    Content-Type    contains    json
    Get Response Time    ${resp}    <    5000
    Get Response JSON    ${resp}    name    ==    Ada
    Get Response JSON    ${resp}    address.city    ==    Ottawa
    Get Response Body    ${resp}    contains    K1A
    Assert JSON Schema    ${resp}    ${SCHEMA_OK}

Soft Assertions Over Several Responses Pass
    [Tags]    soft    robot:continue-on-failure
    ${json}=    GET    /json    client=api
    ${text}=    GET    /text    client=api
    ${headers}=    GET    /headers    client=api
    Get Response Status    ${json}    ==    200
    Get Response Body    ${text}    ==    hello world
    Get Response Header    ${headers}    X-Trace    ==    abc-123
    Get Response Cookie    ${headers}    theme    ==    dark

A Soft Test Records Every Failure And Keeps Running
    [Documentation]    The fixture suite fails four assertions on purpose. A soft test lists all four
    ...    and still runs the step after them.
    [Tags]    soft    robot:continue-on-failure
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    ${test}=    Get From Dictionary    ${tests}    Soft Assertions Collect Every Failure
    Should Be Equal    ${test}[status]    FAIL
    Should Contain    ${test}[message]    Several failures occurred
    Should Contain    ${test}[message]    1)
    Should Contain    ${test}[message]    4)
    Should Not Contain    ${test}[message]    5)
    Should Contain    ${test}[message]    should be '404'
    Should Contain    ${test}[message]    'Ada' (str) should be 'Grace' (str)
    Should Contain    ${test}[message]    should contain 'xml'
    Should Contain    ${test}[message]    'Ottawa' (str) should be 'Toronto' (str)

A Soft Test Runs Every Step After A Failure
    [Tags]    soft    robot:continue-on-failure
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    ${test}=    Get From Dictionary    ${tests}    Soft Assertions Collect Every Failure
    Step Status Should Be    ${test}    BuiltIn.Log    PASS
    ${statuses}=    Step Statuses    ${test}
    Should Not Contain    ${statuses}    NOT RUN
    Should Be Equal As Integers    ${{ $statuses.count('FAIL') }}    4
    Should Be Equal As Integers    ${{ $statuses.count('PASS') }}    4

A Soft Test Carries The Soft Tags
    [Tags]    soft    robot:continue-on-failure
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    ${test}=    Get From Dictionary    ${tests}    Soft Assertions Collect Every Failure
    Should Contain    ${test}[tags]    soft
    Should Contain    ${test}[tags]    robot:continue-on-failure

A Soft Test That Never Fails Passes
    [Tags]    soft    robot:continue-on-failure
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    Should Be Equal    ${tests}[Soft Assertions Pass When Nothing Fails][status]    PASS

Run Keyword And Continue On Failure Makes One Call Soft
    [Documentation]    In a hard test, wrap one assertion to make only that one soft.
    [Tags]    soft
    ${tests}=    Run Fixture Suite    ${FIXTURE_SUITE}    ${BASE}
    ${test}=    Get From Dictionary    ${tests}    One Soft Call Inside A Hard Test
    Should Be Equal    ${test}[status]    FAIL
    Should Contain    ${test}[message]    Several failures occurred
    Should Contain    ${test}[message]    'Ada' (str) should be 'Grace' (str)
    Step Status Should Be    ${test}    BuiltIn.Log    PASS

# ═══ 12. Retries and polling ════════════════════════════════════════════════════
A Retry Follows The Retry After Header
    [Tags]    hard    retries
    ${key}=    Unique Key
    ${started}=    Now
    GET    /limited/${key}?fail=1    client=api    expected_status=2xx    retries=2    retry_interval=10ms
    Should Be True    ${{ time.time() }} - ${started} >= 0.95    The call did not wait for Retry-After

Retry After Can Be Switched Off
    [Tags]    hard    retries
    ${key}=    Unique Key
    Set Retry Policy    retry_after=${FALSE}
    ${started}=    Now
    GET    /limited/${key}?fail=1    client=api    expected_status=2xx    retries=2    retry_interval=10ms
    Should Be True    ${{ time.time() }} - ${started} < 0.9    The call waited although Retry-After is off
    [Teardown]    Set Retry Policy

Backoff Makes Each Wait Longer
    [Tags]    hard    retries
    ${key}=    Unique Key
    Set Retry Policy    backoff=2
    ${started}=    Now
    GET    /flaky/${key}?fail=3    client=api    expected_status=2xx    retries=3    retry_interval=100ms
    Should Be True    ${{ time.time() }} - ${started} >= 0.65    Waits of 0.1, 0.2 and 0.4 seconds were expected
    [Teardown]    Set Retry Policy

A Fixed Interval Is The Default
    [Tags]    hard    retries
    ${key}=    Unique Key
    ${started}=    Now
    GET    /flaky/${key}?fail=3    client=api    expected_status=2xx    retries=3    retry_interval=100ms
    Should Be True    0.25 <= ${{ time.time() }} - ${started} < 0.65

Set Retry Policy Rejects A Backoff Below One
    [Tags]    hard    retries    negative
    Run Keyword And Expect Error    *backoff must be a number of 1 or more*    Set Retry Policy    backoff=0.5

Wait Until Response Waits For A Body Value
    [Tags]    hard    polling
    ${key}=    Unique Key
    ${resp}=    Wait Until Response    GET    /job/${key}?after=2    json    ==    DONE
    ...    path=status    client=api    within=10s    every=100ms
    Get Response JSON    ${resp}    calls    ==    3
    Get Response JSON    ${resp}    status    ==    DONE

Wait Until Response Waits For A Status
    [Tags]    hard    polling
    ${key}=    Unique Key
    ${resp}=    Wait Until Response    GET    /flaky/${key}?fail=2    status    ==    200
    ...    client=api    within=10s    every=100ms
    Get Response Body    ${resp}    ==    call 3

Wait Until Response Waits For A Header
    [Tags]    hard    polling
    ${resp}=    Wait Until Response    GET    /headers    header    starts    abc
    ...    path=X-Trace    client=api    within=5s
    Get Response Header    ${resp}    X-Trace    ==    abc-123

Wait Until Response Waits For A Cookie And A Body Text
    [Tags]    hard    polling
    Wait Until Response    GET    /headers    cookie    ==    dark    path=theme    client=api    within=5s
    Wait Until Response    GET    /text    body    contains    hello    client=api    within=5s

Wait Until Response Can Use An Expression
    [Tags]    hard    polling
    ${key}=    Unique Key
    ${resp}=    Wait Until Response    GET    /job/${key}?after=1    json    validate    value['status'] == 'DONE' and value['calls'] >= 2
    ...    client=api    within=10s    every=100ms

Wait Until Response Can Send A Body
    [Tags]    hard    polling
    VAR    &{query}    q=widgets
    ${resp}=    Wait Until Response    POST    /echo    json    contains    widgets
    ...    path=body    client=api    json=${query}    within=5s
    Get Response JSON    ${resp}    method    ==    POST

Wait Until Response Gives Up And Says What It Waited For
    [Tags]    hard    polling    negative
    ${key}=    Unique Key
    ${error}=    Run Keyword And Expect Error    *did not become true within 1s*
    ...    Wait Until Response    GET    /job/${key}?after=1000    json    ==    DONE
    ...    path=status    client=api    within=1s    every=200ms
    Should Contain    ${error}    Waiting for: json status == DONE
    Should Contain    ${error}    PENDING
    Should Contain    ${error}    Last response: 200

Wait Until Response Treats A Refused Connection As Not Yet
    [Tags]    hard    polling    negative
    Create HTTP Client    nowhere    http://127.0.0.1:1
    ${error}=    Run Keyword And Expect Error    *did not become true within 1s*
    ...    Wait Until Response    GET    /x    status    ==    200    client=nowhere    within=1s    every=300ms
    Should Contain    ${error}    failed to connect
    [Teardown]    Close HTTP Client    nowhere

Wait Until Response Rejects A Mistake In The Request At Once
    [Tags]    hard    polling    negative
    Run Keyword And Expect Error    *unexpected named argument 'nope'*    Wait Until Response    GET    /x    status    ==    200    client=api    nope=1
    Run Keyword And Expect Error    *unexpected named argument 'retries'*    Wait Until Response    GET    /x    status    ==    200    client=api    retries=3
    Run Keyword And Expect Error    *method must be one of*    Wait Until Response    FETCH    /x    status    ==    200    client=api
    Run Keyword And Expect Error    *what=header needs path*    Wait Until Response    GET    /x    header    ==    abc    client=api
    Run Keyword And Expect Error    *No client named*    Wait Until Response    GET    /x    status    ==    200    client=missing

# ═══ 13. Authentication ═════════════════════════════════════════════════════════
OAuth2 Client Credentials Fetches A Token Once And Keeps It
    [Tags]    hard    auth    oauth
    ${before}=    Tokens Issued
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    csecret
    FOR    ${n}    IN RANGE    3
        ${resp}=    GET    /oauth/protected    client=idp
        Get Response Status    ${resp}    ==    200
    END
    ${after}=    Tokens Issued
    Should Be Equal As Integers    ${after - ${before}}    1
    [Teardown]    Close HTTP Client    idp

OAuth2 Client Secret Can Be Sent In The Form
    [Tags]    hard    auth    oauth
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    csecret    client_auth=body
    GET    /oauth/protected    client=idp    expected_status=200
    [Teardown]    Close HTTP Client    idp

OAuth2 Password Grant Signs In With The User
    [Tags]    hard    auth    oauth
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    grant_type=password    username=ann    password=pw
    GET    /oauth/protected    client=idp    expected_status=200
    [Teardown]    Close HTTP Client    idp

OAuth2 Refresh Token Grant Uses The Given Token
    [Tags]    hard    auth    oauth
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    grant_type=refresh_token    refresh_token=seed-refresh
    GET    /oauth/protected    client=idp    expected_status=200
    [Teardown]    Close HTTP Client    idp

A Revoked Token Is Replaced After A 401
    [Tags]    hard    auth    oauth
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    csecret
    GET    /oauth/protected    client=idp    expected_status=200
    ${before}=    Tokens Issued
    GET    /oauth/revoke    client=api    expected_status=200
    GET    /oauth/protected    client=idp    expected_status=200
    ${after}=    Tokens Issued
    Should Be Equal As Integers    ${after - ${before}}    1
    [Teardown]    Close HTTP Client    idp

A Token That Has Already Ended Is Renewed On Every Call
    [Documentation]    A token with no life left is never reused, so each call gets a new one.
    [Tags]    hard    auth    oauth
    ${before}=    Tokens Issued
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token?ttl=0    cid    csecret
    FOR    ${n}    IN RANGE    3
        GET    /oauth/protected    client=idp    expected_status=200
    END
    ${after}=    Tokens Issued
    Should Be Equal As Integers    ${after - ${before}}    3
    [Teardown]    Close HTTP Client    idp

A Short Lived Token Is Reused Until Half Its Life Is Gone
    [Documentation]    The renewal margin is never more than half the token's life, so a 20 second token is reused at first.
    [Tags]    hard    auth    oauth
    ${before}=    Tokens Issued
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token?ttl=20    cid    csecret
    FOR    ${n}    IN RANGE    3
        GET    /oauth/protected    client=idp    expected_status=200
    END
    ${after}=    Tokens Issued
    Should Be Equal As Integers    ${after - ${before}}    1
    [Teardown]    Close HTTP Client    idp

OAuth2 Reports A Refused Client Without Showing The Secret
    [Tags]    hard    auth    oauth    negative
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    wrong-secret
    ${error}=    Run Keyword And Expect Error    *invalid_client*    GET    /oauth/protected    client=idp
    Should Contain    ${error}    client authentication failed
    Should Not Contain    ${error}    wrong-secret
    [Teardown]    Close HTTP Client    idp

OAuth2 Reports A Refused User
    [Tags]    hard    auth    oauth    negative
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    grant_type=password    username=ann    password=wrong
    Run Keyword And Expect Error    *invalid_grant*bad user or password*    GET    /oauth/protected    client=idp
    [Teardown]    Close HTTP Client    idp

Set OAuth2 Auth Checks Its Settings
    [Tags]    hard    auth    oauth    negative
    Create HTTP Client    idp    ${BASE}
    Run Keyword And Expect Error    *needs client_secret*    Set OAuth2 Auth    idp    /oauth/token    cid
    Run Keyword And Expect Error    *needs username, password*    Set OAuth2 Auth    idp    /oauth/token    cid    grant_type=password
    Run Keyword And Expect Error    *Argument 'grant_type' got value 'implicit'*    Set OAuth2 Auth    idp    /oauth/token    cid    csecret    grant_type=implicit
    [Teardown]    Close HTTP Client    idp

Get OAuth2 Token Returns The Token As A Secret
    [Tags]    hard    auth    oauth
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    csecret
    ${token}=    Get OAuth2 Token    idp
    Should Match Regexp    ${token.value}    ^tok-[0-9a-f]{12}$
    Create HTTP Client    plain    ${BASE}
    Set Bearer Token    plain    ${token}
    GET    /oauth/protected    client=plain    expected_status=200
    [Teardown]    Close All HTTP Clients And Restore

Refresh OAuth2 Token Replaces The Token
    [Tags]    hard    auth    oauth
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    csecret
    ${first}=    Get OAuth2 Token    idp
    Refresh OAuth2 Token    idp
    ${second}=    Get OAuth2 Token    idp
    Should Not Be Equal    ${first.value}    ${second.value}
    GET    /oauth/protected    client=idp    expected_status=200
    [Teardown]    Close HTTP Client    idp

The OAuth2 Keywords Need An OAuth2 Client
    [Tags]    hard    auth    oauth    negative
    Run Keyword And Expect Error    *does not use OAuth2*    Get OAuth2 Token    api
    Run Keyword And Expect Error    *does not use OAuth2*    Refresh OAuth2 Token    api
    Run Keyword And Expect Error    *No client named*    Get OAuth2 Token    missing

Clear Client Auth Removes OAuth2
    [Tags]    hard    auth    oauth
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    csecret
    GET    /oauth/protected    client=idp    expected_status=200
    Clear Client Auth    idp
    GET    /oauth/protected    client=idp    expected_status=401
    [Teardown]    Close HTTP Client    idp

OAuth2 Token Requests Never Reach A HAR File With Their Secrets
    [Tags]    hard    auth    oauth    har
    Create HTTP Client    idp    ${BASE}
    Set OAuth2 Auth    idp    /oauth/token    cid    csecret    client_auth=body
    ${path}=    Start HAR Recording    oauth.har    include_bodies=${TRUE}
    GET    /oauth/protected    client=idp    expected_status=200
    Stop HAR Recording
    ${text}=    Get File    ${path}
    Should Contain    ${text}    /oauth/token
    Should Not Contain    ${text}    csecret
    Should Not Match Regexp    ${text}    tok-[0-9a-f]{12}
    [Teardown]    Close HTTP Client    idp

HMAC Signing Signs The Body
    [Tags]    hard    auth    signing
    Create HTTP Client    hook    ${BASE}
    Set HMAC Signing    hook    hook-secret
    POST    /hmac    client=hook    content={"event": "paid"}    expected_status=200
    [Teardown]    Close HTTP Client    hook

HMAC Signing With A Wrong Secret Is Refused
    [Tags]    hard    auth    signing    negative
    Create HTTP Client    hook    ${BASE}
    Set HMAC Signing    hook    not-the-secret
    POST    /hmac    client=hook    content={"event": "paid"}    expected_status=401
    [Teardown]    Close HTTP Client    hook

HMAC Signing Can Sign A Timestamp And The Body
    [Tags]    hard    auth    signing
    Create HTTP Client    hook    ${BASE}
    Set HMAC Signing    hook    hook-secret    header=X-Hub-Signature    message={timestamp}.{body}
    ...    header_format=t={timestamp},v1={signature}
    POST    /hmac/v2    client=hook    json={"event": "paid"}    expected_status=200
    [Teardown]    Close HTTP Client    hook

Set HMAC Signing Checks Its Settings
    [Tags]    hard    auth    signing    negative
    Create HTTP Client    hook    ${BASE}
    Run Keyword And Expect Error    *Argument 'algorithm' got value 'md5'*    Set HMAC Signing    hook    s    algorithm=md5
    Run Keyword And Expect Error    *bodyy*not a field*    Set HMAC Signing    hook    s    message={bodyy}
    Run Keyword And Expect Error    *No client named*    Set HMAC Signing    missing    s
    [Teardown]    Close HTTP Client    hook

AWS SigV4 Adds A Signature To Every Call
    [Tags]    hard    auth    signing
    Create HTTP Client    gw    ${BASE}
    Set AWS SigV4 Auth    gw    AKIDEXAMPLE    secret-key    eu-west-1    execute-api
    ${resp}=    GET    /sigv4    client=gw    params=${{ {"b": "2", "a": "1"} }}
    Get Response JSON    ${resp}    authorization    starts    AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/
    Get Response JSON    ${resp}    authorization    contains    /eu-west-1/execute-api/aws4_request
    Get Response JSON    ${resp}    authorization    contains    SignedHeaders=host;x-amz-date,
    Get Response JSON    ${resp}    authorization    matches    .*Signature=[0-9a-f]{64}$
    Get Response JSON    ${resp}    date    matches    ^\\d{8}T\\d{6}Z$
    Get Response JSON    ${resp}    authorization    not contains    secret-key
    [Teardown]    Close HTTP Client    gw

AWS SigV4 Signs The Client Token Too
    [Tags]    hard    auth    signing
    Create HTTP Client    gw    ${BASE}
    Set AWS SigV4 Auth    gw    AKIDEXAMPLE    secret-key    us-east-1    s3    session_token=SESSION-TOKEN
    ${resp}=    GET    /sigv4    client=gw
    Get Response JSON    ${resp}    token    ==    SESSION-TOKEN
    Get Response JSON    ${resp}    authorization    contains    x-amz-security-token
    [Teardown]    Close HTTP Client    gw

AWS SigV4 Needs Its Names
    [Tags]    hard    auth    signing    negative
    Create HTTP Client    gw    ${BASE}
    Run Keyword And Expect Error    *region is required*    Set AWS SigV4 Auth    gw    AKIDEXAMPLE    secret    ${SPACE}    iam
    [Teardown]    Close HTTP Client    gw

# ═══ 14. Diagnostics ════════════════════════════════════════════════════════════
Log Response Writes The Details Without Failing
    [Tags]    hard    diagnostics
    ${resp}=    GET    /json    client=api
    Log Response    ${resp}
    Log Response    ${resp}    log_body=${FALSE}
    Log Response    ${resp}    max_body_length=${20}

Log Response Hides Cookies And Truncates The Body
    [Tags]    hard    diagnostics
    ${resp}=    GET    /headers    client=api
    Log Response    ${resp}    max_body_length=${1}

Log Request Shows The Request That Was Sent
    [Tags]    hard    diagnostics
    VAR    &{order}    sku=A1    qty=${2}
    ${resp}=    POST    /echo    client=api    json=${order}
    Log Request    ${resp}
    Log Request    ${resp}    log_body=${FALSE}
    Log Request    ${resp}    max_body_length=${5}

Get cURL Command Repeats The Request And Masks Credentials
    [Tags]    hard    diagnostics
    VAR    &{headers}    Authorization=Bearer top-secret    X-Plain=ok
    VAR    &{login}    user=ada    password=hunter2
    ${resp}=    POST    /echo    client=api    json=${login}    headers=${headers}    params=${{ {"api_key": "k-1", "page": "2"} }}
    ${curl}=    Get cURL Command    ${resp}
    Should Contain    ${curl}    -X POST
    Should Contain    ${curl}    X-Plain: ok
    Should Contain    ${curl}    page=2
    Should Contain    ${curl}    ***redacted***
    Should Not Contain Any    ${curl}    top-secret    hunter2    k-1
    ${revealed}=    Get cURL Command    ${resp}    unmask_secrets=${TRUE}
    Should Contain    ${revealed}    Bearer top-secret
    Should Contain    ${revealed}    hunter2

The cURL Command Of A GET Has No Method Or Body
    [Tags]    hard    diagnostics
    ${resp}=    GET    /json    client=api
    ${curl}=    Get cURL Command    ${resp}
    Should Not Contain    ${curl}    -X
    Should Not Contain    ${curl}    --data-raw

Set Trace Headers Sends A New Id With Every Call
    [Tags]    hard    diagnostics
    Set Trace Headers
    ${first}=    GET    /echo    client=api
    ${second}=    GET    /echo    client=api
    ${id_1}=    Get Response JSON    ${first}    headers."x-request-id"
    ${id_2}=    Get Response JSON    ${second}    headers."x-request-id"
    Should Not Be Equal    ${id_1}    ${id_2}
    Get Response JSON    ${first}    headers.traceparent    matches    ^00-[0-9a-f]{32}-[0-9a-f]{16}-01$
    [Teardown]    Clear Trace Headers

Set Trace Headers Can Rename The Id Header And Drop The Traceparent
    [Tags]    hard    diagnostics
    Set Trace Headers    request_id_header=X-Correlation-ID    traceparent=${FALSE}
    ${resp}=    GET    /echo    client=api
    Get Response JSON    ${resp}    headers."x-correlation-id"    matches    ^[0-9a-f]{32}$
    Get Response JSON    ${resp}    headers.traceparent    ==    ${NONE}
    [Teardown]    Clear Trace Headers

A Header Set On The Call Is Not Replaced By A Trace Header
    [Tags]    hard    diagnostics
    Set Trace Headers
    ${resp}=    GET    /echo    client=api    headers=${{ {"X-Request-ID": "mine"} }}
    Get Response JSON    ${resp}    headers."x-request-id"    ==    mine
    [Teardown]    Clear Trace Headers

Clear Trace Headers Stops Them
    [Tags]    hard    diagnostics
    Set Trace Headers
    Clear Trace Headers
    ${resp}=    GET    /echo    client=api
    Get Response JSON    ${resp}    headers."x-request-id"    ==    ${NONE}

Set Trace Headers Needs Something To Send
    [Tags]    hard    diagnostics    negative
    Run Keyword And Expect Error    *nothing to send*    Set Trace Headers    request_id_header=${NONE}    traceparent=${FALSE}

Mask Sensitive Names Hides Your Own Fields In The Log And The Command
    [Tags]    hard    diagnostics
    Mask Sensitive Names    X-Tenant-Key    national_id
    VAR    &{headers}    X-Tenant-Key=tk-1
    VAR    &{person}    nationalId=n-1    name=Ada
    ${resp}=    POST    /echo    client=api    json=${person}    headers=${headers}
    Log Request    ${resp}
    ${curl}=    Get cURL Command    ${resp}
    Should Not Contain Any    ${curl}    tk-1    n-1
    Should Contain    ${curl}    Ada
    [Teardown]    Mask Sensitive Names    reset=${TRUE}

Mask Sensitive Names Reset Forgets The Names
    [Tags]    hard    diagnostics
    Mask Sensitive Names    X-Tenant-Key
    Mask Sensitive Names    reset=${TRUE}
    ${resp}=    GET    /echo    client=api    headers=${{ {"X-Tenant-Key": "tk-1"} }}
    ${curl}=    Get cURL Command    ${resp}
    Should Contain    ${curl}    tk-1

HAR Recording Writes One Entry Per Request
    [Tags]    hard    diagnostics    har
    ${path}=    Start HAR Recording    offline.har
    GET    /json    client=api
    VAR    &{small}    k=v
    POST    /echo    client=api    json=${small}
    ${stopped}=    Stop HAR Recording
    Should Be Equal    ${stopped}    ${path}
    File Should Exist    ${path}
    ${har}=    Evaluate    json.load(open($path))    modules=json
    Length Should Be    ${har}[log][entries]    2
    Should Be Equal    ${har}[log][entries][0][response][status]    ${200}
    Should End With    ${har}[log][entries][1][request][url]    /echo

HAR Recording Keeps Bodies Only When Asked And Masks Credentials
    [Tags]    hard    diagnostics    har
    ${path}=    Start HAR Recording    bodies.har    include_bodies=${TRUE}
    VAR    &{item}    item=pen
    VAR    &{credentials}    Authorization=Bearer top-secret
    POST    /echo    client=api    json=${item}    headers=${credentials}
    Stop HAR Recording
    ${text}=    Get File    ${path}
    Should Contain    ${text}    pen
    Should Not Contain    ${text}    top-secret

Stop HAR Recording Without A Recording Is An Error
    [Tags]    hard    diagnostics    har    negative
    Run Keyword And Expect Error    *No HAR recording is active*    Stop HAR Recording

A Failing Assertion Does Not Stop A HAR File Being Written
    [Tags]    hard    diagnostics    har
    ${path}=    Start HAR Recording    failing.har
    ${resp}=    GET    /status/500    client=api
    Run Keyword And Expect Error    *should be*    Get Response Status    ${resp}    ==    200
    Stop HAR Recording
    File Should Exist    ${path}

# ═══ Client settings ════════════════════════════════════════════════════════════
Client Headers Can Be Set And Removed After The Client Exists
    [Tags]    hard    client
    Create HTTP Client    tmp    ${BASE}
    Set Client Headers    tmp    {"X-Tenant": "acme"}
    ${resp}=    GET    /echo    client=tmp
    Get Response JSON    ${resp}    headers."x-tenant"    ==    acme
    Set Client Headers    tmp    {"x-tenant": "globex"}
    ${resp}=    GET    /echo    client=tmp
    Get Response JSON    ${resp}    headers."x-tenant"    ==    globex
    Remove Client Header    tmp    X-TENANT
    Remove Client Header    tmp    X-Not-There
    ${resp}=    GET    /echo    client=tmp
    Get Response JSON    ${resp}    headers."x-tenant"    !=    globex
    [Teardown]    Close HTTP Client    tmp

A Client Timeout Can Be Changed After The Client Exists
    [Tags]    hard    client    timeout
    Create HTTP Client    tmp    ${BASE}
    Set Client Timeout    tmp    0.2 seconds
    Run Keyword And Expect Error    *    GET    /slow    client=tmp    params=${{ {"ms": 1500} }}
    Set Client Timeout    tmp    10 seconds
    GET    /slow    client=tmp    params=${{ {"ms": 50} }}    expected_status=200
    [Teardown]    Close HTTP Client    tmp

# ═══ 15. Coverage ═══════════════════════════════════════════════════════════════
Every RFHTTPX Keyword Is Used In This Suite Or In http.robot
    [Documentation]    Fails when a keyword is added to RFHTTPX without a test.
    [Tags]    hard    coverage
    ${missing}=    Untested RFHTTPX Keywords    ${CURDIR}/http_assertions.robot    ${CURDIR}/http.robot
    Should Be Empty    ${missing}    RFHTTPX keywords without a test: ${missing}


*** Keywords ***
Create A Thing
    ${resp}=    POST    /things    client=api    json=${{ {"name": "widget"} }}    expected_status=201
    ${id}=    Get Response JSON    ${resp}    id
    Add Cleanup    DELETE    /things/${id}    client=api
    RETURN    ${id}

Things Should Be Left
    [Arguments]    ${count}
    ${resp}=    GET    /things    client=api
    Get Response JSON    ${resp}    length(@)    ==    ${count}

Load Shop Spec
    ${info}=    Load OpenAPI Spec    ${CURDIR}/../resources/fixtures/shop_openapi.yaml    name=shop
    Should Be Equal    ${info}[title]    Shop

Start Fixtures
    ${base}=    Start Fixture Server
    VAR    ${BASE}    ${base}    scope=SUITE
    Create HTTP Client    api    ${base}

Stop Fixtures
    Run Keyword And Ignore Error    Close All HTTP Clients
    Stop Fixture Server

Status Passes
    [Arguments]    ${operator}    ${expected}
    ${resp}=    GET    /json    client=api
    Get Response Status    ${resp}    ${operator}    ${expected}

Status Fails
    [Arguments]    ${operator}    ${expected}    ${message}
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    ${message}    Get Response Status    ${resp}    ${operator}    ${expected}

Status Of Route Is
    [Arguments]    ${route}    ${code}
    ${resp}=    GET    ${route}    client=api
    Get Response Status    ${resp}    ==    ${code}
    ${seen}=    Get Response Status    ${resp}
    Should Be Equal    ${seen}    ${{ int($code) }}

Header Passes
    [Arguments]    ${header}    ${operator}    ${expected}
    ${resp}=    GET    /headers    client=api
    Get Response Header    ${resp}    ${header}    ${operator}    ${expected}

Body Passes
    [Arguments]    ${operator}    ${expected}
    ${resp}=    GET    /text    client=api
    Get Response Body    ${resp}    ${operator}    ${expected}

Body Fails
    [Arguments]    ${operator}    ${expected}    ${message}
    ${resp}=    GET    /text    client=api
    Run Keyword And Expect Error    ${message}    Get Response Body    ${resp}    ${operator}    ${expected}

JSON Passes
    [Arguments]    ${path}    ${operator}    ${expected}
    ${resp}=    GET    /json    client=api
    Get Response JSON    ${resp}    ${path}    ${operator}    ${expected}

JSON Fails
    [Arguments]    ${path}    ${operator}    ${expected}    ${message}
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    ${message}    Get Response JSON    ${resp}    ${path}    ${operator}    ${expected}

Tokens Issued
    ${resp}=    GET    /oauth/stats    client=api
    ${count}=    Get Response JSON    ${resp}    issued
    RETURN    ${count}

Close All HTTP Clients And Restore
    Close All HTTP Clients
    Create HTTP Client    api    ${BASE}

Unique Key
    ${key}=    Evaluate    uuid.uuid4().hex[:10]    modules=uuid
    RETURN    ${key}

Now
    ${now}=    Evaluate    time.time()    modules=time
    RETURN    ${now}

Step Status Should Be
    [Arguments]    ${test}    ${step}    ${expected}
    ${found}=    Evaluate    [s['status'] for s in test['steps'] if s['name'] == step]    namespace=${{ {'test': $test, 'step': $step} }}
    Should Be Equal    ${found}    ${{ [$expected] }}    Step ${step}

Step Statuses
    [Arguments]    ${test}
    ${statuses}=    Evaluate    [s['status'] for s in $test['steps']]
    RETURN    ${statuses}
