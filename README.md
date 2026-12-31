# RFHTTPX

A [Robot Framework](https://robotframework.org) library for **HTTP and API testing**, built on [httpx2](https://github.com/pydantic/httpx2).

One keyword per HTTP verb, named clients, readable assertions, retries and polling, OAuth2 and other authentication, and opt-in [HAR](https://en.wikipedia.org/wiki/HAR_(file_format)) recordings in which credentials are masked. 59 keywords.

> **Status: 0.1.0**, the first standalone release.
>
> **Documentation:** [7ranadheer.github.io/rf-httpx](https://7ranadheer.github.io/rf-httpx/) · **Source and issues:** [github.com/7ranadheer/rf-httpx](https://github.com/7ranadheer/rf-httpx)

## Built on httpx2

RFHTTPX does not implement HTTP itself. It is a Robot Framework layer over [httpx2](https://github.com/pydantic/httpx2), the maintained successor to [HTTPX](https://www.python-httpx.org/). httpx2 is maintained by the [Pydantic](https://pydantic.dev/) team and published on [PyPI](https://pypi.org/project/httpx2/).

| httpx2 provides | RFHTTPX adds |
| --- | --- |
| The HTTP engine: connection pooling, HTTP/1.1 and HTTP/2, TLS, proxies, redirects, timeouts, cookies and multipart uploads | One Robot keyword per verb, with the argument names Python developers already know (`json`, `data`, `params`, `headers`, `timeout`, `follow_redirects`) |
| The `httpx2.Client` and `httpx2.Response` objects | Named clients you create once in a suite and reuse, and responses you pass between keywords |
| | Inline assertions on status, headers, JSON, XML and timing, plus JSON Schema and OpenAPI checks |
| | Retries, polling, pagination, concurrency and rate limits |
| | OAuth2, HMAC and AWS SigV4 authentication, secret masking in logs and cURL output, and opt-in HAR recordings |

Every request returns the real `httpx2.Response`, so its attributes stay available in your tests, for example `${resp.status_code}`. RFHTTPX depends on `httpx2>=2.18.4,<3`.

## Install

```sh
pip install rf-httpx
```

Needs Python 3.11 or later, the same floor as httpx2, and Robot Framework 7 or later. It is pure Python and runs on Linux, macOS and Windows.

## Quick start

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

```sh
robot tests/
```

## What it does

| Area | Keywords |
| --- | --- |
| Clients | `Create HTTP Client`, `Set Client Headers`, `Remove Client Header`, `Set Client Timeout`, `Close HTTP Client`, `Close All HTTP Clients` |
| Requests | `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD`, `OPTIONS` with `json=`, `data=`, `content=`, `files=`, `params=`, `headers=`, `timeout=`, `retries=` and `expected_status=` |
| Reading and asserting | `Get Response Status`, `Get Response JSON` (JMESPath), `Get Response Header`, `Get Response Cookie`, `Get Response Body`, `Get Response Time`, `Assert JSON Match`, `Assert JSON Schema` |
| Contract | `Load OpenAPI Spec`, `Assert Response Matches OpenAPI`, `Get OpenAPI Operations` |
| Authentication | bearer, basic, API key, OAuth2 (client credentials, password, refresh), HMAC signing, AWS SigV4 |
| Retries and polling | `Set Retry Policy`, `Wait Until Response`, `Get All Pages` |
| Load | `Send Requests Concurrently`, `Send Concurrently`, `Set Request Rate`, `Get Rate Limit` |
| Cleanup | `Add Cleanup`, `Run Cleanups`, `Clear Cleanups` |
| Diagnostics | `Log Request`, `Log Response`, `Get cURL Command`, trace headers, `Mask Sensitive Names` |
| Evidence | `Start HAR Recording`, `Stop HAR Recording`: one HAR 1.2 file per test, one entry per hop and retry |

Secrets are masked in logs, cURL commands, failure messages and HAR files. Pass `unmask_secrets=${TRUE}` to a keyword, or import the library with `Library    RFHTTPX    unmask_secrets=${TRUE}`, to see the real values while you debug.

The full documentation is at [7ranadheer.github.io/rf-httpx](https://7ranadheer.github.io/rf-httpx/) and in [`docs/`](docs/index.md): a [guide](docs/guide/index.md) and a generated [keyword reference](docs/keywords.md). Libdoc works too: `python -m robot.libdoc RFHTTPX list`.

## Using it with a coding assistant

`src/rf_httpx/SKILL.md` is an agent skill that teaches an AI coding assistant how to write correct RFHTTPX tests. It is included in the package so tools can find it next to the code.

## Development

```sh
uv sync                                  # creates .venv with the dev and docs tools
uv run pytest                            # unit tests, no network
uv run robot --outputdir results tests/atest/libraries/http_assertions.robot   # acceptance, offline
uv run robot --outputdir results tests/atest/libraries/http.robot              # needs https://httpbingo.org
uv run ruff check . && uv run ruff format --check .
```

Documentation (the site theme lives in `docs/overrides/` and `docs/assets/`):

```sh
uv run python scripts/gen_reference.py   # refresh docs/keywords.md and docs/changelog.md from the library
uv run zensical build                    # build the site into site/
uv run zensical serve                    # preview it
```

### Layout

```
src/RFHTTPX/          the name Robot imports (`Library    RFHTTPX`)
src/rf_httpx/         the library: httpy.py holds the keywords, the other modules do one job each
tests/unit/           unit tests
tests/atest/          Robot acceptance suites and their fixture server
docs/                 guide and reference, built with Zensical
scripts/              gen_reference.py
```

### Conventions

- Every public keyword needs an acceptance test. `http_assertions.robot` ends with a test that fails when a keyword is not used in either suite.
- Dependencies are declared once, in `pyproject.toml`.
- **HAR hooks for report tools.** These three names are a public contract for tools that read the recordings, such as a report generator:
  - Each recording writes a log message of the form `[RFHTTPX HAR] <relative path>` (the `MARKER` constant in `_har.py`), which points to the HAR file under the output directory.
  - `RF_HAR_EXECUTION_ID` is an environment variable a wrapper can set to choose the execution folder. Without it, one ID is created per `robot` run.
  - `RF_HAR_ATTEMPT` is an environment variable a rerun tool can set, so a repeated test writes `attempt-2.har` instead of overwriting `attempt-1.har`.

  Renaming any of them would break those tools, so treat a change as a breaking release.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 Ranadheer.
