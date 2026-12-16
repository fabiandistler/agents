"""Small edits to unprotected skills, the risk policy's one lowering rule (ADR-0025).

``pr_risk.py`` rates every file under ``skills/`` medium and picks the
candidates: the Markdown files of a skill outside ``scripts/``, with no
component that starts with a dot and no agent instruction file name other than
``SKILL.md``. This module decides which candidates count as low instead, and
says why the others do not. A candidate is low when every condition holds:

- the protected-skills list at the base commit parses and does not name its
  skill; an unreadable list protects every skill;
- the whole pull request changes at most ``SMALL_EDIT_LINES`` lines;
- the diff is complete, and a ``SKILL.md`` keeps its frontmatter line for line.

Every doubt keeps the file medium. The context must already pass
``pr_context.check_context``.
"""

from __future__ import annotations

import codecs
import re

SMALL_EDIT_LINES = 20
NOTE_PREFIX = "small-skill-edit: not applied, "

# A skill directory name, as the protected-skills list must spell it.
SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SKILL_FILE = re.compile(r"(?:^|/)SKILL\.md$")
# A file in a scripts/ directory of a skill, at any depth, so a router member's
# too: it runs on users' machines, so neither a small edit nor the auto-merge
# medium tier (ADR-0038) covers it. pr_risk.SKILL_MARKDOWN excludes the same
# directories through SKILL_SCRIPT_DIR, so the two cannot drift apart.
SKILL_SCRIPT_DIR = r"(?:[^/]+/)*scripts/"
SKILL_SCRIPT = re.compile(rf"^skills/{SKILL_NAME.pattern}/{SKILL_SCRIPT_DIR}")

FENCE = "---"
DIFF_FILE_HEADER = "diff --git "
NEW_PATH_HEADER = "+++ "
HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# One line of a hunk: its kind (" ", "-" or "+"), its old line number and its
# text. An added line carries the number of the old line it is inserted before.
HunkLine = tuple[str, int, str]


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


def small_skill_edits(
    context: dict, candidates: list[tuple[dict, str]], changed_lines: int
) -> tuple[frozenset[str], list[str]]:
    """The paths whose edit is low, and why the other candidates are not.

    ``candidates`` pairs each candidate file entry with its skill's name.
    """
    if not candidates:
        return frozenset(), []
    protected = parse_protected_skills(context["protected_skills_file"])
    if protected is None:
        return frozenset(), [NOTE_PREFIX + "the protected-skills list is unreadable"]
    blocker = _pull_request_blocker(context, changed_lines)
    if blocker is not None:
        return frozenset(), [NOTE_PREFIX + blocker]
    sections = diff_sections(context["diff"])
    low: set[str] = set()
    notes: dict[str, None] = {}
    for entry, skill in candidates:
        blocker = (
            f"skill {skill} is protected"
            if skill in protected
            else _frontmatter_blocker(entry, context["base_files"], sections)
        )
        if blocker is None:
            low.add(entry["path"])
        else:
            notes[NOTE_PREFIX + blocker] = None
    return frozenset(low), list(notes)


def _pull_request_blocker(context: dict, changed_lines: int) -> str | None:
    """Why no skill file of this pull request may be low; None when one may."""
    if changed_lines > SMALL_EDIT_LINES:
        return f"{changed_lines} changed lines > {SMALL_EDIT_LINES}"
    if context["diff_status"] != "complete":
        return "the diff is not complete"
    return None


def _frontmatter_blocker(
    entry: dict, base_files: dict[str, str], sections: dict[str, list[str] | None]
) -> str | None:
    """Why a candidate may change a SKILL.md frontmatter; None when it cannot."""
    path = entry["path"]
    if SKILL_FILE.search(path) and not frontmatter_kept(
        entry, base_files.get(path), sections.get(path)
    ):
        return f"frontmatter may change in {path}"
    return None


