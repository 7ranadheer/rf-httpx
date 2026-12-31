"""Owned HAR execution directories and retention; never cleans arbitrary user HARs."""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from pathlib import Path

RUN_ENV = "RF_HAR_EXECUTION_ID"
ATTEMPT_ENV = "RF_HAR_ATTEMPT"
OWNER = ".rf-har-run.json"


# os.path.isjunction needs Python 3.12; on 3.11 the resolve() check below still rejects a junction.
_is_junction = getattr(os.path, "isjunction", lambda path: False)


def new_execution_id() -> str:
    return uuid.uuid4().hex


def valid_execution_id(value: str) -> bool:
    return bool(re.fullmatch(r"[a-f0-9]{32}", value))


def owned_directory(output_dir: Path, execution_id: str) -> Path:
    if not valid_execution_id(execution_id):
        raise ValueError("Invalid HAR execution identifier.")
    root = output_dir.resolve()
    path = root / "har" / "runs" / execution_id
    if not path.resolve().is_relative_to(root):
        raise ValueError("HAR execution directory must remain within the output directory.")
    path.mkdir(parents=True, exist_ok=True)
    marker = path / OWNER
    if not marker.exists():
        try:
            with marker.open("x", encoding="utf-8") as handle:
                json.dump({"schema": 1, "execution_id": execution_id, "state": "active"}, handle)
        except FileExistsError:
            pass
    return path


def finalize_hars(
    output_xml: Path, execution_ids: set[str], report_run: str, retained: set[str]
) -> None:
    """After successful report archiving, expire only completed, explicitly owned runs.

    Active/interrupted, legacy, user-owned, and no-history recordings are preserved.
    The current execution remains available even when history retention is zero.
    """
    root = output_xml.parent.resolve()
    runs = root / "har" / "runs"
    if not runs.is_dir() or not runs.resolve().is_relative_to(root):
        return
    for directory in runs.iterdir():
        if (
            not valid_execution_id(directory.name)
            or not directory.is_dir()
            or directory.is_symlink()
            or _is_junction(directory)
            or directory.resolve().parent != runs.resolve()
        ):
            continue
        marker = directory / OWNER
        if marker.is_symlink() or not marker.is_file():
            continue
        try:
            metadata = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(metadata, dict):
            continue
        if metadata.get("schema") != 1 or metadata.get("execution_id") != directory.name:
            continue
        if directory.name in execution_ids:
            metadata.update(state="completed", report_run=report_run)
            marker.write_text(json.dumps(metadata), encoding="utf-8")
        elif metadata.get("state") == "completed" and metadata.get("report_run") not in retained:
            # Verify again immediately before recursive deletion; no computed path escapes.
            resolved = directory.resolve()
            if resolved.parent == runs.resolve() and resolved.is_relative_to(root):
                shutil.rmtree(directory)
