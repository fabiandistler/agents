#!/usr/bin/env python3
"""Fail a Retro or Consolidation pull request whose diff leaves its allowlist.

Run from a checkout of the pull request's head, with its base commit fetched:
    python3 scripts/check_task_allowlist.py --branch agent/retro-12 \\
        --base BASE_SHA --editable editable-paths.txt

Retro (docs/agents/retro.md) and Consolidation may edit only the paths their
caller lists in ``editable_paths``. The prompt states that limit; this check
enforces it on the diff. It checks a pull request only when its head branch
starts with ``agent/retro-`` or ``agent/consolidation-``; every other branch
passes unchecked.

A changed path passes when the list names it: the exact path, a directory
entry with a trailing ``/`` (every file below it), or an entry with ``*``
matched by fnmatch, where ``*`` also crosses ``/`` (``skills/*.md`` is every
skill's Markdown). Whatever the list says, a path never passes when:

- one of its components starts with ``.`` (``.github/``, ``.claude/``,
  ``.git/``, ``.gitattributes``, ``..``);
- ``.gitattributes`` marks it ``linguist-vendored``;
- it lies below ``skills/<name>/`` for a name in ``.github/protected-skills.txt``
  (an unreadable list protects every skill, as the PR risk policy does).

Changed paths come from ``git diff --no-renames BASE...HEAD``, so a rename
counts as its old and its new path. The vendored marks and the protected list
are read from the checkout; a pull request that changes either file fails on
the dot-path rule anyway. Stdlib-only, like the other scripts/check_*.py gates.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable
from fnmatch import fnmatchcase
from pathlib import Path

from pr_context import PROTECTED_SKILLS_PATH
from pr_risk_skills import parse_protected_skills

TASK_PREFIXES = ("agent/retro-", "agent/consolidation-")

USAGE = """usage: check_task_allowlist.py --branch REF --base REV --editable FILE [--root DIR]

Fail when a pull request on an agent/retro-* or agent/consolidation-* branch
changes a path outside its editable-path list, a dot-path, a vendored file or
a protected skill. Other branches pass unchecked.

  --branch REF     the pull request's head branch name
  --base REV       the pull request's base commit; the diff is REV...HEAD
  --editable FILE  the caller's editable paths, one per line (a trailing /
                   names a directory, * matches across /)
  --root DIR       the checkout to diff (default: the current directory)
  --help           show this message

exit: 0 within the list or not checked | 1 a path outside the list
      | 2 usage error | 3 git or the list file failed

examples:
  check_task_allowlist.py --branch agent/retro-12 --base "$BASE_SHA" \\
      --editable editable-paths.txt
  check_task_allowlist.py --branch agent/consolidation-2026-12-07 \\
      --base origin/main --editable paths.txt --root ../caller
"""


def _allowed(path: str, editable: Iterable[str]) -> bool:
    return any(
        path == entry
        or (entry.endswith("/") and path.startswith(entry))
        or ("*" in entry and fnmatchcase(path, entry))
        for entry in editable
    )


def _never_editable(path: str, vendored: frozenset[str], protected_skills: frozenset[str]) -> bool:
    parts = path.split("/")
    if any(part.startswith(".") for part in parts):
        return True
    if path in vendored:
        return True
    return len(parts) > 2 and parts[0] == "skills" and parts[1] in protected_skills


def allowlist_violations(
    branch: str,
    changed: Iterable[str],
    editable: Iterable[str],
    *,
    vendored: frozenset[str],
    protected_skills: frozenset[str],
) -> list[str] | None:
    """The changed paths a task branch may not touch; None for a branch this check skips."""
    if not branch.startswith(TASK_PREFIXES):
        return None
    editable = tuple(editable)
    return [
        path
        for path in changed
        if _never_editable(path, vendored, protected_skills) or not _allowed(path, editable)
    ]


class CheckError(Exception):
    """git or an input file failed; the message names the cause."""


def _git(root: Path, *args: str, stdin: str | None = None) -> str:
    try:
        done = subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell.
            ["git", "-C", str(root), *args],  # noqa: S607 -- Git resolves from PATH.
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise CheckError(f"cannot run git: {type(exc).__name__}") from exc
    if done.returncode != 0:
        raise CheckError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def changed_paths(root: Path, base: str) -> list[str]:
    """Every path the diff from the merge base to HEAD adds, changes or removes."""
    out = _git(root, "diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD", "--")
    return [path for path in out.split("\0") if path]


def vendored_paths(root: Path, paths: list[str]) -> frozenset[str]:
    """The paths .gitattributes marks linguist-vendored."""
    if not paths:
        return frozenset()
    fields = _git(
        root, "check-attr", "-z", "--stdin", "linguist-vendored", stdin="\0".join(paths) + "\0"
    )
    fields = fields.split("\0")
    return frozenset(
        fields[i]
        for i in range(0, len(fields) - 2, 3)
        if fields[i + 2] not in ("unspecified", "unset", "false")
    )


def protected_skills(root: Path, paths: list[str]) -> frozenset[str]:
    """The protected skill names; every changed skill when the list is unreadable."""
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


def read_editable(file: Path) -> list[str]:
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise CheckError(f"cannot read {file}: {type(exc).__name__}") from exc
    return [line.strip() for line in lines if line.strip()]


def check(root: Path, branch: str, base: str, editable_file: Path) -> int:
    """Run the check; write the outcome and return the exit code."""
    if not branch.startswith(TASK_PREFIXES):
        sys.stdout.write(f"{branch} is no Retro or Consolidation branch: not checked\n")
        return 0
    try:
        editable = read_editable(editable_file)
        if not editable:
            raise CheckError(f"{editable_file} names no path")
        changed = changed_paths(root, base)
        found = allowlist_violations(
            branch,
            changed,
            editable,
            vendored=vendored_paths(root, changed),
            protected_skills=protected_skills(root, changed),
        )
    except CheckError as exc:
        sys.stderr.write(f"{exc}\n")
        return 3
    if found:
        sys.stderr.write(
            f"{branch} changes paths outside its allowlist (editable paths, never a "
            "dot-path, vendored file or protected skill):\n"
            + "".join(f"  {path}\n" for path in found)
            + "Revert them; put a change wanted there into the PR body as proposed text.\n"
        )
        return 1
    sys.stdout.write(f"{branch}: {len(changed)} changed paths, all within the allowlist\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        sys.stdout.write(USAGE)
        return 0
    options = {"--root": "."}
    it = iter(args)
    for flag in it:
        value = next(it, None)
        if flag not in ("--branch", "--base", "--editable", "--root") or value is None:
            sys.stderr.write(f"unknown argument: {' '.join(args)}\n{USAGE}")
            return 2
        options[flag] = value
    missing = [flag for flag in ("--branch", "--base", "--editable") if flag not in options]
    if missing:
        sys.stderr.write(f"missing {', '.join(missing)}\n{USAGE}")
        return 2
    return check(
        Path(options["--root"]), options["--branch"], options["--base"], Path(options["--editable"])
    )


if __name__ == "__main__":
    sys.exit(main())