def frontmatter_kept(entry: dict, base: str | None, section: list[str] | None) -> bool:
    """Whether a modified SKILL.md provably keeps its frontmatter.

    ``base`` is the file at the base commit, ``section`` its hunk lines from the
    diff. Each context and removed line must match the base and the line counts
    the file entry's, so a diff against another base is no proof.
    """
    if entry["status"] != "modified" or base is None or section is None:
        return False
    end = frontmatter_end(base)
    lines = hunk_lines(section)
    if end is None or lines is None:
        return False
    base_lines = base.split("\n")
    for kind, old_line, text in lines:
        if kind != " " and old_line <= end:
            return False
        if kind != "+" and (old_line > len(base_lines) or base_lines[old_line - 1] != text):
            return False
    added = sum(kind == "+" for kind, _, _ in lines)
    removed = sum(kind == "-" for kind, _, _ in lines)
    return (added, removed) == (entry["additions"], entry["deletions"])


def frontmatter_end(text: str) -> int | None:
    """The line number of the fence that closes a leading frontmatter, or None.

    Only a bare ``---`` on line 3 or later counts as a fence, so a file
    another parser reads differently ends its frontmatter here no earlier than
    there: ``skill_frontmatter`` closes at the first line from line 3 on that
    starts with ``---``.
    """
    lines = text.split("\n")
    if lines[0] != FENCE:
        return None
    for number, line in enumerate(lines[2:], start=3):
        if line == FENCE:
            return number
    return None


def diff_sections(diff: str) -> dict[str, list[str] | None]:
    """Each file's lines from its first hunk header on, by its new path.

    A path the diff shows twice maps to None, since neither section can be
    trusted.
    """
    sections: dict[str, list[str] | None] = {}
    current: list[str] | None = None
    in_header = False
    for line in diff.split("\n"):
        if line.startswith(DIFF_FILE_HEADER):
            current, in_header = None, True
            continue
        if in_header and line.startswith("@@ "):
            in_header = False
        if in_header and line.startswith(NEW_PATH_HEADER):
            path = _new_path(line[len(NEW_PATH_HEADER) :])
            if path is None:
                continue
            current = None if path in sections else []
            sections[path] = current
        elif not in_header and current is not None:
            current.append(line)
    return sections


def hunk_lines(section: list[str]) -> list[HunkLine] | None:
    """The lines of every hunk in one file's section; None when a hunk does not parse."""
    hunks = _hunks(section)
    return None if hunks is None else [line for _, hunk in hunks for line in hunk]


def head_lines(section: list[str]) -> set[int]:
    """The head line numbers GitHub can anchor in a complete file section."""
    hunks = _hunks(section)
    return {
        start + offset
        for start, hunk in hunks or []
        for offset, _ in enumerate(line for line in hunk if line[0] != "-")
    }


def _new_path(header: str) -> str | None:
    # Git quotes tabs, double quotes and non-ASCII bytes using C-style escapes.
    header = header.split("\t", 1)[0]
    if header.startswith('"') and header.endswith('"'):
        try:
            header = codecs.escape_decode(header[1:-1].encode())[0].decode()
        except ValueError:
            return None
    return header[2:] if header.startswith("b/") else None


def _hunks(section: list[str]) -> list[tuple[int, list[HunkLine]]] | None:
    hunks: list[tuple[int, list[HunkLine]]] = []
    index = 0
    while index < len(section):
        line = section[index]
        index += 1
        header = HUNK_HEADER.match(line)
        if header is None:
            # Between hunks only the end of the diff and a no-newline marker.
            if line and not line.startswith("\\"):
                return None
            continue
        body = _hunk_body(section, index, header)
        if body is None:
            return None
        index, parsed = body
        hunks.append((int(header[3]), parsed))
    return hunks


def _hunk_body(
    section: list[str], start: int, header: re.Match[str]
) -> tuple[int, list[HunkLine]] | None:
    """The index after one hunk and its parsed lines; None when the counts do not add up."""
    old_start = int(header[1])
    old_left = int(header[2] or "1")
    new_left = int(header[4] or "1")
    # An empty old range names the line after which the new lines go.
    old_line = old_start if old_left else old_start + 1
    parsed: list[HunkLine] = []
    index = start
    while old_left > 0 or new_left > 0:
        if index >= len(section):
            return None
        kind, text = section[index][:1], section[index][1:]
        index += 1
        if kind == "\\":
            continue
        if kind not in (" ", "-", "+"):
            return None
        parsed.append((kind, old_line, text))
        if kind != "+":
            old_left -= 1
            old_line += 1
        if kind != "-":
            new_left -= 1
    if old_left < 0 or new_left < 0:
        return None
    return index, parsed
