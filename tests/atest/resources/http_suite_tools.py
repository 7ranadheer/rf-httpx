"""Helpers for the offline RFHTTPX assertion suite.

``run_fixture_suite`` runs a small Robot suite whose tests fail on purpose and reports what Robot
recorded, so the suite can prove how hard (fail-fast) and soft (continue-on-failure) assertions
behave. ``untested_keywords`` lists RFHTTPX keywords that no given suite file mentions.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from robot.api import ExecutionResult, ResultVisitor
from robot.api.deco import keyword
from robot.libdocpkg import LibraryDocumentation


class _Collect(ResultVisitor):
    def __init__(self) -> None:
        self.tests: dict[str, dict] = {}

    def visit_test(self, test) -> None:
        steps = []

        def walk(items) -> None:
            for item in items:
                if getattr(item, "type", "") == "KEYWORD":
                    steps.append({"name": item.full_name, "status": item.status})
                walk(getattr(item, "body", []))

        walk(test.body)
        self.tests[test.name] = {
            "status": test.status,
            "message": test.message,
            "tags": sorted(str(t) for t in test.tags),
            "steps": steps,
        }


_CACHE: dict[tuple[str, str], dict[str, dict]] = {}


@keyword("Run Fixture Suite")
def run_fixture_suite(suite: str, base_url: str) -> dict[str, dict]:
    """Run ``suite`` against ``base_url`` in its own Robot process; return what each test recorded.

    A separate process keeps the nested run away from the running suite's logging. The result is
    kept, so several tests can read one run.
    """
    key = (suite, base_url)
    if key not in _CACHE:
        with tempfile.TemporaryDirectory() as out:
            subprocess.run(
                [
                    sys.executable, "-m", "robot",
                    "--variable", f"BASE:{base_url}",
                    "--output", f"{out}/output.xml",
                    "--log", "NONE", "--report", "NONE", "--quiet",
                    suite,
                ],
                check=False,
                capture_output=True,
                timeout=120,
            )  # fmt: skip
            collector = _Collect()
            ExecutionResult(f"{out}/output.xml").visit(collector)
        _CACHE[key] = collector.tests
    return _CACHE[key]


@keyword("Untested RFHTTPX Keywords")
def untested_keywords(*suite_files: str) -> list[str]:
    """Names of RFHTTPX keywords that appear in none of ``suite_files`` as a whole word."""
    text = "\n".join(Path(f).read_text(encoding="utf-8") for f in suite_files)
    names = [k.name for k in LibraryDocumentation("RFHTTPX").keywords]
    return [
        n for n in names if not re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", text, re.IGNORECASE)
    ]
