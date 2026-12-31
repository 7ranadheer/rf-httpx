"""What a request sends: one of json, form fields, raw content or multipart, never a mixture.

httpx2 does the encoding, the multipart boundary, file type guessing and the default
``Content-Type``. This module only chooses the style, rejects mixtures and bad shapes with
a message that says what to change, and opens upload files for one attempt.
"""

from __future__ import annotations

import json as jsonlib
from collections.abc import Callable, Mapping
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ._secrets import reveal


class _NotSet:
    """The default of ``json=``: ``null`` is a valid JSON body, so ``None`` cannot mean "absent"."""

    def __repr__(self) -> str:
        return "NOT_SET"

    def __bool__(self) -> bool:
        return False


NOT_SET = _NotSet()

# Which body styles each method takes. Reading verbs never send a body.
_STYLES = {
    "POST": ("json", "data", "content", "files"),
    "PUT": ("json", "data", "content", "files"),
    "PATCH": ("json", "data", "content", "files"),
    "DELETE": ("json", "content"),
    "GET": (),
    "HEAD": (),
    "OPTIONS": (),
}


@dataclass
class Prepared:
    """Arguments for ``client.build_request`` and the files to close after the attempt."""

    kwargs: dict[str, Any] = field(default_factory=dict)
    #: Content-Type to add when neither the call nor the client set one (JSON written as text).
    default_type: str | None = None
    close: Callable[[], None] = lambda: None


def build_body(
    method: str,
    where: str,
    *,
    json: Any = NOT_SET,
    data: Any = None,
    content: Any = None,
    files: Any = None,
    headers: Mapping[str, str] | None = None,
) -> Prepared:
    """Check the body arguments against the method and each other, then prepare them.

    Call it once per attempt: a retry then opens its files again instead of reusing a spent stream.
    """
    given = [
        name
        for name, value in (
            ("json", json is not NOT_SET),
            ("data", data is not None),
            ("content", content is not None),
            ("files", files is not None),
        )
        if value
    ]
    if not given:
        return Prepared()
    allowed = _STYLES.get(method.upper(), ())
    for name in given:
        if name not in allowed:
            raise ValueError(_not_allowed(where, method.upper(), name, allowed))
    if set(given) not in ({"json"}, {"data"}, {"content"}, {"files"}, {"data", "files"}):
        raise ValueError(
            f"{where}: {' and '.join(f'{name}=' for name in given)} cannot be combined. "
            "Use one body style: json=, content=, data=, or files= (which may carry data= fields)."
        )
    if json is not NOT_SET:
        return _json(where, json)
    if content is not None:
        return _content(where, content)
    return _form_or_files(where, data, files, headers)


def _not_allowed(where: str, method: str, name: str, allowed: tuple[str, ...]) -> str:
    if not allowed:
        return (
            f"{where}: {method} does not send a body, so {name}= is not accepted. "
            "Put values in the URL with params=."
        )
    return (
        f"{where}: {method} does not take {name}=. "
        f"It takes {' and '.join(f'{style}=' for style in allowed)}."
    )


def _json(where: str, value: Any) -> Prepared:
    if isinstance(value, (str, bytes, bytearray)):
        # Robot suites write JSON as text. Check it is JSON and send it as written.
        text = value if isinstance(value, str) else bytes(value).decode("utf-8")
        try:
            jsonlib.loads(text)
        except ValueError as exc:
            raise ValueError(
                f"{where}: json= got text that is not valid JSON ({exc}). "
                "Pass a dict or list, or fix the text. For a body that is not JSON use content=."
            ) from exc
        return Prepared({"content": text.encode("utf-8")}, default_type="application/json")
    value = reveal(value)
    if value is None:
        # httpx2 reads json=None as "no JSON", but null is a valid body here.
        return Prepared({"content": b"null"}, default_type="application/json")
    try:
        jsonlib.dumps(value, allow_nan=False)  # httpx2 encodes it; this gives the friendly error
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{where}: json= cannot be written as JSON ({exc}). "
            "Use only text, numbers, booleans, null, lists and dictionaries."
        ) from exc
    return Prepared({"json": value})


def _content(where: str, value: Any) -> Prepared:
    if isinstance(value, bool) or not isinstance(value, (str, bytes, bytearray)):
        raise ValueError(
            f"{where}: content= must be text or bytes, got {type(value).__name__}. "
            "For a dict use json= (JSON) or data= (form fields)."
        )
    return Prepared({"content": value if isinstance(value, str) else bytes(value)})


def _form_or_files(
    where: str, data: Any, files: Any, headers: Mapping[str, str] | None
) -> Prepared:
    fields = None
    if data is not None:
        if not isinstance(data, Mapping):
            raise ValueError(
                f"{where}: data= must be a dictionary of form fields, got {type(data).__name__}. "
                "To send text as it is, use content=."
            )
        fields = reveal(dict(data))
    if files is None:
        return Prepared({"data": fields})
    for key, value in (headers or {}).items():
        if key.lower() == "content-type" and str(value).lower().startswith("multipart/"):
            raise ValueError(
                f"{where}: remove the Content-Type header. A multipart body needs a boundary "
                "that the library adds for you."
            )
    stack = ExitStack()
    try:
        parts = [_file_part(where, name, spec, stack) for name, spec in _file_items(where, files)]
    except BaseException:
        stack.close()
        raise
    return Prepared({"files": parts, "data": fields}, close=stack.close)


def _file_items(where: str, files: Any) -> list[tuple[str, Any]]:
    if isinstance(files, Mapping):
        return list(files.items())
    if isinstance(files, (list, tuple)) and files:
        pairs = []
        for item in files:
            if not (isinstance(item, (list, tuple)) and len(item) == 2):
                break
            pairs.append((str(item[0]), item[1]))
        else:
            return pairs
    raise ValueError(
        f"{where}: files= must be a dictionary such as {{'file': 'report.pdf'}}, or a list of "
        "(field, file) pairs when one field repeats."
    )


def _file_part(where: str, name: str, spec: Any, stack: ExitStack) -> tuple[str, tuple]:
    """One multipart part from a path, ``(path, type)`` or in-memory ``(filename, bytes[, type])``.

    httpx2 guesses the type from the filename when none is given.
    """
    kind: tuple[str, ...]
    if isinstance(spec, (list, tuple)) and len(spec) >= 2 and isinstance(spec[1], (bytes, str)):
        first, second, *rest = spec
        if isinstance(second, (bytes, bytearray)):
            return name, (str(first), bytes(second), *rest)
        path, kind = Path(str(first)), (str(second),)
    elif isinstance(spec, (str, Path)):
        path, kind = Path(spec), ()
    else:
        raise ValueError(
            f"{where}: file for field '{name}' must be a path, (path, content_type) or "
            f"(filename, bytes, content_type), got {type(spec).__name__}."
        )
    if not path.is_file():
        raise FileNotFoundError(f"{where}: file for field '{name}' not found: {path}")
    return name, (path.name, stack.enter_context(path.open("rb")), *kind)
