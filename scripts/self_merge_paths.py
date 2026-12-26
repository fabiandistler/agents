"""Which changed files may be merged without the maintainer's click (ADR-0044).

A repository lists them in ``.github/self-merge-paths.txt``, read at the base commit, so a pull
request cannot free itself. A line is one ``fnmatch`` pattern for the whole path, or with ``!``
one that holds, in any order. Some files wait whatever the list says (``_waits_by_rule``,
``_waits_as_a_whole``).
"""

from __future__ import annotations

import re
from fnmatch import fnmatchcase

import pr_risk
import pr_risk_skills
from pr_diff import diff_sections

HOLD = "!"
_COMMENT = re.compile(r"(?:^|\s)#.*")
# A plugin ships a skill below this prefix, at any depth; the rules for the skill count there too.
_PLUGIN = re.compile(r"^plugins/.+?/(?=skills/)", re.DOTALL)
_SKILL_DIRECTORY = re.compile(rf"^skills/({pr_risk_skills.SKILL_NAME.pattern})/")
# A line of a file starts with its kind in a diff, so this mode can only stand in a header.
_SYMBOLIC_LINK = re.compile(r"^(?:new file mode|index \S+) 120000$", re.MULTILINE)
# Claude Code runs both forms in a skill's text while it loads the skill.
_NEW_COMMAND = re.compile(r"^\+.*(?:!`|```!)", re.MULTILINE)


def patterns(listed: str | None) -> list[str]:
    """The lines of a list without comments and blank ones; a line that holds keeps its ``!``."""
    lines = (_COMMENT.sub("", line).strip() for line in (listed or "").split("\n"))
    return [line for line in lines if line]


def frees(listed: str | None, path: str) -> bool:
    """Whether a line of the list matches ``path`` and none with ``!`` does."""
    hits = [line for line in patterns(listed) if fnmatchcase(path, line.removeprefix(HOLD).strip())]
    return bool(hits) and not any(line.startswith(HOLD) for line in hits)


def may_merge_itself(context: dict) -> bool:
    """Whether every changed file is free; an empty file list says nothing, so it is not."""
    return bool(context["files"]) and not held_files(context)


def held_files(context: dict) -> list[str]:
    """The changed files that are not free; a renamed one never is, so its new name is enough."""
    listed = context.get("self_merge_paths_file")
    protected = pr_risk_skills.parse_protected_skills(context["protected_skills_file"])
    base, sections = context["base_files"], diff_sections(context["diff"])
    all_wait = _waits_as_a_whole(context)
    return [
        entry["path"]
        for entry in context["files"]
        if all_wait
        or not frees(listed, entry["path"])
        or _waits_by_rule(entry, protected, base, sections)
    ]


def _waits_as_a_whole(context: dict) -> bool:
    """Whether the diff holds what no path shows: a symbolic link, or a new command in a skill.

    A diff that was cut or is missing could hide either, so it waits too.
    """
    if context["diff_status"] != "complete":
        return True
    paths = (_PLUGIN.sub("", entry["path"]) for entry in context["files"])
    if any(path.startswith("skills/") for path in paths) and _NEW_COMMAND.search(context["diff"]):
        return True
    return _SYMBOLIC_LINK.search(context["diff"]) is not None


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
