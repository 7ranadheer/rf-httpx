"""Response parsing, schema assertions and masked diagnostic formatting."""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any

import httpx2
import jsonschema
from assertionengine import AssertionOperator, verify_assertion

from ._diagnostics import log_reproduction, request_of
from ._redaction import header_pairs, mask_headers, redact_json_text, safe_url, sensitive

JSONValue = str | int | float | bool | list | dict | None
JSONType = dict[Hashable, JSONValue] | list[JSONValue] | JSONValue


def response_json(response: httpx2.Response) -> JSONType:
    try:
        return response.json()
    except Exception as exc:
        raise AssertionError(
            f"Response body is not valid JSON"
            f"{'' if response.is_success else f' (the response was {response.status_code} {response.reason_phrase})'}.\n"
            f"Content-Type : {response.headers.get('content-type', 'unknown')}\n"
            f"Body         : {response.text[:500]}"
        ) from exc


def check(
    actual: Any,
    operator: AssertionOperator | None,
    expected: Any,
    name: str,
    message: str | None,
    response: httpx2.Response | None = None,
) -> Any:
    """Return ``actual``; when an operator is given, also assert it, Browser-library style.

    ``then`` hands the value to an expression, so its result is what the keyword returns.
    """
    if operator is None:
        return actual
    if operator not in (AssertionOperator.validate, AssertionOperator.then):
        expected = coerce_expected(actual, expected)
    try:
        return verify_assertion(actual, operator, expected, name, message)
    except AssertionError:
        if response is not None:
            log_reproduction(request_of(response))
        raise


def coerce_expected(actual: Any, expected: Any) -> Any:
    """Turn Robot's text argument into the type of the value so ``== 200`` and ``< 500`` work."""
    if not isinstance(expected, str) or isinstance(actual, str) or actual is None:
        return expected
    try:
        if isinstance(actual, bool):
            return expected.strip().lower() in ("true", "yes", "1")
        if isinstance(actual, int):
            number = float(expected)
            return int(number) if number.is_integer() else number
        if isinstance(actual, float):
            return float(expected)
    except ValueError:
        return expected
    return expected


def validate_json_schema(response: httpx2.Response, schema: dict) -> None:
    body = response_json(response)
    try:
        jsonschema.validate(body, schema)
    except jsonschema.ValidationError as exc:
        log_reproduction(request_of(response))
        path = " > ".join(str(p) for p in exc.absolute_path) or "root"
        problem = exc.message
        if any(isinstance(step, str) and sensitive(step) for step in exc.absolute_path):
            problem = "the value is not valid (masked because the name looks secret)"
        raise AssertionError(
            f"Response body failed schema validation.\nPath    : {path}\nProblem : {problem}"
        ) from exc
    except jsonschema.SchemaError as exc:
        schema_path = " > ".join(str(p) for p in exc.path) or "root"
        raise AssertionError(
            f"The JSON Schema passed to 'Assert JSON Schema' is itself invalid.\n"
            f"Path    : {schema_path}\n"
            f"Problem : {exc.message}"
        ) from exc


def elapsed_ms(response: httpx2.Response) -> float:
    """Milliseconds the call took: the recorded value, else httpx2's own timer when it has one."""
    recorded = getattr(response, "elapsed_ms", None)
    if recorded is not None:
        return recorded
    try:
        return response.elapsed.total_seconds() * 1000
    except RuntimeError:  # a response built by hand and not yet read has no timer
        return 0.0


def format_response(
    response: httpx2.Response, log_body: bool = True, max_body_length: int = 2000
) -> str:
    elapsed = elapsed_ms(response)
    headers_fmt = "\n  ".join(f"{k}: {v}" for k, v in mask_headers(header_pairs(response.headers)))
    lines = [
        "━━━ Response ━━━",
        f"  URL     : {safe_url(response.url)}",
        f"  Status  : {response.status_code} {response.reason_phrase}",
        f"  Time    : {elapsed:.0f} ms",
        f"  Headers :\n  {headers_fmt}",
    ]
    if log_body:
        body = response.text
        if "json" in response.headers.get("content-type", "").lower():
            body = redact_json_text(body) or body
        if len(body) > max_body_length:
            body = body[:max_body_length] + f"\n… [truncated at {max_body_length} chars]"
        lines.append(f"  Body    :\n{body}")
    return "\n".join(lines)
