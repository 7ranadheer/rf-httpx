"""Compare a JSON value with an expected one: subset or exact, ignored paths, order, tolerance."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any
from uuid import UUID

from ._redaction import MASK, redact_value, sensitive

MODES = ("subset", "exact")
LIMIT = 20
_MISSING = object()
_PLACEHOLDER = re.compile(
    r"<(any|string|number|integer|boolean|array|object|uuid|datetime|date|missing"
    r"|regex:(?P<re>.+))>",
    re.DOTALL,
)
_TOKEN = re.compile(r"\*\*|\*|\[(?P<i>\d+|\*)\]|(?P<k>[^.\[\]]+)")
_PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

Path = tuple[str | int, ...]


def parse_pattern(text: str) -> tuple[str | int, ...]:
    """``items[*].id`` -> ``("items", "*", "id")``; ``**`` matches any number of steps."""
    body = text.strip()
    if body.startswith("$"):
        body = body[1:]
    parts: list[str | int] = []
    for token in _TOKEN.finditer(body):
        if token["i"] is not None:
            parts.append("*" if token["i"] == "*" else int(token["i"]))
        elif token["k"] is not None:
            parts.append(token["k"])
        else:
            parts.append(token.group(0))
    if not parts:
        raise ValueError(
            f"'{text}' is not a path to ignore. Use a form such as 'id' or 'items[*].id'."
        )
    return tuple(parts)


def show(path: Path) -> str:
    out = "$"
    for step in path:
        if isinstance(step, int):
            out += f"[{step}]"
        elif _PLAIN.fullmatch(step):
            out += f".{step}"
        else:
            out += f"[{json.dumps(step)}]"
    return out


def _hit(path: Path, pattern: tuple[str | int, ...]) -> bool:
    if not pattern:
        return not path
    head = pattern[0]
    if head == "**":
        return any(_hit(path[n:], pattern[1:]) for n in range(len(path) + 1))
    if not path:
        return False
    step = path[0]
    if head == "*" or head == step or (isinstance(step, int) and head == str(step)):
        return _hit(path[1:], pattern[1:])
    return False


def _kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _short(value: Any) -> str:
    text = json.dumps(value, default=str, ensure_ascii=False)
    return text if len(text) <= 80 else text[:77] + "..."


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class Differ:
    def __init__(
        self,
        *,
        exact: bool,
        ignore: list[tuple[str | int, ...]],
        ignore_order: bool,
        tolerance: float,
    ) -> None:
        self.exact = exact
        self.ignore = ignore
        self.ignore_order = ignore_order
        self.tolerance = tolerance

    def ignored(self, path: Path) -> bool:
        return any(_hit(path, pattern) for pattern in self.ignore)

    def _value(self, path: Path, value: Any) -> str:
        if any(isinstance(step, str) and sensitive(step) for step in path):
            return MASK
        return _short(redact_value(value))

    def compare(self, actual: Any, expected: Any, path: Path = ()) -> list[str]:
        if self.ignored(path):
            return []
        if isinstance(expected, str):
            found = _PLACEHOLDER.fullmatch(expected)
            if found:
                return self._placeholder(actual, expected, found, path)
        if isinstance(expected, dict):
            return self._object(actual, expected, path)
        if isinstance(expected, list):
            return self._array(actual, expected, path)
        if self._same(actual, expected):
            return []
        if _kind(actual) != _kind(expected) and not (_number(actual) and _number(expected)):
            return [
                f"{show(path)}: expected {_kind(expected)} {self._value(path, expected)}, "
                f"got {_kind(actual)} {self._value(path, actual)}"
            ]
        return [
            f"{show(path)}: expected {self._value(path, expected)}, got {self._value(path, actual)}"
        ]

    def _same(self, actual: Any, expected: Any) -> bool:
        if _number(actual) and _number(expected):
            return (
                abs(actual - expected) <= self.tolerance if self.tolerance else actual == expected
            )
        return type(actual) is type(expected) and actual == expected

    def _object(self, actual: Any, expected: dict, path: Path) -> list[str]:
        if not isinstance(actual, dict):
            return [
                f"{show(path)}: expected an object, got {_kind(actual)} {self._value(path, actual)}"
            ]
        out: list[str] = []
        for key, value in expected.items():
            here = (*path, key)
            if key not in actual:
                if value == "<missing>" or self.ignored(here):
                    continue
                out.append(f"{show(here)}: missing (expected {self._value(here, value)})")
                continue
            out += self.compare(actual[key], value, here)
        if self.exact:
            out += [
                f"{show((*path, key))}: unexpected key"
                for key in actual
                if key not in expected and not self.ignored((*path, key))
            ]
        return out

    def _array(self, actual: Any, expected: list, path: Path) -> list[str]:
        if not isinstance(actual, list):
            return [
                f"{show(path)}: expected an array, got {_kind(actual)} {self._value(path, actual)}"
            ]
        if self.ignore_order:
            return self._unordered(actual, expected, path)
        if len(actual) != len(expected):
            return [f"{show(path)}: expected {len(expected)} items, got {len(actual)}"]
        out: list[str] = []
        for index, (got, want) in enumerate(zip(actual, expected, strict=True)):
            out += self.compare(got, want, (*path, index))
        return out

    def _unordered(self, actual: list, expected: list, path: Path) -> list[str]:
        out: list[str] = []
        if self.exact and len(actual) != len(expected):
            out.append(f"{show(path)}: expected {len(expected)} items, got {len(actual)}")
        elif len(actual) < len(expected):
            out.append(f"{show(path)}: expected at least {len(expected)} items, got {len(actual)}")
        diffs = [
            [self.compare(got, want, (*path, g)) for g, got in enumerate(actual)]
            for want in expected
        ]
        owner: dict[int, int] = {}

        def place(want: int, seen: set[int]) -> bool:
            for got in range(len(actual)):
                if diffs[want][got] or got in seen:
                    continue
                seen.add(got)
                if got not in owner or place(owner[got], seen):
                    owner[got] = want
                    return True
            return False

        matched = {want for want in range(len(expected)) if place(want, set())}
        for want in range(len(expected)):
            if want in matched:
                continue
            here = (*path, want)
            if not actual:
                out.append(f"{show(here)}: no item to match with")
                continue
            free = [g for g in range(len(actual)) if g not in owner] or list(range(len(actual)))
            best = min(free, key=lambda g: len(diffs[want][g]))
            out.append(f"{show(here)}: no item in the array matches; the closest is item {best}:")
            out += [f"    {line}" for line in diffs[want][best]]
        return out

    def _placeholder(self, actual: Any, text: str, found: re.Match, path: Path) -> list[str]:
        name = found.group(1).split(":")[0]
        got = self._value(path, actual)
        bad = [f"{show(path)}: expected {text}, got {_kind(actual)} {got}"]
        if name == "any":
            return []
        if name == "missing":
            return [f"{show(path)}: expected to be absent, got {got}"]
        if name == "string":
            return [] if isinstance(actual, str) else bad
        if name == "number":
            return [] if _number(actual) else bad
        if name == "integer":
            ok = isinstance(actual, int) and not isinstance(actual, bool)
            return [] if ok or (isinstance(actual, float) and actual.is_integer()) else bad
        if name == "boolean":
            return [] if isinstance(actual, bool) else bad
        if name == "array":
            return [] if isinstance(actual, list) else bad
        if name == "object":
            return [] if isinstance(actual, dict) else bad
        if not isinstance(actual, str):
            return bad
        if name == "regex":
            try:
                return [] if re.fullmatch(found.group("re"), actual) else bad
            except re.error as exc:
                raise ValueError(f"{text} is not a valid regular expression ({exc}).") from exc
        try:
            if name == "uuid":
                UUID(actual)
            elif name == "datetime":
                datetime.fromisoformat(actual)
                if len(actual) <= 10:
                    return bad
            else:
                date.fromisoformat(actual)
        except ValueError:
            return bad
        return []


def compare_json(
    actual: Any,
    expected: Any,
    *,
    mode: str = "subset",
    ignore: list[str] | None = None,
    ignore_order: bool = False,
    tolerance: float = 0.0,
) -> list[str]:
    """Return one line per difference; an empty list means the values match."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}, got '{mode}'.")
    if tolerance < 0:
        raise ValueError(f"tolerance cannot be negative, got {tolerance}.")
    differ = Differ(
        exact=mode == "exact",
        ignore=[parse_pattern(item) for item in ignore or []],
        ignore_order=ignore_order,
        tolerance=tolerance,
    )
    return differ.compare(actual, expected)


def describe(lines: list[str], mode: str, where: str) -> str:
    count = sum(1 for line in lines if not line.startswith("    "))
    shown: list[str] = []
    seen = 0
    for line in lines:
        if not line.startswith("    "):
            seen += 1
            if seen > LIMIT:
                break
        shown.append(line)
    text = "\n".join(shown)
    more = f"\n... and {count - LIMIT} more" if count > LIMIT else ""
    noun = "difference" if count == 1 else "differences"
    return f"{where} does not match the expected value (mode={mode}, {count} {noun}):\n{text}{more}"
