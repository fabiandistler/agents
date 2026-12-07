"""The checkpoint pause of a review-decisions protocol.

A pause defers the open cards of the decision categories after the one just
finished and ends the protocol with a paused line; resume reopens them. A
protocol without that line is open or closed as before. protocol.py calls
these from its `pause` and `resume` commands.
"""

from __future__ import annotations

from batches import CATEGORIES
from cli import ScriptError
from comments import COMMENT_FOOTER
from protocol_text import (
    CARD,
    COMMENT_END,
    NOTES,
    append_to_cards,
    card_number,
    is_closed,
    paused_after,
    read_cards,
)

CATEGORY = "- Category: "
REOPENED_LINE = "- Reopened: resumed after the checkpoint pause"


def pause(text: str, after: int) -> str:
    """Defer every open card of the categories after `after` and mark the pause."""
    if not 1 <= after < len(CATEGORIES):
        raise ScriptError(3, f"--after must be a category number from 1 to {len(CATEGORIES) - 1}")
    if paused_after(text) == after:
        return text
    if paused_after(text) is not None:
        raise ScriptError(3, "protocol is paused; resume it first")
    if is_closed(text):
        raise ScriptError(3, "protocol is already closed")
    deferred = {number: [deferred_line(after)] for number in cards_to_defer(text, after)}
    if not deferred:
        raise ScriptError(3, "no open card in a later category; close the protocol instead")
    text = append_to_cards(text, deferred)
    return f"{text.rstrip()}\n\n{paused_line(after)}\n"


def cards_to_defer(text: str, after: int) -> list[int]:
    """The open cards after category `after`; every card up to it needs an answer."""
    ranks = card_ranks(text)
    deferred = []
    for number, card in read_cards(text).items():
        if card.moot or card.answer in {"ok", "change"}:
            continue
        if ranks.get(number) is None:
            raise ScriptError(3, f"card {number}: no decision category recorded")
        if ranks[number] <= after and not card.answer:
            raise ScriptError(3, f"card {number}: unanswered in a finished category")
        if ranks[number] > after:
            deferred.append(number)
    return deferred


def reopen(text: str) -> tuple[str, dict]:
    """Reopen the deferred cards of a paused protocol; what changed, for resume."""
    after = paused_after(text)
    if after is None:
        return text, {}
    numbers = [number for number, card in read_cards(text).items() if card.deferred]
    text = text.rstrip().rsplit("\n", 1)[0]
    text = append_to_cards(text, {number: [REOPENED_LINE] for number in numbers})
    return text, {"paused_after": after, "reopened": numbers}


def comment_footer(text: str) -> str:
    """The comment footer; a paused protocol names the categories not yet reviewed."""
    after = paused_after(text)
    if after is None:
        return COMMENT_FOOTER
    later = CATEGORIES[after:]
    rest = (
        f"category 5 ({later[0]}) is"
        if len(later) == 1
        else f"categories {after + 1} to 5 ({', '.join(later)}) are"
    )
    paused = paused_line(after).removesuffix(".")
    return f"{paused}; {rest} not yet reviewed.\n{COMMENT_FOOTER}"


def deferred_line(after: int) -> str:
    return f"- Not reviewed: deferred at checkpoint pause after category {after} of 5"


def paused_line(after: int) -> str:
    return f"Review paused after category {after} of 5 ({CATEGORIES[after - 1]})."


def card_ranks(text: str) -> dict[int, int]:
    """Each card's category number (1 to 5), read from its classifier notes."""
    ranks: dict[int, int] = {}
    number = None
    in_notes = False
    for line in text.splitlines():
        if in_notes:
            in_notes = line != COMMENT_END
            if number is not None and line.startswith(CATEGORY):
                kind = line.removeprefix(CATEGORY).strip().lower()
                kind = kind.replace("behavior", "behaviour")
                if kind in CATEGORIES:
                    ranks[number] = CATEGORIES.index(kind) + 1
        elif line == NOTES:
            in_notes = True
        elif heading := CARD.match(line):
            number = card_number(heading)
    return ranks
