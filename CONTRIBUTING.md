# Contributing to RFHTTPX

Thanks for helping. Bug reports, ideas and pull requests are all welcome.

## Report a problem or suggest something

Open an [issue](https://github.com/7ranadheer/rf-httpx/issues). For a bug, include:

- the RFHTTPX, Python and Robot Framework versions, and your operating system
- a small `.robot` file that shows it, and what you expected instead
- the failure message. Remove tokens and passwords first: secrets are masked in RFHTTPX output, but check anything you paste.

To report a security problem, do not open a public issue. Use the repository's **Security** tab and choose **Report a vulnerability**.

## Send a change

The `main` branch is protected, so every change arrives as a pull request.

1. Fork the repository and create a branch from `main`.
2. Make the change, with a test (see below).
3. Run the checks.
4. Open a pull request that says what changed and why. Link the issue it fixes. Keep one topic per pull request.

## Set up

You need Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/<you>/rf-httpx.git
cd rf-httpx
uv sync
```

## Run the checks

```sh
uv run ruff check . && uv run ruff format --check .
uv run pytest --cov                      # fails below 95% coverage
uv run robot --outputdir results tests/atest/libraries/http_assertions.robot
```

The unit tests and `http_assertions.robot` run offline. `tests/atest/libraries/http.robot` needs network access to `https://httpbingo.org`.

The code must run on Python 3.11 and later, on Linux, macOS and Windows. Avoid syntax or standard-library calls that need a newer version, and avoid code that depends on one operating system.

## Conventions

- **Tests.** Every public keyword needs an acceptance test. `http_assertions.robot` ends with a test that fails when a keyword is not used in either suite. Fix a bug with a test that fails without the fix.
- **Keyword documentation.** Keyword docstrings become the reference. Give each keyword a short first sentence and examples that use named arguments, such as `GET    url=/users    client=api`.
- **Docs.** After you change keywords or the changelog, run `uv run python scripts/gen_reference.py` and commit `docs/keywords.md` and `docs/changelog.md`. Preview the site with `uv run zensical serve`.
- **Dependencies.** Declare each one once, in `pyproject.toml`.
- **HAR names.** The `[RFHTTPX HAR] <relative path>` log message and the `RF_HAR_EXECUTION_ID` and `RF_HAR_ATTEMPT` environment variables are used by report tools. Changing them is a breaking change.
- **Changelog.** Add a line under the next version in `CHANGELOG.md` for any change a user would notice.
- **Commits.** Write a short summary line in the imperative, such as "Fix retry interval for Retry-After". Explain the reason in the body when it is not obvious.

## Releasing (maintainers)

1. Update `VERSION` in `src/rf_httpx/_version.py` and add a dated section to `CHANGELOG.md`.
2. Run `uv run python scripts/gen_reference.py` and commit the result.
3. Merge to `main`, then publish a GitHub release whose tag is `v<version>`, such as `v0.1.0`.
4. The `release` workflow builds the package, checks that the tag matches the version and publishes to PyPI with trusted publishing. No token is stored in the repository.

## Licence

By contributing, you agree that your contribution is licensed under the [Apache License 2.0](LICENSE).
