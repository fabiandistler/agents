"""The paths no Retro or Consolidation run may edit, whatever its caller lists.

One rule for the Consolidation gate's candidates (`consolidation_candidates.py`)
and the allowlist check on the task's pull request (`check_task_allowlist.py`).
A path is never editable when:

- one of its components starts with ``.`` (``.github/``, ``.claude/``,
  ``.git/``, ``.gitattributes``, ``..``);
- git marks it ``linguist-vendored`` (``git check-attr``, so the checkout's
  ``.gitattributes`` files with git's own pattern rules);
- it lies below ``skills/<name>/`` for a name in ``.github/protected-skills.txt``.
  A missing or unreadable list protects every skill, as the PR risk policy
  does.

Standard library only.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

from pr_context import PROTECTED_SKILLS_PATH
from pr_risk_skills import parse_protected_skills


class TaskPathsError(Exception):
    """git failed; the message names the command, never file text."""


def is_never_editable(
    path: str, vendored: frozenset[str], protected_skills: frozenset[str]
) -> bool:
    """Whether ``path`` is a dot-path, vendored, or inside a protected skill."""
    parts = path.split("/")
    if any(part.startswith(".") for part in parts):
        return True
    if path in vendored:
        return True
    return len(parts) > 2 and parts[0] == "skills" and parts[1] in protected_skills


def vendored_paths(root: Path, paths: Sequence[str]) -> frozenset[str]:
    """The paths git marks linguist-vendored in the checkout at ``root``."""
    if not paths:
        return frozenset()
    try:
        done = subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell.
            ["git", "-C", str(root), "check-attr", "-z", "--stdin", "linguist-vendored"],  # noqa: S607
            input="\0".join(paths) + "\0",
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise TaskPathsError(f"cannot run git: {type(exc).__name__}") from exc
    if done.returncode != 0:
        raise TaskPathsError(f"git check-attr failed: {done.stderr.strip()}")
    fields = done.stdout.split("\0")
    return frozenset(
        fields[i]
        for i in range(0, len(fields) - 2, 3)
        if fields[i + 2] not in ("unspecified", "unset", "false")
    )


def protected_skills(root: Path, paths: Sequence[str]) -> frozenset[str]:
    """The protected skill names; every skill among ``paths`` when the list is unreadable."""
    try:
        text = (root / PROTECTED_SKILLS_PATH).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = None
    names = parse_protected_skills(text)
    if names is not None:
        return names
    return frozenset(
        p.split("/")[1] for p in paths if p.startswith("skills/") and p.count("/") >= 2
    )


def never_editable(root: Path, paths: Sequence[str]) -> frozenset[str]:
    """The ``paths`` no task may edit in the checkout at ``root``."""
    vendored = vendored_paths(root, paths)
    protected = protected_skills(root, paths)
    return frozenset(path for path in paths if is_never_editable(path, vendored, protected))
