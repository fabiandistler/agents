#!/usr/bin/env python3
"""Fail a Retro or Consolidation pull request whose diff leaves its allowlist.

Run from a checkout of the pull request's head, with its base commit fetched:
    python3 scripts/check_task_allowlist.py --branch agent/retro-12 \\
        --base BASE_SHA --retro-editable retro.txt \\
        --consolidation-editable consolidation.txt

Retro (docs/agents/retro.md) and Consolidation may edit only the paths their
caller lists in ``editable_paths``; the branch picks the task's list. The
prompt states that limit; this check enforces it on the diff. It checks a
pull request only when its head branch starts with ``agent/retro-`` or
``agent/consolidation-``; every other branch passes unchecked, and before
any argument but ``--branch`` is read. factory-task-allowlist.yml runs this
script from the pull request's base commit with the pull request's own flags,
so a flag added or renamed there fails only task branches; changing one takes
two steps (docs/factory/changing-a-task.md).

A changed path passes when the list names it: the exact path, a directory
entry with a trailing ``/`` (every file below it), or an entry with ``*``
matched by fnmatch, where ``*`` also crosses ``/`` (``skills/*.md`` is every
skill's Markdown). Whatever the list says, a path never passes when
``task_paths.py`` calls it never editable: a dot-path, a vendored file or a
protected skill (an unreadable protected list protects every skill).

A Consolidation diff also fails when its paths inside the list span more than
one instruction file or skill: a run edits one (spec #1201, story 2). Every
path below ``skills/<name>/`` counts as that skill; a rename inside
``docs/agents/`` is two files.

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
from itertools import pairwise
from pathlib import Path

from factory_handoff import CONSOLIDATION_BRANCH_PREFIX, RETRO_BRANCH_PREFIX, TASK_BRANCH_PREFIXES
from task_paths import TaskPathsError, is_never_editable, protected_skills, vendored_paths

USAGE = """usage: check_task_allowlist.py --branch REF --base REV --retro-editable FILE
                               --consolidation-editable FILE [--root DIR]

Fail when a pull request on an agent/retro-* or agent/consolidation-* branch
changes a path outside its task's editable-path list, a dot-path, a vendored
file or a protected skill. A Consolidation diff also fails when it changes
more than one instruction file or skill. Other branches pass unchecked,
whatever their other flags: only --branch is read for them.

  --branch REF                     the pull request's head branch name
  --base REV                       its base commit; the diff is REV...HEAD
  --retro-editable FILE            Retro's editable paths, one per line
  --consolidation-editable FILE    Consolidation's, in the same format
                                   (a trailing / names a directory, * matches across /)
  --root DIR                       the checkout to diff (default: .)

exit: 0 within the list or not checked | 1 a path outside the list, or a
      Consolidation diff over more than one instruction file or skill
      | 2 usage error | 3 git or the list file failed

examples:
  check_task_allowlist.py --branch agent/retro-12 --base "$BASE_SHA" \\
      --retro-editable retro.txt --consolidation-editable consolidation.txt
  check_task_allowlist.py --branch agent/consolidation-2026-12-07 --base origin/main \\
      --retro-editable r.txt --consolidation-editable c.txt --root ../caller
