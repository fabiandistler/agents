#!/usr/bin/env python3
"""Fail when a branch adds a design smell nobody accepted.

Run from the repo root (check_all.sh does):
    python3 scripts/check_new_smells.py

The same detector as the Stop hook (`new_smells`): complexity, function length,
parameter count and swallowed exceptions in the Python files this branch changed
since it forked from the default branch, minus what `.habit-hooks/accepted-
findings.json` accepts. Each finding is named by rule, file, line and function,
never by file contents.

An accepted entry that no longer matches a finding fails too, so the file
shrinks when the design is fixed. That comparison looks at the working tree,
not at the fork-point-filtered findings: an accepted smell that was merged is
filtered out of the branch's new findings by design and would look stale.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import accepted_findings
import new_smells
from accepted_findings import AcceptedEntry, AcceptedFindingsError
from new_smells import DetectionError, Finding, NoForkPoint

EXIT_PASS = 0
EXIT_FAIL = 1  # a new smell or a stale accepted entry
EXIT_BROKEN = 2  # usage, a missing tool, or an unreadable accepted-findings file
EXIT_SKIP = 3  # no default branch to compare with, as in a depth-1 checkout

REPO_ROOT = Path(__file__).resolve().parent.parent
USAGE = """usage: check_new_smells.py [--root DIR] [--help]

Fail when the branch added a design smell (rules C901, PLR0913, PLR0915, BLE001)
that .habit-hooks/accepted-findings.json does not accept, or when an accepted
entry matches no finding in the working tree any more.

  --root DIR  repository to check (default: this script's repo)
  --help      show this message

examples:
  python3 scripts/check_new_smells.py
  python3 scripts/check_new_smells.py --root /path/to/checkout

exit: 0 no new smell | 1 new smell or stale accepted entry | 2 usage error, ruff
      missing, or unusable input | 3 skipped: no default branch to compare with
"""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        sys.stdout.write(USAGE)
        return EXIT_PASS
    if not args:
        root = REPO_ROOT
    elif args[0] == "--root" and len(args) == 2:
        root = Path(args[1]).resolve()
    else:
        sys.stderr.write(f"unknown argument: {' '.join(args)}\n{USAGE}")
        return EXIT_BROKEN
    if shutil.which("ruff") is None:
        sys.stderr.write(
            "new-smells: ruff is not on PATH; the pinned version is in "
            "scripts/check_all.requirements.txt\n"
        )
        return EXIT_BROKEN
    try:
        changes = new_smells.python_changes(root)
        entries = accepted_findings.load(root)
        added = accepted_findings.drop_covered(entries, new_smells.new_findings(root, changes))
        stale = _stale_entries(root, entries)
    except NoForkPoint as error:
        sys.stderr.write(f"new-smells: skipped: {error}\n")
        return EXIT_SKIP
    except (DetectionError, AcceptedFindingsError) as error:
        sys.stderr.write(f"new-smells: {error}\n")
        return EXIT_BROKEN
    if added or stale:
        sys.stderr.write(_report(added, stale))
        return EXIT_FAIL
    sys.stdout.write(
        f"new-smells: ok ({len(changes.path_at_base)} changed Python files, "
        f"{len(entries)} accepted entries)\n"
    )
    return EXIT_PASS


def _stale_entries(root: Path, entries: list[AcceptedEntry]) -> list[AcceptedEntry]:
    present = {
        (finding.rule, finding.file, finding.function)
        for finding in new_smells.current_findings(root, {entry.file for entry in entries})
    }
    return [entry for entry in entries if entry.identity not in present]


def _report(added: list[Finding], stale: list[AcceptedEntry]) -> str:
    lines = []
    for finding in added:
        lines.append(
            f"new-smells: {finding.rule} {finding.file}:{finding.line} in "
            f"{finding.function}: {finding.message}"
        )
    for entry in stale:
        lines.append(
            f"new-smells: stale accepted entry {entry.number} "
            f"({entry.rule} {entry.file} {entry.function}): no finding in the working tree "
            "matches it"
        )
    if added:
        lines.append(
            "Fix the design each finding names. Only a smell a spec mandates may be "
            f"accepted, with a reason, in {accepted_findings.ACCEPTED_FINDINGS}."
        )
    if stale:
        lines.append(f"Remove each stale entry from {accepted_findings.ACCEPTED_FINDINGS}.")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
