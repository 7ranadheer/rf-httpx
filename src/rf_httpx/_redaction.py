"""Shared credential masking for HTTP logs, cURL commands and HAR exports.

One policy for every place a request or response is shown: a name is sensitive when it is a known
credential name or when the suite added it with ``Mask Sensitive Names``.
"""

import json
import os
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ._keys import SECRET_KEY_NAMES as _SENSITIVE_BODY_KEYS
from ._keys import compact_key as _normalize_key
from ._keys import is_secret_key

MASK = "***redacted***"

_extra: set[str] = set()

# Unmasking is for debugging only. It is on for the whole process (the library switch) or for the
# current call (``unmasking``); every function below then shows the real value.
_unmasked_everywhere = [False]
_unmasked_here: ContextVar[bool | None] = ContextVar("rfhttpx_unmask_secrets", default=None)


def set_unmasked(on: bool) -> None:
    """Turn unmasking on or off for the whole process (the library-wide switch)."""
    _unmasked_everywhere[0] = bool(on)


def is_unmasked() -> bool:
    """The call's own choice when it made one, else the library-wide setting."""
    here = _unmasked_here.get()
    return _unmasked_everywhere[0] if here is None else here


@contextmanager
def unmasking(on: bool | None = True) -> Iterator[None]:
    """Show real values (``True``) or hide them (``False``) inside the block.

    ``None`` leaves the library-wide setting alone, so a call that is not told anything follows
    it, and a call that is told ``False`` stays masked even when the library switch is on.
    """
    if on is None:
        yield
        return
    token = _unmasked_here.set(bool(on))
    try:
        yield
    finally:
        _unmasked_here.reset(token)


def mask_names(names: Iterable[str], *, reset: bool = False) -> list[str]:
    """Also treat ``names`` as sensitive (headers, query parameters, JSON and form fields).

    Names are compared without case, spaces, dashes and underscores. ``reset`` forgets the names
    added earlier first. Returns the names now in force.
    """
    if reset:
        _extra.clear()
    for name in names:
        key = _normalize_key(str(name))
        if not key:
            raise ValueError("A sensitive name must contain a letter or a digit.")
        _extra.add(key)
    return sorted(_extra)


def is_credential_name(name: Any) -> bool:
    """Whether a header, parameter or field name holds a credential, whatever is unmasked."""
    key = _normalize_key(str(name))
    return key in _SENSITIVE_BODY_KEYS or key in _extra or is_secret_key(str(name))


def sensitive(name: Any) -> bool:
    """Whether a value under this name is hidden in what is shown (false when unmasked)."""
    return not is_unmasked() and is_credential_name(name)


def safe_url(url: Any) -> str:
    """The URL without a password, and with credential query parameters masked."""
    if is_unmasked():
        return str(url)
    try:
        parts = urlsplit(str(url))
    except ValueError:
        return "[Invalid URL omitted]"
    host = parts.netloc.rsplit("@", 1)[-1]
    query = urlencode(
        [
            (k, MASK if sensitive(k) else v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
        ]
    )
    return urlunsplit((parts.scheme, host, parts.path, query, ""))


def header_pairs(headers: Any) -> list[tuple[str, str]]:
    """Every header as sent or received, one pair each: a repeated name (``Set-Cookie``) stays repeated.

    ``items()`` on an httpx2 ``Headers`` joins repeated names with ", ", which hides them.
    """
    raw = getattr(headers, "raw", None)
    if raw is not None:
        return [(k.decode("latin-1"), v.decode("latin-1")) for k, v in raw]
    items = headers.items() if isinstance(headers, Mapping) else headers
    return [(str(k), str(v)) for k, v in items]


def mask_headers(values: Mapping[str, Any] | Iterable[tuple[str, Any]]) -> list[tuple[str, str]]:
    """``(name, value)`` pairs with credential values masked and redirect targets made safe."""
    items = values.items() if isinstance(values, Mapping) else values
    return [
        (
            str(k),
            MASK
            if sensitive(k)
            else safe_url(v)
            if str(k).lower() in ("location", "referer")
            else str(v),
        )
        for k, v in items
    ]


def mask_form_text(text: str) -> str:
    """Form-encoded text with credential fields masked."""
    if is_unmasked():
        return text
    return urlencode(
        [(k, MASK if sensitive(k) else v) for k, v in parse_qsl(text, keep_blank_values=True)]
    )


def _redact_sensitive_json(value: Any) -> Any:
    """Recursively mask known-sensitive fields in a JSON-like structure."""
    if isinstance(value, dict):
        return {
            k: MASK if isinstance(k, str) and _is_key(k) else _redact_sensitive_json(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_sensitive_json(v) for v in value]
    return value


def redact_value(value: Any) -> Any:
    """A JSON-like value with credential fields masked at every depth."""
    return value if is_unmasked() else _redact_sensitive_json(value)


def _is_key(name: str) -> bool:
    """Body fields match by exact name, as before: ``tokens_remaining`` is not a credential."""
    key = _normalize_key(name)
    return key in _SENSITIVE_BODY_KEYS or key in _extra


def redact_json_text(text: str) -> str | None:
    """JSON text with credential fields masked, or ``None`` when the text is not JSON."""
    try:
        parsed = json.loads(text)
        if is_unmasked():
            return text
        return json.dumps(_redact_sensitive_json(parsed), ensure_ascii=False)
    except ValueError:
        return None


_TRUE = {"1", "true", "yes", "on"}
SWITCH_ENV = "RFHTTPX_UNMASK_SECRETS"
CI_OVERRIDE_ENV = "RFHTTPX_UNMASK_IN_CI"


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE


def in_ci() -> bool:
    """True on a CI runner: ``CI`` or ``GITLAB_CI`` is set to anything but empty, 0 or false."""
    return any(
        os.environ.get(name, "").strip().lower() not in ("", "0", "false", "no")
        for name in ("CI", "GITLAB_CI")
    )


def library_switch(requested: bool) -> tuple[bool, str]:
    """Whether the library-wide unmask switch is on, and a message to log when it is on or refused.

    The switch is the ``unmask_secrets`` import argument or ``RFHTTPX_UNMASK_SECRETS``. On a CI
    runner it is ignored unless ``RFHTTPX_UNMASK_IN_CI`` is also true, so a debug setting left in a
    pipeline does not write real credentials into logs that many people can read.
    """
    if not (requested or _flag(SWITCH_ENV)):
        return False, ""
    if in_ci() and not _flag(CI_OVERRIDE_ENV):
        return False, (
            "unmask_secrets was ignored because this looks like a CI run. Credentials stay masked. "
            f"Set {CI_OVERRIDE_ENV}=true as well if you really want them in the CI logs."
        )
    return True, (
        "unmask_secrets is ON: credentials are NOT masked in logs, cURL commands and HAR files. "
        "Do not share log.html, output.xml, the report or HAR files from this run."
    )
