"""The protected-skills list of the small-skill-edit rule (ADR-0025).

``.github/protected-skills.txt`` names the skills whose small edits stay
medium. ``parse_protected_skills`` reads it, for the gate
``scripts/check_protected_skills.py`` and for the risk policy; an unreadable
list protects every skill.
"""

from __future__ import annotations

import re

# A skill directory name, as the protected-skills list must spell it.
SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def parse_protected_skills(text: object) -> frozenset[str] | None:
    """The skill names a protected-skills list holds; None when it is unreadable.

    One name per line; ``#`` starts a comment and blank lines are skipped. A
    line that is not one skill name, or a list without any name, is unreadable.
    """
    if not isinstance(text, str):
        return None
    names = set()
    for line in text.split("\n"):
        name = line.split("#", 1)[0].strip()
        if not name:
            continue
        if not SKILL_NAME.fullmatch(name):
            return None
        names.add(name)
    return frozenset(names) or None
