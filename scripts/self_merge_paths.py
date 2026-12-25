"""Which changed files may be merged without the maintainer's click (ADR-0044).

A repository lists them in ``.github/self-merge-paths.txt``, read at the base commit, so a pull
request cannot free itself. A line is one ``fnmatch`` pattern for the whole path (``*`` also
matches ``/``); ``!`` in front holds what it matches; ``#`` at the start or after a space begins
a comment. A file is free when a line frees it and none holds it, in any order. So a new path
waits, and without a list every file does. Some wait whatever the list says (``_waits_by_rule``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatchcase

import pr_risk
import pr_risk_skills
from pr_diff import diff_sections

HOLD = "!"
_COMMENT = re.compile(r"(?:^|\s)#.*")
# A plugin ships a skill below this prefix; the rules for the skill count there too.
_PLUGIN = re.compile(r"^plugins/[^/]+/(?=skills/)")
_SKILL_DIRECTORY = re.compile(rf"^skills/({pr_risk_skills.SKILL_NAME.pattern})/")


@dataclass(frozen=True)
class HeldFiles:
    """The changed files that wait for a click, for one reason: the first path and how many."""

    first: str
    count: int
    on_list: bool  # whether the list frees them, and only a rule in the code holds them


def patterns(listed: str | None) -> list[str]:
    """The lines of a list without comments and blank ones; a line that holds keeps its ``!``."""
    lines = (_COMMENT.sub("", line).strip() for line in (listed or "").split("\n"))
    return [line for line in lines if line]


def frees(listed: str | None, path: str) -> bool:
    """Whether the list ``listed`` frees ``path``."""
    hits = [line for line in patterns(listed) if fnmatchcase(path, line.removeprefix(HOLD).strip())]
    return bool(hits) and not any(line.startswith(HOLD) for line in hits)


def may_merge_itself(context: dict) -> bool:
    """Whether every changed file is free; an empty file list says nothing, so it is not."""
    return bool(context["files"]) and held_files(context) is None


def held_files(context: dict) -> HeldFiles | None:
    """The changed files off the list; without any, those that a rule holds; else None."""
    files, listed = context["files"], context.get("self_merge_paths_file")
    off_list = [name for entry in files if (name := _name_off_list(entry, listed))]
    protected = pr_risk_skills.parse_protected_skills(context["protected_skills_file"])
    base, sections = context["base_files"], diff_sections(context["diff"])
    by_rule = [e["path"] for e in files if _waits_by_rule(e, protected, base, sections)]
    held = off_list or by_rule
    return HeldFiles(held[0], len(held), on_list=not off_list) if held else None


def _name_off_list(entry: dict, listed: str | None) -> str | None:
    """The name of a changed file that the list does not free; a rename counts with both."""
    names = (entry["path"], entry["renamed_from"])
    return next((name for name in names if name is not None and not frees(listed, name)), None)


def _waits_by_rule(
    entry: dict,
    protected: frozenset[str] | None,
    base_files: dict[str, str],
    sections: dict[str, list[str] | None],
) -> bool:
    """Whether a changed file waits whatever the list says.

    The workflows and both policy lists do, a removed, renamed or binary file, and a SKILL.md
    whose frontmatter may change. So does a file in ``skills/`` that lies in a skill's
    ``scripts/`` or in no unprotected skill (ADR-0025, ADR-0038).
    """
    path = _PLUGIN.sub("", entry["path"])
    if path.startswith(".github/") or pr_risk.entry_escalations(entry):
        return True
    if pr_risk_skills.frontmatter_blocker(entry, base_files, sections) is not None:
        return True
    if not path.startswith("skills/"):
        return False
    skill = _SKILL_DIRECTORY.match(path)
    if protected is None or skill is None or skill[1] in protected:
        return True
    return pr_risk_skills.SKILL_SCRIPT.match(path) is not None
