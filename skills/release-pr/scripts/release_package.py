"""Detect the R or Python package a repository declares, for release_state.py.

`DESCRIPTION` makes an R package (changelog `NEWS.md`); `pyproject.toml` with a
`[project]` table makes a Python package (changelog `CHANGELOG.md`).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11: regex fallback below
    tomllib = None


def read_description(repo: Path) -> dict | None:
    path = repo / "DESCRIPTION"
    if not path.is_file():
        return None
    fields: dict[str, str] = {}
    key = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line[:1].isspace() and key:
            fields[key] += " " + line.strip()
        elif ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            fields[key] = value.strip()
    if "Package" not in fields or "Version" not in fields:
        return None
    return {
        "language": "r",
        "package": fields["Package"],
        "version": fields["Version"],
        "source": "DESCRIPTION",
        "changelog": "NEWS.md",
    }


def read_pyproject(repo: Path) -> dict | None:
    path = repo / "pyproject.toml"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    if tomllib is not None:
        try:
            project = tomllib.loads(text).get("project")
        except tomllib.TOMLDecodeError as exc:
            print(f"error: pyproject.toml is malformed: {exc}", file=sys.stderr)
            sys.exit(2)
    else:
        # The regex reads only name, version and dynamic; it does not validate TOML.
        block = re.search(r"^\[project\]\n(.*?)(?=^\[|\Z)", text, re.DOTALL | re.MULTILINE)
        if not block:
            return None
        name = re.search(r'^name\s*=\s*"([^"]+)"', block.group(1), re.MULTILINE)
        version = re.search(r'^version\s*=\s*"([^"]+)"', block.group(1), re.MULTILINE)
        dynamic = re.search(r"^dynamic\s*=\s*\[[^\]]*\bversion\b", block.group(1), re.MULTILINE)
        project = {
            "name": name.group(1) if name else None,
            "version": version.group(1) if version else None,
            "dynamic": ["version"] if dynamic else [],
        }
    if not project or not project.get("name"):
        return None
    return {
        "language": "python",
        "package": project["name"],
        "version": project.get("version"),
        "dynamic_version": "version" in (project.get("dynamic") or []),
        "source": "pyproject.toml",
        "changelog": "CHANGELOG.md",
    }


def detect(repo: Path, language: str | None) -> dict:
    readers = {"r": read_description, "python": read_pyproject}
    if language:
        readers = {language: readers[language]}
    found = [p for p in (read(repo) for read in readers.values()) if p]
    if not found:
        print("error: no DESCRIPTION or pyproject.toml [project] found", file=sys.stderr)
        sys.exit(2)
    if len(found) > 1:
        print("error: both R and Python packages found; pass --language", file=sys.stderr)
        sys.exit(2)
    return found[0]
