# Changelog

All notable changes to RFHTTPX are documented here. This project follows
[semantic versioning](https://semver.org/).

## 0.1.0 - 2026-12-31

First standalone release.

- One keyword per HTTP verb on `httpx2`, with named clients, base URLs and default headers and timeouts.
- Status, header, cookie, JSON, XML and timing assertions, JSON Schema and OpenAPI checks, and `Assert JSON Match`.
- Retries, polling, pagination, concurrency and rate limits.
- Bearer, basic, API key, OAuth2, HMAC and AWS SigV4 authentication; secrets are masked in logs, cURL commands and HAR files, and `unmask_secrets` shows them for one call or one run.
- Opt-in HAR 1.2 recording per test, with attempts, retention markers and redaction.
- `Set Client Headers`, `Remove Client Header` and `Set Client Timeout` change a client in place.
- Supports Python 3.11 and later on Linux, macOS and Windows.
