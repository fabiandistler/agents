"""Consolidation candidates: the instruction files one run may select.

The term is defined in docs/glossary/factory.md#consolidation-candidate.

The caller names paths, one per line, a trailing / naming every Markdown file
below that directory (spec #1201, "Editable paths"). A path `task_paths.py`
calls never editable (a dot-path, a vendored file, a protected skill) never
qualifies, what the caller lists notwithstanding: the same rule the allowlist
check applies to the Consolidation pull request.

Standard library only.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from task_paths import never_editable


def candidate_files(root: Path, entries: Sequence[str]) -> list[str]:
    """The instruction files below ``root`` (a git checkout) that a run may consider, sorted.

    Raises `task_paths.TaskPathsError` when git cannot read the vendored marks.
    """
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
    paths = sorted(found)
    excluded = never_editable(root, paths)
    return [path for path in paths if path not in excluded]


@dataclass(frozen=True)
class Checkout:
    """The caller's checkout and the paths it names as candidates."""

    root: Path
    entries: tuple[str, ...]

    def files(self) -> list[str]:
        return candidate_files(self.root, self.entries)
