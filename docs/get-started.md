# Get started

Install RFHTTPX and run your first API test.
{ .lead }

## Prerequisites

| Software | Check |
| --- | --- |
| **Python 3.11 or later** | `python --version` |
| **Robot Framework 7 or later** | Installed with the library |

## Install

RFHTTPX runs on Linux, macOS and Windows with Python 3.11 to 3.15, the same range httpx2 supports.

Use a virtual environment, one per project.

```sh
uv venv --python 3.11 .venv
uv pip install rf-httpx
```

Or with pip:

```sh
pip install rf-httpx
```

## A first test

```robotframework
*** Settings ***
Library           RFHTTPX
Suite Setup       Create HTTP Client    client=api    base_url=https://httpbingo.org
Suite Teardown    Close All HTTP Clients

*** Test Cases ***
Get Request Succeeds
    ${response}=    GET    url=/get    client=api    params=${{ {"q": "robot"} }}
    Get Response Status    ${response}    ==    200
    Get Response JSON      ${response}    args.q[0]    ==    robot
```

Run it:

```sh
robot tests/
```

## Where to go next

- The [guide](guide/index.md) walks from a first call to authentication, retries, pagination and HAR evidence.
- The [keyword reference](keywords.md) lists every keyword with its arguments and examples.
- The [changelog](changelog.md) lists what changed in each release.
