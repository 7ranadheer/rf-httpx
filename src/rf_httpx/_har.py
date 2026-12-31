"""Opt-in, redacted HAR recording. Never reads request streams or lazy responses."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, quote

import httpx2
from robot.api import logger
from robot.libraries.BuiltIn import BuiltIn, RobotNotRunningError

from ._fsio import atomic_write
from ._har_lifecycle import (
    ATTEMPT_ENV,
    RUN_ENV,
    new_execution_id,
    owned_directory,
    valid_execution_id,
)
from ._redaction import (
    MASK,
    header_pairs,
    is_unmasked,
    mask_form_text,
    mask_headers,
    redact_json_text,
    safe_url,
    sensitive,
    unmasking,
)

MARKER = "[RFHTTPX HAR] "


def headers(values):
    return [{"name": k, "value": v} for k, v in mask_headers(header_pairs(values))]


def body_preview(body, mime, limit):
    if not isinstance(body, (str, bytes)):
        return "[Body omitted: stream or unavailable]"
    raw = body.encode("utf-8") if isinstance(body, str) else body
    if len(raw) > limit:
        return "[Body omitted: exceeds configured capture limit]"
    try:
        text = raw.decode("utf-8")
        if "json" in mime.lower() and (redacted := redact_json_text(text)) is not None:
            return redacted
        if "application/x-www-form-urlencoded" in mime.lower():
            return mask_form_text(text)
    except (UnicodeError, ValueError):
        pass
    return "[Body omitted: only JSON and form bodies are captured]"


def _span(marks, name):
    """Milliseconds between a trace event's start and end, or -1 when it did not happen."""
    begin, end = marks.get(f"{name}.started"), marks.get(f"{name}.complete")
    return -1 if begin is None or end is None else max(0.0, (end - begin) * 1000)


def _timings(marks, t0, now):
    """HAR timings from httpcore's trace events; the times add up to the request's duration."""
    headers_sent = marks.get("send_request_headers.started")
    sent = marks.get("send_request_body.complete") or headers_sent
    first_byte = marks.get("receive_response_headers.complete")
    if headers_sent is None or first_byte is None:
        return {
            "connect": -1,
            "ssl": -1,
            "send": 0,
            "wait": max(0.0, (now - t0) * 1000),
            "receive": 0,
        }
    return {
        "connect": _span(marks, "connection.connect_tcp"),
        "ssl": _span(marks, "connection.start_tls"),
        "send": max(0.0, (sent - headers_sent) * 1000),
        "wait": max(0.0, (first_byte - sent) * 1000),
        "receive": max(
            0.0, ((marks.get("receive_response_body.complete") or now) - first_byte) * 1000
        ),
    }


def slug(value, length):
    """Portable readable name with an identity suffix to prevent normalization collisions."""
    readable = re.sub(r"[^\w.-]+", "-", value, flags=re.UNICODE).strip(".-_")[:length] or "unnamed"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return f"{readable}-{digest}"


def recording_context():
    execution = os.environ.get(RUN_ENV, "")
    suite, test = "python", "requests"
    try:
        builtin = BuiltIn()
        suite = builtin.get_variable_value("${SUITE NAME}", "python")
        test = builtin.get_variable_value("${TEST NAME}", "") or "suite-fixture"
        if not execution:
            execution = builtin.get_variable_value("${RF_HAR_EXECUTION_ID}", "")
            if not execution:
                execution = new_execution_id()
                builtin.set_global_variable("${RF_HAR_EXECUTION_ID}", execution)
    except RobotNotRunningError:
        execution = execution or new_execution_id()
    if not valid_execution_id(execution):
        raise ValueError("Invalid HAR execution identifier.")
    attempt = int(os.environ.get(ATTEMPT_ENV, "1"))
    if attempt < 1:
        raise ValueError("HAR attempt must be positive.")
    return execution, attempt, suite, test


