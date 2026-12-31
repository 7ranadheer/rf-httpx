"""Atomic file writes: write a sibling temp file, then replace the target in one step."""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Callable, Generator
from pathlib import Path
from typing import IO


@contextlib.contextmanager
def atomic_write(
    path: str | Path,
    *,
    mode: str = "w",
    encoding: str | None = "utf-8",
    newline: str | None = None,
    prefix: str = ".",
    fsync: bool = False,
    keep_mode: bool = False,
) -> Generator[IO]:
    """Yield a file to write; on success it replaces *path*, on error *path* is untouched.

    Parent directories are created. ``fsync`` flushes to disk before the replace and
    ``keep_mode`` copies the permissions of an existing target onto the new file.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    binary = "b" in mode
    handle = tempfile.NamedTemporaryFile(  # noqa: SIM115 - closed below; delete=False so replace can run
        mode=mode,
        dir=target.parent,
        prefix=prefix,
        suffix=".tmp",
        delete=False,
        encoding=None if binary else encoding,
        newline=None if binary else newline,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            yield handle
            if fsync:
                handle.flush()
                os.fsync(handle.fileno())
        if keep_mode and target.exists():
            temporary.chmod(target.stat().st_mode & 0o777)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def write_with(
    path: str | Path,
    writer: Callable[[IO], object],
    *,
    encoding: str | None = "utf-8",
    newline: str | None = None,
) -> None:
    """Atomically replace *path* with whatever *writer* writes to the file it is given."""
    with atomic_write(path, encoding=encoding, newline=newline) as handle:
        writer(handle)


def write_text(
    path: str | Path, text: str, *, encoding: str = "utf-8", newline: str | None = None
) -> None:
    """Atomically replace *path* with *text*; on error *path* is untouched."""
    write_with(path, lambda handle: handle.write(text), encoding=encoding, newline=newline)
