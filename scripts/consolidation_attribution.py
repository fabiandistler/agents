"""Which instruction file a Consolidation signal counts for, without a model.

The spec's rules (#1201, "Attributing signals"), in order:

1. A signal whose text names an instruction file by path, or a skill by its
   directory (`skills/<name>/`) or as "the `<name>` skill", counts for each
   named file that is a candidate. A named instruction file that is no
   candidate (a protected skill; in the context file, any file but the
   selected one) places the signal nowhere: it does not fall through to rule 2.
2. Otherwise the task that produced it decides (``by_task``), limited to the
   candidates.
3. Otherwise ``[None]``: context only, never counted.

Standard library only.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

REVIEW_PROMPT = "scripts/pr_review_prompt.md"
TRIAGE_PROMPT = "scripts/issue_triage_prompt.md"
# What the implementer follows: AGENTS.md (CLAUDE.md imports it) and its runbook.
IMPLEMENTER_FILES = ("AGENTS.md", "docs/agents/implementer-queue.md")

_EDGE_BEFORE = r"(?<![\w./-])"
_EDGE_AFTER = r"(?![\w/-])"
# The editable shapes of spec #1201: a named file of these shapes is a citation
# even when the file is no candidate here.
_INSTRUCTION_PATH = re.compile(
    _EDGE_BEFORE
    + r"(?:AGENTS\.md|CLAUDE\.md|docs/agents/[\w./-]+\.md|scripts/[\w-]+_prompt\.md"
    + r"|skills/[\w.-]+/)"
)


def _skill_patterns(name: str) -> tuple[re.Pattern[str], ...]:
    word = re.escape(name)
    return (
        re.compile(rf"{_EDGE_BEFORE}skills/{word}(?:/|{_EDGE_AFTER})"),
        re.compile(rf"(?i)\bthe `?{word}`? skill\b"),
    )


def _skill_name(file: str) -> str | None:
    parts = file.split("/")
    return parts[1] if len(parts) > 2 and parts[0] == "skills" and parts[-1] == "SKILL.md" else None


def _first_position(text: str, file: str) -> int | None:
    patterns = [re.compile(_EDGE_BEFORE + re.escape(file) + _EDGE_AFTER)]
    name = _skill_name(file)
    if name is not None:
        patterns.extend(_skill_patterns(name))
    found = [match.start() for pattern in patterns if (match := pattern.search(text))]
    return min(found) if found else None


def attribute(
    text: str, candidates: Sequence[str], by_task: Sequence[str] = ()
) -> list[str | None]:
    """The candidates ``text`` counts for, in citation order; ``[None]`` when none."""
    positions = {file: _first_position(text, file) for file in candidates}
    cited = sorted((at, file) for file, at in positions.items() if at is not None)
    if cited:
        return [file for _, file in cited]
    if _INSTRUCTION_PATH.search(text):
        return [None]
    placed = [file for file in by_task if file in candidates]
    return list(placed) or [None]
