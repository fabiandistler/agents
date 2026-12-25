"""The shape of a reading card, the record a second model answers with (ADR-0043).

Its fields, lanes and kinds are those of the answer format in ``pr_card_prompt.md``.
``pr_card.py`` parses the model's answer here before the card enters the review artifact;
a job that reads the card from the artifact can parse it here again.
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable

from pr_context import Finding, is_line_count, is_nonempty_string
from pr_review_sanitize import break_mentions, neutralize_html

# Back to the agent, read before the merge, merge unread.
LANES = ("Zurück", "Lesen", "Durch")
BACK, READ, THROUGH = LANES
KINDS = ("a", "b", "c", "d", "e")
# The reason of a card that saw only part of the diff; ``pr_turn`` does not say it twice.
PARTIAL_REASON = "Die Karte kennt nur einen Teil des Diffs."
MAX_PLACE_LINES = 25
# The most characters a card keeps of each text.
TEXT_LIMITS = {"before_now": 400, "wrong": 450} | dict.fromkeys(
    ("when", "question", "live_only", "lane_reason"), 300
)

# What a field must hold, in words and as a test of its value.
_Form = tuple[str, Callable[[object], bool]]
_TEXT: _Form = ("a non-empty string", is_nonempty_string)
_PATH: _Form = (
    "a path inside the repository",
    # The comment shows it as it is, in backticks: no line break, no HTML comment, no backtick.
    lambda value: (
        isinstance(value, str)
        and value.isprintable()
        and not set("<`") & set(value)
        and value.split("/")[0] not in ("", ".", "..")
    ),
)
_LINE: _Form = ("a positive integer", lambda value: is_line_count(value) and value > 0)
_CARD: dict[str, _Form] = {
    "before_now": _TEXT,
    "live_only": ("a string", lambda value: isinstance(value, str)),
    "lane": (f"one of {', '.join(LANES)}", lambda value: value in LANES),
    "lane_reason": _TEXT,
}
_FAULT: dict[str, _Form] = {
    "path": _PATH,
    "line": _LINE,
    "kind": (f"one of {', '.join(KINDS)}", lambda value: value in KINDS),
    "text_only": ("a boolean", lambda value: isinstance(value, bool)),
    "when": _TEXT,
    "wrong": _TEXT,
}
_PLACE: dict[str, _Form] = {"path": _PATH, "start": _LINE, "end": _LINE, "question": _TEXT}
# Each list of a card: how many entries it keeps, and their fields.
_LISTS = {"faults": (5, _FAULT), "places": (3, _PLACE)}


def parse_card(answer: dict) -> tuple[dict, list[Finding]]:
    """The card in ``answer``, its texts made safe to publish, and every wrong field.

    What is too much is cut: the last faults and places, the end of a place, the end of a text.
    A finding names the field and the form expected there, never the value. The card is one
    only without a finding; fields it does not know are left out.
    """
    if answer.get("live_only") is None:
        # The card prompt lets the model leave this line out.
        answer = {**answer, "live_only": ""}
    card, findings = _parse_fields(answer, _CARD, ("card",))
    for name, (limit, forms) in _LISTS.items():
        entries = answer.get(name)
        if not isinstance(entries, list):
            findings.append(Finding(("card", name), "a list"))
            continue
        parsed = [_parse_fields(e, forms, ("card", name, i)) for i, e in enumerate(entries[:limit])]
        card[name] = [entry for entry, _ in parsed]
        findings += [finding for _, wrong in parsed for finding in wrong]
    if findings:
        return card, findings
    for index, place in enumerate(card["places"]):
        if place["end"] < place["start"]:
            findings.append(Finding(("card", "places", index, "end"), "a line not before start"))
        place["end"] = min(place["end"], place["start"] + MAX_PLACE_LINES - 1)
    return card, findings


def _parse_fields(
    record: object, forms: dict[str, _Form], at: tuple[str | int, ...]
) -> tuple[dict, list[Finding]]:
    if not isinstance(record, dict):
        return {}, [Finding(at, "an object")]
    fields = {name: record.get(name) for name in forms}
    for name, value in fields.items():
        if name in TEXT_LIMITS and isinstance(value, str):
            fields[name] = _visible_line(value, name)
        elif name == "path" and isinstance(value, str):
            # Links and the list of changed files know a path without ./, // and /../ only.
            fields[name] = posixpath.normpath(value)
    return fields, [
        Finding((*at, name), expected)
        for name, (expected, accepts) in forms.items()
        if not accepts(fields[name])
    ]


def _visible_line(text: str, field: str) -> str:
    """``text`` as one line that hides nothing, renders no HTML and pings nobody."""
    # A JSON escape can write a lone surrogate, which no UTF-8 output takes.
    text = text.encode("utf-8", "ignore").decode("utf-8")
    line = " ".join(neutralize_html(text).split())
    if field == "before_now":
        # Whoever shows the card writes this label; some answers write it too.
        line = line.removeprefix("Vorher → Jetzt:").lstrip()
    return break_mentions(line)[: TEXT_LIMITS[field]].rstrip()