class HarRecorder:
    @staticmethod
    def now():
        return datetime.now(UTC)

    def __init__(self, filename, include_bodies, max_body_bytes, unmask_secrets=False):
        self.unmask = None if unmask_secrets is None else bool(unmask_secrets)
        try:
            self.root = Path(BuiltIn().get_variable_value("${OUTPUT DIR}")).resolve()
        except RobotNotRunningError:
            self.root = Path.cwd().resolve()
        self.execution, self.attempt, suite, test = recording_context()
        filename = filename or "api.har"
        if any(ord(char) < 32 for char in filename):
            raise ValueError("HAR filename cannot contain control characters.")
        relative = Path(filename)
        if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".har":
            raise ValueError(
                "HAR filename must be a relative .har path within the output directory."
            )
        directory = owned_directory(self.root, self.execution) / slug(suite, 24) / slug(test, 48)
        prefix = "" if filename == "api.har" else relative.stem + "-"
        candidate = directory / relative.parent / f"{prefix}attempt-{self.attempt}.har"
        if not candidate.resolve().is_relative_to(self.root):
            raise ValueError("HAR filename must stay within the output directory.")
        self.limit = int(max_body_bytes)
        if not 0 < self.limit <= 1024 * 1024:
            raise ValueError("max_body_bytes must be between 1 and 1048576.")
        self.bodies = include_bodies
        candidate.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation avoids clobbering earlier runs or another recorder.
        for index in range(10000):
            self.path = (
                candidate
                if index == 0
                else candidate.with_stem(f"{candidate.stem}-part-{index + 1}")
            )
            try:
                with self.path.open("x", encoding="utf-8"):
                    pass
                break
            except FileExistsError:
                continue
        else:
            raise RuntimeError("No free HAR filename available.")
        self._lock = threading.Lock()
        self.data = {
            "log": {
                "version": "1.2",
                "creator": {"name": "RFHTTPX", "version": "1"},
                "entries": [],
                "_rfExecution": self.execution,
                "_rfAttempt": self.attempt,
            }
        }
        self.save()

    def save(self):
        if not self.path.parent.resolve().is_relative_to(self.root):
            raise ValueError("HAR directory no longer resides inside the output directory.")
        with atomic_write(self.path, prefix=".rf-har-") as handle:
            json.dump(self.data, handle, ensure_ascii=False)

    def append(self, entry):
        try:
            test = BuiltIn().get_variable_value("${TEST NAME}", "")
            suite = BuiltIn().get_variable_value("${SUITE NAME}", "")
        except RobotNotRunningError:
            test = suite = ""
        entry["_rfExecution"] = self.execution
        entry["_rfAttempt"] = self.attempt
        entry["_rfTest"] = f"{suite}.{test}" if test else ""
        with self._lock:  # requests may be sent from several threads at once
            self.data["log"]["entries"].append(entry)
            self.save()
        self.announce()

    def announce(self):
        reference = self.path.relative_to(self.root).as_posix()
        logger.info(MARKER + reference)
        logger.info(
            f'<a href="{quote(reference, safe="/")}">Download API HAR: {html.escape(self.path.name)}</a>',
            html=True,
        )

    # ── httpx2 event hooks: one call per request actually sent, redirect hops included ──

    def request_started(self, request):
        """Request hook: remember when it began and collect the connection's trace events."""
        marks: dict[str, float] = {}
        request.extensions["rf_har"] = (self.now(), time.monotonic(), marks)
        request.extensions["trace"] = lambda name, _info: marks.setdefault(
            name.removeprefix("http11.").removeprefix("http2."), time.monotonic()
        )

    def response_received(self, response):
        """Response hook: record one entry. RFHTTPX never streams, so reading the body here is safe."""
        with unmasking(self.unmask):
            self._record(response)

    def _record(self, response):
        response.read()
        request = response.request
        started, t0, marks = request.extensions.get("rf_har") or (self.now(), time.monotonic(), {})
        timings = _timings(marks, t0, time.monotonic())
        # HAR counts ssl inside connect, so it is not added again.
        total = max(timings["connect"], 0) + timings["send"] + timings["wait"] + timings["receive"]
        mime = response.headers.get("Content-Type", "")
        raw = response.content
        content = {"size": len(raw), "mimeType": mime}
        if self.bodies:
            content["text"] = body_preview(raw, mime, self.limit)
        query = parse_qsl(request.url.query.decode("ascii", "replace"), keep_blank_values=True)
        req = {
            "method": request.method,
            "url": safe_url(request.url),
            "httpVersion": response.http_version,
            "headers": headers(request.headers),
            "queryString": [{"name": k, "value": MASK if sensitive(k) else v} for k, v in query],
            "cookies": [],
            "headersSize": -1,
            "bodySize": int(request.headers.get("Content-Length", -1)),
        }
        if self.bodies:
            try:
                body = request.content
            except httpx2.RequestNotRead:
                body = None  # a multipart upload is a stream; it is never read for the recording
            if body or request.headers.get("Content-Length", "0") != "0":
                req["postData"] = {
                    "mimeType": request.headers.get("Content-Type", ""),
                    "text": body_preview(body, request.headers.get("Content-Type", ""), self.limit),
                }
        self.append(
            {
                "startedDateTime": started.isoformat(),
                "time": total,
                "request": req,
                "response": {
                    "status": response.status_code,
                    "statusText": response.reason_phrase or "",
                    "httpVersion": response.http_version,
                    "headers": headers(response.headers),
                    "cookies": [],
                    "content": content,
                    "redirectURL": safe_url(response.headers.get("Location", "")),
                    "headersSize": -1,
                    "bodySize": len(raw),
                },
                "cache": {},
                "timings": {"dns": -1, **timings},
                "comment": "Timings come from the connection's own events; dns is not measured "
                "separately (it is part of connect). A reused connection has connect and ssl of -1. "
                "Cookies omitted; credentials " + ("NOT masked." if is_unmasked() else "masked."),
            }
        )

    def failure(self, method, url, started, t0, error):
        with unmasking(self.unmask):
            self._record_failure(method, url, started, t0, error)

    def _record_failure(self, method, url, started, t0, error):
        elapsed = (time.monotonic() - t0) * 1000
        self.append(
            {
                "startedDateTime": started.isoformat(),
                "time": elapsed,
                "request": {
                    "method": method,
                    "url": safe_url(url),
                    "httpVersion": "",
                    "headers": [],
                    "cookies": [],
                    "queryString": [],
                    "headersSize": -1,
                    "bodySize": -1,
                },
                "response": {
                    "status": 0,
                    "statusText": type(error).__name__,
                    "httpVersion": "",
                    "headers": [],
                    "cookies": [],
                    "content": {"size": 0, "mimeType": ""},
                    "redirectURL": "",
                    "headersSize": -1,
                    "bodySize": 0,
                },
                "cache": {},
                "timings": {"send": 0, "wait": elapsed, "receive": 0},
                "_error": type(error).__name__,
            }
        )
