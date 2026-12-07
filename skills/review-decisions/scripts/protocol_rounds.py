"""Review rounds of a review-decisions protocol.

Resuming a paused protocol compares the live head with the protocol's head:
the same head continues the round, a new head asks for a new round. A new
round's `init --previous` links the paused protocol and closes it with its
deferred cards marked superseded; no answer is carried over (ADR-0033).
protocol.py calls these from its `resume` and `init` commands.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import protocol_pause
from cli import ScriptError
from protocol_text import (
    CARD,
    append_to_cards,
    finish,
    paused_after,
    read_cards,
    split_last_line,
)

HEAD = "- Head: "
FULL_SHA = re.compile(r"[0-9a-f]{40}")


def full_sha(value: str) -> str:
    """The --head value; a short SHA would never match the recorded head."""
    if not FULL_SHA.fullmatch(value.strip().lower()):
        raise argparse.ArgumentTypeError("must be a full 40-character commit SHA")
    return value


def resume(text: str, head: str | None) -> tuple[str, dict]:
    """The protocol to save and the fields resume adds for a paused protocol."""
    after = paused_after(text)
    if after is None:
        return text, {}
    if head is None or not head.strip():
        raise ScriptError(3, "a paused protocol needs --head with the live head commit")
    if recorded_head(text) != head.strip().lower():
        return text, {"paused_after": after, "action": "new round"}
    text, changes = protocol_pause.reopen(text)
    return text, {**changes, "action": "continue"}


def recorded_head(text: str) -> str | None:
    """The head commit in the protocol header; None when the header has none."""
    for line in text.splitlines():
        if CARD.match(line):
            break
        if line.startswith(HEAD):
            return line.removeprefix(HEAD).strip().lower()
    return None


def read_previous(path: Path | None) -> str | None:
    """The text of the previous round's protocol, which must be paused."""
    if path is None:
        return None
    if not path.is_file():
        raise ScriptError(2, "previous protocol file not found")
    text = path.read_text(encoding="utf-8")
    if paused_after(text) is None:
        raise ScriptError(3, "--previous must name a paused protocol")
    return text


def supersede(text: str, new_protocol: Path) -> str:
    """Close a paused protocol, marking its deferred cards superseded by the new round."""
    line = f"- Not reviewed: superseded by the next review round in {new_protocol}"
    numbers = [number for number, card in read_cards(text).items() if card.deferred]
    text, _ = split_last_line(text)
    return finish(append_to_cards(text, {number: [line] for number in numbers}))
