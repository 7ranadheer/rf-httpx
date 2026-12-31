"""Build docs/keywords.md and docs/changelog.md from the library itself.

Run from the repository root with the project installed:

    python scripts/gen_reference.py

The keyword reference comes from Robot Framework's Libdoc, so it can never drift from the code.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from robot.libdocpkg import LibraryDocumentation

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

GROUP_ORDER = [
    "Client Management",
    "Client Authentication",
    "HTTP Requests",
    "Getters",
    "Assertions",
    "Contract",
    "Retries and Polling",
    "Pages",
    "Load",
    "Cleanup",
    "Diagnostics",
    "Recording",
]


def group_of(keyword) -> str:
    for tag in keyword.tags:
        if tag.startswith("group:"):
            return tag.removeprefix("group:")
    return "Other"


def signature(keyword) -> str:
    parts = [str(arg) for arg in keyword.args]
    return "    ".join([keyword.name, *parts])


def summary(keyword) -> str:
    first = keyword.doc.strip().split("\n\n")[0].replace("\n", " ").strip()
    sentence = first.split(". ")[0].rstrip(".")
    return sentence.replace("|", "\\|")


def anchor(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def render() -> str:
    library = LibraryDocumentation("RFHTTPX")
    groups: dict[str, list] = {}
    for keyword in library.keywords:
        groups.setdefault(group_of(keyword), []).append(keyword)
    ordered = [g for g in GROUP_ORDER if g in groups] + sorted(
        g for g in groups if g not in GROUP_ORDER
    )

    lines = [
        "# Keywords",
        "",
        f"RFHTTPX {library.version} has {len(library.keywords)} keywords. "
        "This page is generated from the library: run `python scripts/gen_reference.py` to refresh it.",
        "",
        "## The library",
        "",
        library.doc.strip() or "",
        "",
    ]
    if library.inits:
        init = library.inits[0]
        lines += [
            "| Argument | Type | Default |",
            "| --- | --- | --- |",
        ]
        for arg in init.args:
            default = (
                ""
                if arg.default is None or str(arg.default) == "NOTHING"
                else f"`{arg.default_repr}`"
            )
            lines.append(f"| `{arg.name}` | `{arg.type or ''}` | {default} |")
        lines.append("")
    lines += ["## Groups", "", "| Group | Keywords |", "| --- | --- |"]
    for group in ordered:
        lines.append(f"| [{group}](#{anchor(group)}) | {len(groups[group])} |")
    lines.append("")
    for group in ordered:
        lines += [f"## {group}", "", "| Keyword | Summary |", "| --- | --- |"]
        for keyword in groups[group]:
            lines.append(f"| [{keyword.name}](#{anchor(keyword.name)}) | {summary(keyword)} |")
        lines.append("")
        for keyword in groups[group]:
            lines += [
                f"### {keyword.name}",
                "",
                "```robotframework",
                signature(keyword),
                "```",
                "",
                keyword.doc.strip(),
                "",
            ]
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    (DOCS / "keywords.md").write_text(render(), encoding="utf-8")
    shutil.copyfile(ROOT / "CHANGELOG.md", DOCS / "changelog.md")
    print("Wrote docs/keywords.md and docs/changelog.md")


if __name__ == "__main__":
    main()
