"""Showing a request: a log block, a cURL command, trace headers and a hint on failure.

Everything shown is masked with the same rules as the HAR file (``_redaction``) unless the caller
asks to reveal secrets for a command they will run themselves.
"""

from __future__ import annotations

import json
import secrets
import shlex
from collections.abc import Mapping
from dataclasses import dataclass

import httpx2
from robot.api import logger

from ._redaction import (
    MASK,
    is_unmasked,
    mask_form_text,
    mask_headers,
    redact_json_text,
    safe_url,
)

# Headers curl or the server supplies itself; leaving them out keeps a command short and portable.
_SKIPPED = frozenset({"host", "content-length", "connection", "accept-encoding"})


def _is_noise(name: str, value: str) -> bool:
    lower = name.lower()
    return (
        lower in _SKIPPED
        or (lower == "accept" and value == "*/*")
        or (lower == "user-agent" and value.startswith("python-httpx"))
    )


def _body(request: httpx2.Request, reveal: bool) -> tuple[str | None, str]:
    """``(text, note)``: the body as text when it can be shown, else a note on why not."""
    kind = request.headers.get("content-type", "").lower()
    if kind.startswith("multipart/"):
        return None, "multipart upload; the files are not shown"
    try:
        raw = request.content
    except httpx2.RequestNotRead:
        return None, "streamed body; not shown"
    if not raw:
        return None, ""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, f"binary body, {len(raw)} bytes"
    if reveal:
        return text, ""
    if "json" in kind:
        masked = redact_json_text(text)
        if masked is None or json.loads(masked) == json.loads(text):
            return text, ""  # nothing to mask: keep the bytes that were sent
        return masked, ""
    if "x-www-form-urlencoded" in kind:
        return mask_form_text(text), ""
    return text, ""


def _sent_headers(request: httpx2.Request) -> list[tuple[str, str]]:
    """The headers with the spelling they were written in, not httpx2's lower-case keys."""
    return [(k.decode("latin-1"), v.decode("latin-1")) for k, v in request.headers.raw]


def format_request(
    request: httpx2.Request, log_body: bool = True, max_body_length: int = 2000
) -> str:
    headers = "\n  ".join(f"{k}: {v}" for k, v in mask_headers(_sent_headers(request)))
    lines = [
        "━━━ Request ━━━",
        f"  Method  : {request.method}",
        f"  URL     : {safe_url(request.url)}",
        f"  Headers :\n  {headers}",
    ]
    if log_body:
        text, note = _body(request, reveal=is_unmasked())
        if text is not None:
            if len(text) > max_body_length:
                text = text[:max_body_length] + f"\n… [truncated at {max_body_length} chars]"
            lines.append(f"  Body    :\n{text}")
        elif note:
            lines.append(f"  Body    : [{note}]")
    return "\n".join(lines)


def curl_command(request: httpx2.Request, reveal: bool | None = None) -> str:
    """A ``curl`` command that repeats the request. Credentials are masked unless ``reveal`` (default: the library setting)."""
    if reveal is None:
        reveal = is_unmasked()
    method = request.method.upper()
    url = str(request.url) if reveal else safe_url(request.url)
    parts = ["curl"]
    if method == "HEAD":
        parts.append("-I")
    elif method != "GET":
        parts.append(f"-X {method}")
    parts.append(shlex.quote(url))
    sent = _sent_headers(request)
    for name, value in sent if reveal else mask_headers(sent):
        if not _is_noise(name, value):
            parts.append(f"-H {shlex.quote(f'{name}: {value}')}")
    text, note = _body(request, reveal)
    if text is not None:
        parts.append(f"--data-raw {shlex.quote(text)}")
    command = " \\\n  ".join(parts)
    return f"{command}\n# {note}" if note else command


def log_reproduction(request: httpx2.Request | None) -> None:
    """Put a masked cURL command in the log, so a failure can be repeated by hand."""
    if request is not None:
        note = "secrets are NOT masked" if is_unmasked() else f"secrets are masked as {MASK}"
        logger.info(f"Reproduce with ({note}):\n{curl_command(request)}")


def request_of(response: httpx2.Response) -> httpx2.Request | None:
    try:
        return response.request
    except RuntimeError:  # a response built by hand has no request
        return None


@dataclass(frozen=True)
class TraceSetting:
    request_id_header: str | None
    traceparent: bool


def apply_trace(
    headers: Mapping[str, str] | None, setting: TraceSetting | None
) -> tuple[dict[str, str] | None, str]:
    """``headers`` plus new trace headers the call did not set itself, and a log label."""
    if setting is None:
        return (dict(headers) if headers else None), ""
    result = dict(headers or {})
    present = {k.lower() for k in result}
    labels = []
    if setting.request_id_header and setting.request_id_header.lower() not in present:
        value = secrets.token_hex(16)
        result[setting.request_id_header] = value
        labels.append(f"{setting.request_id_header}={value}")
    if setting.traceparent and "traceparent" not in present:
        value = f"00-{secrets.token_hex(16)}-{secrets.token_hex(8)}-01"
        result["traceparent"] = value
        labels.append(f"traceparent={value}")
    return result, " ".join(labels)
