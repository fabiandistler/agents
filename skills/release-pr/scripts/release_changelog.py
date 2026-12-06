"""Read the top heading and one version's section of NEWS.md or CHANGELOG.md.

Used by release_state.py: R packages keep `# pkg X.Y.Z` headings in `NEWS.md`,
Python packages `## [X.Y.Z]` headings in `CHANGELOG.md`.
"""

from __future__ import annotations

import re
from pathlib import Path


def read_changelog(repo: Path, language: str, package: str) -> dict | None:
    path = repo / ("NEWS.md" if language == "r" else "CHANGELOG.md")
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    level = "# " if language == "r" else "## "
    headings = [i for i, line in enumerate(lines) if line.startswith(level)]
    if not headings:
        return {"file": path.name, "version": None, "entries": 0, "line": None}
    first = headings[0]
    end = headings[1] if len(headings) > 1 else len(lines)
    body = [line for line in lines[first + 1 : end] if line.strip()]
    entries = sum(1 for line in body if re.match(r"^\s*[-*+]\s", line))
    text = lines[first][len(level) :].strip()
    version = None
    development = False
    if language == "r":
        m = re.match(re.escape(package) + r"\s+(.+)$", text, re.IGNORECASE)
        rest = m.group(1) if m else text
        if "development version" in rest:
            development = True
        else:
            version = rest.split()[0] if rest else None
    else:
        m = re.match(r"\[?([^\]\s]+)\]?", text)
        rest = m.group(1) if m else text
        if rest.lower() == "unreleased":
            development = True
        else:
            version = rest
    return {
        "file": path.name,
        "version": version,
        "development_heading": development,
        "entries": entries,
        "line": first + 1,
    }


def section(repo: Path, language: str, version: str) -> str | None:
    path = repo / ("NEWS.md" if language == "r" else "CHANGELOG.md")
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    level = "# " if language == "r" else "## "
    start = None
    for i, line in enumerate(lines):
        if line.startswith(level):
            if start is not None:
                return "\n".join(lines[start + 1 : i]).strip() + "\n"
            if re.search(r"(?<![\w.])" + re.escape(version) + r"(?![\w.])", line):
                start = i
    if start is None:
        return None
    return "\n".join(lines[start + 1 :]).strip() + "\n"
