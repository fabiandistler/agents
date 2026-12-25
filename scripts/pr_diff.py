"""Parse unified diff sections and their old and new line numbers."""

from __future__ import annotations

import re

DIFF_FILE_HEADER = "diff --git "
NEW_PATH_HEADER = "+++ b/"
HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# One line of a hunk: its kind (" ", "-" or "+"), its old line number and its
# text. An added line carries the number of the old line it is inserted before.
HunkLine = tuple[str, int, str]


def diff_sections(diff: str) -> dict[str, list[str] | None]:
    """Each file's lines from its first hunk header on, by its new path.

    A path the diff shows twice maps to None, since neither section can be
    trusted. A quoted path never matches a context path. git ends the header
    of an unquoted path that holds a space with a tab, which is not part of it.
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
            path = line[len(NEW_PATH_HEADER) :].removesuffix("\t")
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


def number_head_lines(diff: str) -> str:
    """The diff with its head line number in front of every added and unchanged line."""
    numbered: list[str] = []
    head_line: int | None = None  # None outside a hunk
    for line in diff.split("\n"):
        # A line of a hunk starts with its kind, so neither header can be one.
        if header := HUNK_HEADER.match(line):
            head_line = int(header[3])
        elif line.startswith(DIFF_FILE_HEADER):
            head_line = None
        elif head_line is not None and line.startswith("-"):
            line = f"{'':5} {line}"
        elif head_line is not None and line.startswith(("+", " ")):
            line = f"{head_line:5} {line}"
            head_line += 1
        numbered.append(line)
    return "\n".join(numbered)


def changed_head_lines(patch: object, additions: object, deletions: object) -> set[int] | None:
    """Head lines for additions and deletions, or None for an incomplete patch."""
    if type(additions) is not int or type(deletions) is not int:
        return None
    if not isinstance(patch, str):
        return set() if additions == deletions == 0 else None
    hunks = _hunks(patch.split("\n"))
    if hunks is None:
        return None
    added, deletion_anchors = set(), set()
    removed = 0
    for start, hunk in hunks:
        last_head_line = start + max(0, sum(kind != "-" for kind, _, _ in hunk) - 1)
        for kind, _, _ in hunk:
            if kind == "-":
                removed += 1
                if last_head_line:
                    deletion_anchors.add(min(start, last_head_line))
                continue
            if kind == "+":
                added.add(start)
            start += 1
    return added | deletion_anchors if (len(added), removed) == (additions, deletions) else None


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
