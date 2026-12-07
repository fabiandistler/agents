"""Read and write the review-decisions protocol text.

The Markdown layout lives here alone: card markers, entry lines, hidden
blocks. protocol.py holds the commands that change a protocol file.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from batches import CATEGORIES
from cli import ScriptError

# The reviewer reads the protocol: it holds the overview and each card as shown.
# Machine data (inputs, file labels, anchors, classifier notes) sits in HTML
# comments, so a Markdown viewer hides it and the parser still finds it.
ANSWERS = {"ok", "change", "later"}
CLOSING = "Review decisions settled, no defect review."

# `## Card <n>` is the heading of protocols written before the card markers.
CARD = re.compile(r"^(?:<!-- card (\d+) of \d+ -->$|## Card (\d+)\b)")
ANSWER = re.compile(r"^- Answer:[ \t]*(\S*)[ \t]*$")
DRAFT = re.compile(r"^- Draft comment:[ \t]*(.*)$")
MOOT = re.compile(r"^- Not reviewed:[ \t]*moot\b")
DEFERRED = re.compile(r"^- Not reviewed:[ \t]*deferred\b")
REOPENED = re.compile(r"^- Reopened:")
# The last line of a paused protocol; resume removes it again.
PAUSED = re.compile(rf"^Review paused after category (\d+) of {len(CATEGORIES)}\b")
# Entry lines that set or clear a flag on their card.
FLAGS = ((MOOT, "moot", True), (DEFERRED, "deferred", True), (REOPENED, "deferred", False))
CONTINUATION = re.compile(r"^[ \t]+(\S.*?)[ \t]*$")
ANCHOR = "- Anchor: "
HIDDEN_ANCHOR = re.compile(r"^<!-- anchor: (.*) -->$")
NOTES = "<!-- classifier notes"
FILES = "<!-- files"
INPUTS = "<!-- inputs"
COMMENT_END = "-->"
POSTED = "- Posted: "
CATEGORY = "- Category: "


@dataclass
class Overview:
    """What the reviewer learns before the first card.

    `text` is the overview as shown; `inputs` and `files` are the input notes and
    file labels it summarizes, kept as hidden lines for resuming and `add-card`.
    """

    text: str | None
    inputs: list[str]
    files: list[str]

    def render(self, queue_files) -> list[str]:
        files = self.files or queue_files
        if not isinstance(files, list):
            raise ScriptError(3, "files must be a list")
        lines = []
        if self.inputs:
            lines.extend(["", hidden_block(INPUTS, self.inputs)])
        if self.text is not None:
            lines.extend(["", shown_text(self.text)])
        if files:
            lines.extend(["", hidden_block(FILES, files)])
        return lines


@dataclass
class Card:
    answer: str | None = None
    draft: list[str] = field(default_factory=list)
    moot: bool = False
    deferred: bool = False
    anchor: tuple[str, int] | None = None
    # The decision category from the classifier notes, as written there.
    category: str | None = None


def read_cards(text: str) -> dict[int, Card]:
    """Map each card number to what the protocol records for it."""
    cards: dict[int, Card] = {}
    number = 0
    in_draft = False
    for block, line in protocol_lines(text):
        if block is not None:
            if block == NOTES and number in cards and line.startswith(CATEGORY):
                cards[number].category = line.removeprefix(CATEGORY).strip()
            continue
        continued = draft_continuation(line) if in_draft else None
        if continued is not None:
            cards[number].draft.append(continued)
            continue
        heading = CARD.match(line)
        if heading:
            number = card_number(heading)
            cards[number] = Card()
            in_draft = False
            continue
        in_draft = number in cards and record_entry(cards[number], number, line)
    if not cards:
        raise ScriptError(3, "no card markers found")
    return cards


def finish(text: str) -> str:
    return text.rstrip("\n") + "\n\n" + CLOSING + "\n"


def valid_anchor(path, line) -> bool:
    return isinstance(path, str) and bool(path) and type(line) is int and line > 0


def is_closed(text: str) -> bool:
    return last_line(text) == CLOSING


def paused_after(text: str) -> int | None:
    """The category number a paused protocol stopped after, None when not paused."""
    paused = PAUSED.match(last_line(text))
    return int(paused[1]) if paused else None


def ensure_not_paused(text: str) -> None:
    if paused_after(text) is not None:
        raise ScriptError(3, "protocol is paused; resume it first")


def split_last_line(text: str) -> tuple[str, str]:
    """The text before its last line, and that line, such as a paused or closing line."""
    before, last = text.rstrip().rsplit("\n", 1)
    return before, last


def last_line(text: str) -> str:
    lines = text.rstrip("\n").splitlines()
    return lines[-1] if lines else ""


def read_json(text: str, label: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise ScriptError(3, f"{label} must contain valid JSON") from None


def card_number(match: re.Match) -> int:
    return int(match[1] or match[2])


def protocol_lines(text: str):
    """Yield each line with the hidden block it sits in, None outside; skip block markers."""
    block = None
    for line in text.splitlines():
        if block is not None and line == COMMENT_END:
            block = None
        elif block is None and line in {NOTES, FILES, INPUTS}:
            block = line
        else:
            yield block, line


def draft_continuation(line: str) -> str | None:
    if line.startswith("  "):
        return line[2:]
    continuation = CONTINUATION.match(line)
    return continuation[1] if continuation else None


def record_entry(card: Card, number: int, line: str) -> bool:
    """Record one entry line on its card; True when it opens a draft."""
    answer = ANSWER.match(line)
    if answer:
        card.answer = checked_answer(answer[1], number)
        return False
    anchor = anchor_json(line)
    if anchor is not None:
        card.anchor = read_anchor(anchor, number)
        return False
    for pattern, flag, value in FLAGS:
        if pattern.match(line):
            setattr(card, flag, value)
            return False
    draft = DRAFT.match(line)
    if draft:
        card.draft = [draft[1]] if draft[1] else []
        return True
    return False


def checked_answer(value: str, number: int) -> str | None:
    if value and value not in ANSWERS:
        raise ScriptError(3, f"card {number}: answer must be one of ok, change, later")
    return value or None


def anchor_json(line: str) -> str | None:
    hidden = HIDDEN_ANCHOR.match(line)
    if hidden:
        return hidden[1]
    return line.removeprefix(ANCHOR) if line.startswith(ANCHOR) else None


def read_anchor(text: str, number: int) -> tuple[str, int]:
    anchor = read_json(text, "anchor")
    if not isinstance(anchor, dict) or not valid_anchor(anchor.get("path"), anchor.get("line")):
        raise ScriptError(3, f"card {number}: invalid anchor")
    return anchor["path"], anchor["line"]


def renumber(line: str, total: int) -> str:
    match = CARD.match(line)
    if not match:
        return line
    number = card_number(match)
    if line.startswith("<!-- "):
        return f"<!-- card {number} of {total} -->"
    return f"## Card {number} of {total}"


def shown_text(text: str) -> str:
    """Reviewer-facing Markdown; it must not open a comment the parser would skip."""
    if not isinstance(text, str) or not text.strip():
        raise ScriptError(3, "shown text must not be empty")
    if "<!--" in text:
        raise ScriptError(3, "shown text must not contain an HTML comment")
    return text.strip("\n")


def hidden_line(text: str) -> str:
    # `-->` inside the block would end the comment and show the rest.
    return text.replace("-->", "-- >")


def hidden_block(marker: str, lines: list[str]) -> str:
    entries = [hidden_line(render_field("", line)) for line in lines]
    return "\n".join([marker, *entries, COMMENT_END])


def render_field(label: str, text: str) -> str:
    if not isinstance(text, str):
        raise ScriptError(3, "protocol field values must be text")
    lines = text.splitlines() or [""]
    marker = f"- {label}: " if label else "- "
    return "\n".join([marker + lines[0], *("  " + line for line in lines[1:])])


def render_card(card: dict, number: int, total: int) -> str:
    if not isinstance(card, dict) or not isinstance(card.get("location"), str):
        raise ScriptError(3, f"card {number}: missing location text")
    section = [f"<!-- card {number} of {total} -->"]
    path, line = card.get("location_path"), card.get("location_line")
    if card.get("location_verified") is True and card.get("location_changed") is True:
        if not valid_anchor(path, line):
            raise ScriptError(3, f"card {number}: invalid anchor")
        section.append(f"<!-- anchor: {json.dumps({'path': path, 'line': line})} -->")
    fields = [render_field("Location", card["location"])]
    for key, label in (
        ("category", "Category"),
        ("criterion", "Criterion"),
        ("chosen", "Chosen"),
        ("cost_to_undo", "Cost to undo after merge"),
        ("lean", "Lean"),
        ("depends_on", "Depends on"),
        ("location_reason", "Location unverified"),
    ):
        if card.get(key):
            fields.append(render_field(label, card[key]))
    if card.get("nearest_line") is not None:
        fields.append(render_field("Nearest changed line", str(card["nearest_line"])))
    if card.get("unchecked_across_batches"):
        fields.append("- Unchecked across batches")
    return "\n".join([*section, NOTES, *(hidden_line(field) for field in fields), COMMENT_END])


def append_to_cards(text: str, entries: dict[int, list[str]]) -> str:
    lines = text.rstrip("\n").splitlines()
    sections = [
        (index, card_number(match))
        for index, line in enumerate(lines)
        if (match := CARD.match(line))
    ]
    end = len(lines)
    for start, number in reversed(sections):
        if entries.get(number):
            while end > start + 1 and not lines[end - 1]:
                end -= 1
            entry_lines = "\n".join(entries[number]).splitlines()
            if lines[end - len(entry_lines) : end] != entry_lines:
                lines[end:end] = entry_lines
        end = start
    return "\n".join(lines) + "\n"
