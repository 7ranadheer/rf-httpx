"""Contract tests that run once per keyword, so a new keyword cannot ship half finished.

Every public keyword needs a summary, a group, an example, and examples that Robot accepts.
"""

import importlib.util
import re
from pathlib import Path

import pytest
from robot.libdocpkg import LibraryDocumentation

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = LibraryDocumentation("RFHTTPX")
KEYWORDS = {keyword.name: keyword for keyword in LIBRARY.keywords}
EXAMPLES = re.compile(r"\*\*Examples:\*\*\s*```robotframework\n(.*?)```", re.S)
IGNORED_LINES = re.compile(r"^\s*(#|\.\.\.|$)")


def examples_of(keyword) -> str:
    match = EXAMPLES.search(keyword.doc)
    return match.group(1) if match else ""


def test_the_library_exposes_the_documented_number_of_keywords():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{len(KEYWORDS)} keywords" in readme


@pytest.mark.parametrize("name", sorted(KEYWORDS))
def test_a_keyword_has_a_summary_and_a_group(name):
    keyword = KEYWORDS[name]
    first_paragraph = keyword.doc.strip().split("\n\n")[0]
    assert len(first_paragraph) > 10, f"{name} needs a one-sentence summary"
    groups = [tag for tag in keyword.tags if tag.startswith("group:")]
    assert len(groups) == 1, f"{name} needs exactly one group: tag, has {list(keyword.tags)}"


@pytest.mark.parametrize("name", sorted(KEYWORDS))
def test_a_keyword_has_an_example_that_names_it(name):
    examples = examples_of(KEYWORDS[name])
    assert examples.strip(), f"{name} needs an **Examples:** block"
    assert name.lower() in examples.lower() or name.split()[-1] in examples


@pytest.mark.parametrize("name", sorted(KEYWORDS))
def test_a_keyword_has_no_leftover_marker_text(name):
    doc = KEYWORDS[name].doc
    assert not re.search(r"\b(TODO|FIXME|XXX)\b", doc)
    assert "Bell" not in doc


def test_every_documented_example_is_accepted_by_a_robot_dry_run(tmp_path):
    """Keyword and argument names in every example must exist; nothing is sent."""
    from robot import run
    from robot.api import ExecutionResult

    lines = ["*** Settings ***", "Library    RFHTTPX", "", "*** Test Cases ***"]
    for name in sorted(KEYWORDS):
        body = [
            line
            for line in examples_of(KEYWORDS[name]).splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "[", "Suite ", "Test "))
        ]
        if body:
            lines += [f"Example {name}", *(f"    {line}" for line in body), ""]
    suite = tmp_path / "examples.robot"
    suite.write_text("\n".join(lines), encoding="utf-8")
    run(
        str(suite),
        dryrun=True,
        output=str(tmp_path / "out.xml"),
        log=None,
        report=None,
        console="none",
    )
    result = ExecutionResult(str(tmp_path / "out.xml"))
    failures = [f"{test.name}: {test.message}" for test in result.suite.tests if not test.passed]
    assert not failures, "\n".join(failures)


def test_the_keyword_reference_is_up_to_date():
    spec = importlib.util.spec_from_file_location(
        "gen_reference", ROOT / "scripts/gen_reference.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    current = (ROOT / "docs" / "keywords.md").read_text(encoding="utf-8")
    assert module.render() == current, "run: python scripts/gen_reference.py"


def test_the_changelog_copy_in_docs_matches():
    assert (ROOT / "CHANGELOG.md").read_text(encoding="utf-8") == (
        ROOT / "docs" / "changelog.md"
    ).read_text(encoding="utf-8")


def test_the_changelog_names_the_current_version():
    from rf_httpx import VERSION

    assert f"## {VERSION}" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