"""

LIST_FLAGS = {
    RETRO_BRANCH_PREFIX: "--retro-editable",
    CONSOLIDATION_BRANCH_PREFIX: "--consolidation-editable",
}


def _allowed(path: str, editable: Iterable[str]) -> bool:
    return any(
        path == entry
        or (entry.endswith("/") and path.startswith(entry))
        or ("*" in entry and fnmatchcase(path, entry))
        for entry in editable
    )


def allowlist_violations(
    changed: Iterable[str],
    editable: Iterable[str],
    *,
    vendored: frozenset[str],
    protected_skills: frozenset[str],
) -> list[str]:
    """The changed paths a task branch may not touch: outside the list, or never editable."""
    editable = tuple(editable)
    return [
        path
        for path in changed
        if is_never_editable(path, vendored, protected_skills) or not _allowed(path, editable)
    ]


def spread_violation(branch: str, within: Iterable[str]) -> list[str]:
    """The instruction files and skills a Consolidation diff touches, sorted, when more than one.

    A Consolidation run edits one instruction file or one skill (spec #1201,
    story 2). ``within`` holds the changed paths inside the allowlist; a path
    below ``skills/<name>/`` counts as that skill, any other path as itself.
    Empty for one, and for every branch but a Consolidation branch.
    """
    if not branch.startswith(CONSOLIDATION_BRANCH_PREFIX):
        return []
    units = {
        f"skills/{parts[1]}/" if parts[0] == "skills" and len(parts) > 2 else path
        for path in within
        for parts in [path.split("/")]
    }
    return sorted(units) if len(units) > 1 else []


class CheckError(Exception):
    """git or an input file failed; the message names the cause."""


def _git(root: Path, *args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell.
            ["git", "-C", str(root), *args],  # noqa: S607 -- Git resolves from PATH.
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


def read_editable(file: Path) -> list[str]:
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise CheckError(f"cannot read {file}: {type(exc).__name__}") from exc
    return [line.strip() for line in lines if line.strip()]


def _task_prefix(branch: str) -> str | None:
    return next((p for p in TASK_BRANCH_PREFIXES if branch.startswith(p)), None)


def _not_checked(branch: str) -> int:
    sys.stdout.write(f"{branch} is no Retro or Consolidation branch: not checked\n")
    return 0


def check(root: Path, branch: str, base: str, lists: dict[str, Path]) -> int:
    """Run the check against the list for the branch's task; return the exit code.

    ``lists`` maps each task branch prefix to its editable-path file.
    """
    prefix = _task_prefix(branch)
    if prefix is None:
        return _not_checked(branch)
    editable_file = lists[prefix]
    try:
        editable = read_editable(editable_file)
        if not editable:
            raise CheckError(f"{editable_file} names no path")
        changed = changed_paths(root, base)
        found = allowlist_violations(
            changed,
            editable,
            vendored=vendored_paths(root, changed),
            protected_skills=protected_skills(root, changed),
        )
    except (CheckError, TaskPathsError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 3
    if found:
        sys.stderr.write(
            f"{branch} changes paths outside its allowlist (editable paths, never a "
            "dot-path, vendored file or protected skill):\n"
            + "".join(f"  {path}\n" for path in found)
            + "Revert them; put a change wanted there into the PR body as proposed text.\n"
        )
    spread = spread_violation(branch, [path for path in changed if path not in found])
    if spread:
        sys.stderr.write(
            f"{branch} changes {len(spread)} instruction files or skills; a Consolidation "
            "run changes one instruction file or one skill:\n"
            + "".join(f"  {unit}\n" for unit in spread)
            + "Keep the selected one; put a change wanted elsewhere into the PR body.\n"
        )
    if found or spread:
        return 1
    sys.stdout.write(f"{branch}: {len(changed)} changed paths, all within the allowlist\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        sys.stdout.write(USAGE)
        return 0
    # --branch first: a branch no task owns passes before the strict parse, so
    # a flag the pull request's workflow added or renamed cannot fail it. Any
    # task branch among the values keeps the strict parse.
    branches = [value for flag, value in pairwise(args) if flag == "--branch"]
    if branches and not any(_task_prefix(branch) for branch in branches):
        return _not_checked(branches[-1])
    required = ("--branch", "--base", *LIST_FLAGS.values())
    options = {"--root": "."}
    it = iter(args)
    for flag in it:
        value = next(it, None)
        if flag not in (*required, "--root") or value is None:
            sys.stderr.write(f"unknown argument: {' '.join(args)}\n{USAGE}")
            return 2
        options[flag] = value
    missing = [flag for flag in required if flag not in options]
    if missing:
        sys.stderr.write(f"missing {', '.join(missing)}\n{USAGE}")
        return 2
    lists = {prefix: Path(options[flag]) for prefix, flag in LIST_FLAGS.items()}
    return check(Path(options["--root"]), options["--branch"], options["--base"], lists)


if __name__ == "__main__":
    sys.exit(main())
