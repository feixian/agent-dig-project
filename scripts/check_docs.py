#!/usr/bin/env python3
"""Lightweight docs structure check for docs/README.md maintenance rules."""

from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
INDEX = DOCS / "README.md"

INDEX_ROW = re.compile(r"^\|\s*`([^`]+\.md)`\s*\|")
DOC_LINK = re.compile(
    r"(?<![A-Za-z0-9_./-])"
    r"(docs/[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)*\.md)"
)
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SNAPSHOT_NAME = re.compile(
    r"(?:19|20)\d{2}[-_]?\d{2}(?:[-_]?\d{2})?|(?:^|[-_])v\d+(?:$|[-_])"
)


def _display(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def check_docs() -> list[str]:
    errors: list[str] = []
    if not INDEX.is_file():
        return ["docs/README.md is missing"]

    docs_files = sorted(DOCS.rglob("*.md"))
    actual = {path.relative_to(DOCS).as_posix() for path in docs_files}
    index_text = INDEX.read_text(encoding="utf-8")

    indexed: set[str] = set()
    in_index = False
    for line_number, line in enumerate(index_text.splitlines(), start=1):
        if line.startswith("## 3. "):
            in_index = True
            continue
        if in_index and line.startswith("## "):
            break
        if not in_index:
            continue
        match = INDEX_ROW.match(line)
        if not match:
            continue
        target = match.group(1)
        indexed.add(target)
        if target not in actual:
            errors.append(
                f"docs/README.md:{line_number}: index target missing: docs/{target}"
            )

    for relpath in sorted(actual - {"README.md"} - indexed):
        errors.append(f"docs/README.md: missing index row for docs/{relpath}")

    for path in docs_files:
        if path == INDEX:
            continue
        relpath = _display(path)
        stem = path.stem
        if not KEBAB.match(stem) or SNAPSHOT_NAME.search(stem):
            errors.append(
                f"{relpath}: filename must be kebab-case with no date/version snapshot"
            )

    for path in docs_files:
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            for match in DOC_LINK.finditer(line):
                target = match.group(1)
                if not (ROOT / target).is_file():
                    errors.append(
                        f"{_display(path)}:{line_number}: missing docs reference {target}"
                    )

    return errors


def main() -> int:
    errors = check_docs()
    if errors:
        print("DOCS_CHECK_FAILED")
        for error in errors:
            print(" - " + error)
        return 1
    count = len(list(DOCS.rglob("*.md")))
    print(f"DOCS_CHECK_OK ({count} markdown files indexed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
