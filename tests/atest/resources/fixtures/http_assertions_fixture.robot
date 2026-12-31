*** Settings ***
Documentation       Fixture only. These tests fail on purpose. ``http_assertions.robot`` runs this
...                 file with the Robot API and checks what Robot recorded. Do not run it directly.
Library             RFHTTPX
Suite Setup         Create HTTP Client    api    ${BASE}


*** Variables ***
${BASE}             http://127.0.0.1:1


*** Test Cases ***
Hard Assertions Stop At The First Failure
    [Tags]    hard
    ${resp}=    GET    /json    client=api
    Get Response Status    ${resp}    ==    200
    Get Response Status    ${resp}    ==    404
    Get Response Header    ${resp}    Content-Type    contains    json
    Log    REACHED-AFTER-FAILURE

Soft Assertions Collect Every Failure
    [Tags]    soft    robot:continue-on-failure
    ${resp}=    GET    /json    client=api
    Get Response Status    ${resp}    ==    200
    Get Response Status    ${resp}    ==    404
    Get Response JSON    ${resp}    name    ==    Grace
    Get Response Header    ${resp}    Content-Type    contains    xml
    Get Response Body    ${resp}    contains    Ottawa
    Get Response JSON    ${resp}    address.city    ==    Toronto
    Log    REACHED-AFTER-FAILURE

Soft Assertions Pass When Nothing Fails
    [Tags]    soft    robot:continue-on-failure
    ${resp}=    GET    /json    client=api
    Get Response Status    ${resp}    ==    200
    Get Response JSON    ${resp}    name    ==    Ada

One Soft Call Inside A Hard Test
    [Tags]    hard
    ${resp}=    GET    /json    client=api
    Run Keyword And Continue On Failure    Get Response Status    ${resp}    ==    404
    Run Keyword And Continue On Failure    Get Response JSON    ${resp}    name    ==    Grace
    Get Response Status    ${resp}    ==    200
    Log    REACHED-AFTER-FAILURE

Run Keyword And Expect Error Turns A Failure Into A Pass
    [Tags]    hard
    ${resp}=    GET    /json    client=api
    Run Keyword And Expect Error    *should be*    Get Response Status    ${resp}    ==    404
    Get Response Status    ${resp}    ==    200
