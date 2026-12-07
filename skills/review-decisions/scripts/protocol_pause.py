"""The checkpoint pause of a review-decisions protocol.

A pause defers the open cards of the decision categories after the one just
finished and ends the protocol with a paused line; resume reopens them. A
protocol without that line is open or closed as before. protocol.py calls
these from its `pause` and `resume` commands.
"""

from __future__ import annotations

from batches import CATEGORIES, category_kind
from cli import ScriptError
from comments import COMMENT_FOOTER
from protocol_text import (
    Card,
    append_to_cards,
    ensure_not_paused,
    is_closed,
    paused_after,
    read_cards,
    split_last_line,
)

REOPENED_LINE = "- Reopened: resumed after the checkpoint pause"


def pause(text: str, after: int) -> str:
    """Defer every open card of the categories after `after` and mark the pause."""
    if not 1 <= after < len(CATEGORIES):
        raise ScriptError(3, f"--after must be a category number from 1 to {len(CATEGORIES) - 1}")
    if paused_after(text) == after:
        return text
    ensure_not_paused(text)
    if is_closed(text):
        raise ScriptError(3, "protocol is already closed")
    deferred = {number: [deferred_line(after)] for number in cards_to_defer(text, after)}
    if not deferred:
        raise ScriptError(3, "no open card in a later category; close the protocol instead")
    text = append_to_cards(text, deferred)
    return f"{text.rstrip()}\n\n{paused_line(after)}\n"


def cards_to_defer(text: str, after: int) -> list[int]:
    """The open cards after category `after`; every card up to it needs an answer."""
    deferred = []
    for number, card in read_cards(text).items():
        if card.moot or card.answer in {"ok", "change"}:
            continue
        rank = category_rank(card)
        if rank is None:
            raise ScriptError(3, f"card {number}: no decision category recorded")
        if rank <= after and not card.answer:
            raise ScriptError(3, f"card {number}: unanswered in a finished category")
        if rank > after:
            deferred.append(number)
    return deferred


def reopen(text: str) -> tuple[str, dict]:
    """Reopen the deferred cards of a paused protocol; what changed, for resume."""
    after = paused_after(text)
    if after is None:
        return text, {}
    numbers = [number for number, card in read_cards(text).items() if card.deferred]
    text, _ = split_last_line(text)
    text = append_to_cards(text, {number: [REOPENED_LINE] for number in numbers})
    return text, {"paused_after": after, "reopened": numbers}


def comment_footer(text: str) -> str:
    """The comment footer; a paused protocol names the categories not yet reviewed."""
    after = paused_after(text)
    if after is None:
        return COMMENT_FOOTER
    total = len(CATEGORIES)
    later = CATEGORIES[after:]
    rest = (
        f"category {total} ({later[0]}) is"
        if len(later) == 1
        else f"categories {after + 1} to {total} ({', '.join(later)}) are"
    )
    paused = paused_line(after).removesuffix(".")
    return f"{paused}; {rest} not yet reviewed.\n{COMMENT_FOOTER}"


def deferred_line(after: int) -> str:
    return (
        f"- Not reviewed: deferred at checkpoint pause after category {after} of {len(CATEGORIES)}"
    )


def paused_line(after: int) -> str:
    return f"Review paused after category {after} of {len(CATEGORIES)} ({CATEGORIES[after - 1]})."


def category_rank(card: Card) -> int | None:
    """The card's category number, 1 for the first of CATEGORIES; None when unknown."""
    kind = category_kind(card.category) if card.category else None
    return CATEGORIES.index(kind) + 1 if kind in CATEGORIES else None
