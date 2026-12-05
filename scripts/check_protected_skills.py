#!/usr/bin/env python3
"""Keep the protected-skills list readable and true to the skill directories.

Run from repo root:
    python3 scripts/check_protected_skills.py    # exit 1 when the list is wrong

The PR risk policy lets a small edit to a skill's Markdown count as low risk
unless `.github/protected-skills.txt` names the skill (ADR-0025). The policy
reads the list from the base commit and treats an unreadable list as "every
skill protected", but a misspelt name parses and silently unprotects the skill
it meant. This gate fails when the list does not parse, or when a name has no
`skills/<name>/SKILL.md`. It names the list's entries, never file contents.
Stdlib-only, matching the other scripts/check_*.py gates.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pr_context import PROTECTED_SKILLS_PATH
from pr_risk_skills import parse_protected_skills

REPO_ROOT = Path(__file__).resolve().parent.parent

USAGE = f"""usage: check_protected_skills.py [--root DIR] [--help]

Fail when {PROTECTED_SKILLS_PATH} does not parse (one skill name per line,
# comments, at least one name), or names a skill without skills/<name>/SKILL.md.

  --root DIR  repository root to check (default: this script's repo)
  --help      show this message

examples:
  python3 scripts/check_protected_skills.py
  python3 scripts/check_protected_skills.py --root /path/to/checkout

exit: 0 list ok | 1 list unparsable or names a missing skill | 2 usage error
      | 3 the list file cannot be read
"""


def missing_skills(root: Path, names: frozenset[str]) -> list[str]:
    """The listed names that have no ``skills/<name>/SKILL.md`` under ``root``."""
    return sorted(name for name in names if not (root / "skills" / name / "SKILL.md").is_file())


def check(root: Path) -> int:
    """Check the list under ``root``; write the outcome and return the exit code."""
    try:
        text = (root / PROTECTED_SKILLS_PATH).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write(f"cannot read {PROTECTED_SKILLS_PATH}: {type(exc).__name__}\n")
        return 3
    names = parse_protected_skills(text)
    if names is None:
        sys.stderr.write(
            f"{PROTECTED_SKILLS_PATH} does not parse: write one skill name per line "
            "(lowercase letters, digits, hyphens), # for comments, at least one name\n"
        )
        return 1
    missing = missing_skills(root, names)
    if missing:
        sys.stderr.write(
            f"{PROTECTED_SKILLS_PATH} names skills without skills/<name>/SKILL.md: "
            f"{', '.join(missing)}\nFix the spelling or remove the entry; a wrong name "
            "leaves the skill it meant unprotected.\n"
        )
        return 1
    sys.stdout.write(f"protected skills ok ({len(names)} listed)\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        sys.stdout.write(USAGE)
        return 0
    if not args:
        return check(REPO_ROOT)
    if args[0] == "--root" and len(args) == 2:
        return check(Path(args[1]).resolve())
    sys.stderr.write(f"unknown argument: {' '.join(args)}\n{USAGE}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
