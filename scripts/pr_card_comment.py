"""The reading card in the review bot's sticky comment (ADR-0043), for ``pr_comment``.

Later runs read that comment back line by line (``pr_github_previous_review``) and look for
review signals in it (``consolidation_signals``). So each text of a card, one line already
(``pr_card_record``), stands behind a fixed prefix here and never starts a line of its own, and
``without_card`` cuts the whole part out again.
"""

from __future__ import annotations

import re
import urllib.parse

from factory_handoff import REVIEW_STICKY, format_marker

HEADING = "## Lesekarte: "
# From the heading to the block that holds the bot's verdict and findings.
_CARD_PART = re.compile(
    rf"\A{re.escape(format_marker(REVIEW_STICKY))}\n{HEADING}.*?(?=^<details>)",
    re.DOTALL | re.MULTILINE,
)


def card_lines(card: dict, repo: str, head_sha: str) -> list[str]:
    """What the card says, below the reviewed commit; a part without content is left out."""
    lines = ["", f"**Vorher → Jetzt:** {card['before_now']}"]
    if card["places"]:
        lines += ["", "**Deine Stellen**"]
    for place in card["places"]:
        lines += ["", f"**Frage:** {place['question']}", "", _permalink(place, repo, head_sha)]
    if card["live_only"]:
        lines += ["", f"**Erst live prüfbar:** {card['live_only']}"]
    return lines


def _permalink(place: dict, repo: str, head_sha: str) -> str:
    """The place in the reviewed commit; GitHub shows its lines when the link stands alone."""
    path, start, end = place["path"], place["start"], place["end"]
    # GitHub renders a Markdown file; only its source view has lines to link to.
    view = "?plain=1" if path.lower().endswith(".md") else ""
    lines = f"L{start}" if start == end else f"L{start}-L{end}"
    return f"https://github.com/{repo}/blob/{head_sha}/{urllib.parse.quote(path)}{view}#{lines}"


def without_card(body: str) -> str:
    """The sticky comment ``body`` without the card, which is no finding of the review."""
    return _CARD_PART.sub("", body)
