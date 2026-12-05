#!/usr/bin/env python3
"""Verify the hand-maintained skill catalogue table and command list stay in sync.

Run from repo root:
    python3 scripts/check_docs.py    # exit 1 on any drift

The "when to use" catalogue is written by hand in README.md
(`## Skill catalogue`), rows like `| `skills/<name>/` | … |`. AGENTS.md
only points there and to `skills.json` (#924).

The rows are intentionally phrased differently from the auto-generated
`skills.json` summaries, so this guard does not touch the prose. It only
checks that the table covers exactly the current skill set, each skill under
the section of its category — catching the common mistake of adding,
renaming, or removing a skill and forgetting the table.

The command list in docs/usage.md (`## Command skills`), lines like
`- `/<category>:<name>``, gets the same check both ways: every command skill
has a line, and every line names a command skill.

The current skill set and each skill's category come from `skills.json` via
`catalogue.py`, not from crawling `skills/`, so a stale manifest makes this
check answer from stale metadata. Run `python3 scripts/build_manifest.py`
first; CI gates it with `build_manifest.py --check` before this check runs.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from catalogue import SkillEntry, load_catalogue

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"
USAGE = REPO_ROOT / "docs" / "usage.md"

README_ROW = re.compile(r"^\| `skills/([a-z0-9-]+)/` \| (.*) \|$")
# Category sections look like: ### Architecture & design (`architecture`)
SECTION_HEADING = re.compile(r"^### .+ \(`([a-z0-9-]+)`\)$")
# Command list lines look like: - `/workflow:release-pr`
COMMAND_LINE = re.compile(r"^- `(/[a-z0-9-]+:[a-z0-9-]+)`$")


def parse_table(path: Path, pattern: re.Pattern[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Return (skill -> description, skill -> category of enclosing section)."""
    rows: dict[str, str] = {}
    sections: dict[str, str] = {}
    current = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        h = SECTION_HEADING.match(line)
        if h:
            current = h.group(1)
            continue
        m = pattern.match(line)
        if m:
            rows[m.group(1)] = m.group(2).strip()
            sections[m.group(1)] = current
    return rows, sections


def report(label: str, skills: set[str], rows: dict[str, str]) -> list[str]:
    errors = []
    listed = set(rows)
    missing = skills - listed
    unknown = listed - skills
    if missing:
        errors.append(f"{label}: missing rows for: {', '.join(sorted(missing))}")
    if unknown:
        errors.append(f"{label}: rows for unknown skills: {', '.join(sorted(unknown))}")
    return errors


def command_list_errors(catalogued: list[SkillEntry]) -> list[str]:
    """Compare the Claude command names in docs/usage.md with the command skills."""
    commands = {f"/{entry.category}:{entry.name}" for entry in catalogued if entry.is_command}
    listed = {
        match[1]
        for line in USAGE.read_text(encoding="utf-8").splitlines()
        if (match := COMMAND_LINE.match(line))
    }
    errors = []
    if missing := commands - listed:
        errors.append(f"docs/usage.md: missing command lines for: {', '.join(sorted(missing))}")
    if unknown := listed - commands:
        errors.append(
            "docs/usage.md: lines for skills that are not commands: " + ", ".join(sorted(unknown))
        )
    return errors


def main() -> int:
    # Router skills (activation: router) are per-category infrastructure, not a
    # distinct capability, so they carry no "when to use" catalogue row; their
    # members are listed individually as usual.
    catalogued = [entry for entry in load_catalogue() if not entry.is_router]
    skills = {entry.name for entry in catalogued}
    categories = {entry.name: entry.category for entry in catalogued}
    readme, readme_sections = parse_table(README, README_ROW)

    errors = report("README.md", skills, readme)
    for name, section in sorted(readme_sections.items()):
        want = categories.get(name)
        if want is not None and section != want:
            errors.append(
                f"README.md: {name} listed under section `{section or '(none)'}` "
                f"but its SKILL.md says category: {want}"
            )
    errors += command_list_errors(catalogued)

    if errors:
        sys.stderr.write("catalogue drift detected:\n")
        for e in errors:
            sys.stderr.write(f"  - {e}\n")
        sys.stderr.write(
            "\nUpdate the table in README.md (## Skill catalogue) so it lists "
            "every skill under the section of its category, and the list in "
            "docs/usage.md (## Command skills) so it names every command skill.\n"
        )
        return 1

    print(f"catalogue in sync ({len(skills)} skills)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
