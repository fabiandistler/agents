"""The Consolidation gate's candidates: the instruction files one run may consider.

The caller names paths, one per line, a trailing / naming every Markdown file
below that directory (spec #1201, "Editable paths"). Some never qualify, what
the caller lists notwithstanding: paths under `.github/`, `.claude/` or
`.git/`, vendored paths (`linguist-vendored` in `.gitattributes`) and skills
listed in `.github/protected-skills.txt`.

Standard library only.
"""

from __future__ import annotations

import fnmatch
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PROTECTED_SKILLS = ".github/protected-skills.txt"
NEVER_EDITED = frozenset({".github", ".claude", ".git"})


def _vendored_patterns(root: Path) -> list[str]:
    path = root / ".gitattributes"
    if not path.is_file():
        return []
    patterns = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2 and not parts[0].startswith("#") and "linguist-vendored" in parts[1:]:
            patterns.append(parts[0])
    return patterns


def _vendored(path: str, patterns: list[str]) -> bool:
    return any(
        (pattern.endswith("/**") and path.startswith(pattern[:-2]))
        or fnmatch.fnmatchcase(path, pattern)
        for pattern in patterns
    )


def _protected_skills(root: Path) -> frozenset[str]:
    path = root / PROTECTED_SKILLS
    if not path.is_file():
        return frozenset()
    lines = path.read_text(encoding="utf-8").splitlines()
    names = (line.split("#", 1)[0].strip() for line in lines)
    return frozenset(name for name in names if name)


def candidate_files(root: Path, entries: Sequence[str]) -> list[str]:
    """The instruction files below ``root`` that a run may consider, sorted."""
    vendored = _vendored_patterns(root)
    protected = _protected_skills(root)
    found: set[str] = set()
    for raw in entries:
        entry = raw.strip()
        if not entry:
            continue
        if entry.endswith("/"):
            base = root / entry
            paths = sorted(base.rglob("*.md")) if base.is_dir() else []
            found.update(path.relative_to(root).as_posix() for path in paths if path.is_file())
        elif (root / entry).is_file():
            found.add(entry)
    kept = []
    for path in sorted(found):
        parts = path.split("/")
        if {part.lower() for part in parts[:-1]} & NEVER_EDITED or _vendored(path, vendored):
            continue
        if parts[0] == "skills" and len(parts) > 2 and parts[1] in protected:
            continue
        kept.append(path)
    return kept


@dataclass(frozen=True)
class Checkout:
    """The caller's checkout and the paths it names as candidates."""

    root: Path
    entries: tuple[str, ...]

    def files(self) -> list[str]:
        return candidate_files(self.root, self.entries)
