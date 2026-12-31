"""Status-code expectations for ``expected_status``: ANY, one code, a class, a range or a list."""

from __future__ import annotations

import re
from collections.abc import Iterable

_CLASS = re.compile(r"([1-5])xx", re.IGNORECASE)
_RANGE = re.compile(r"(\d{3})\s*-\s*(\d{3})")


class StatusSpec:
    """A set of acceptable HTTP status codes, built from the forms a test author would write.

    Accepted forms, alone or combined in a list or comma-separated text:

    - a code: ``200``
    - a class: ``2xx``
    - an inclusive range: ``200-299``
    - several of the above: ``200, 404`` or ``[200, "3xx"]``
    - ``ANY``: every status, which switches the check off
    """

    def __init__(self, spec: int | str | Iterable[int | str]) -> None:
        self.text = _describe(spec)
        self._ranges: list[tuple[int, int]] = []
        for part in _parts(spec):
            self._ranges.append(_parse_part(part, self.text))

    @property
    def is_any(self) -> bool:
        return self._ranges == [(100, 599)]

    def __contains__(self, status: int) -> bool:
        return any(low <= status <= high for low, high in self._ranges)

    def __str__(self) -> str:
        return self.text


def _parts(spec: int | str | Iterable[int | str]) -> list[int | str]:
    if isinstance(spec, bool):
        raise ValueError(f"Not a status code: {spec!r}.")
    if isinstance(spec, int):
        return [spec]
    if isinstance(spec, str):
        parts: list[int | str] = [piece.strip() for piece in spec.split(",")]
    else:
        parts = [piece.strip() if isinstance(piece, str) else piece for piece in spec]
    if not parts or any(piece == "" for piece in parts):
        raise ValueError("Give at least one status code, such as 200, 2xx or 200-299.")
    return parts


def _describe(spec: int | str | Iterable[int | str]) -> str:
    return ", ".join(str(part) for part in _parts(spec))


def _parse_part(part: int | str, whole: str) -> tuple[int, int]:
    if isinstance(part, int) and not isinstance(part, bool):
        return _checked(part, part, whole)
    if isinstance(part, str):
        if part.upper() == "ANY":
            return 100, 599
        if part.isdigit():
            return _checked(int(part), int(part), whole)
        if match := _CLASS.fullmatch(part):
            first = int(match[1]) * 100
            return first, first + 99
        if match := _RANGE.fullmatch(part):
            return _checked(int(match[1]), int(match[2]), whole)
    raise ValueError(
        f"Not a status code expectation: {part!r} in {whole!r}. "
        "Use a code (200), a class (2xx), a range (200-299), ANY, or a list of these."
    )


def _checked(low: int, high: int, whole: str) -> tuple[int, int]:
    if not (100 <= low <= high <= 599):
        raise ValueError(
            f"Status codes must be between 100 and 599 and a range must go upwards: {whole!r}."
        )
    return low, high
