"""Read GitHub issue events: which event adds a label, and when it happened.

The implementer's release check (``implementer_contract.py``) and the review
gate's release check (``pr_release.py``) both look for the latest ``labeled``
event of one label and compare GitHub timestamps; this module holds that
knowledge once.
"""

from __future__ import annotations

from datetime import datetime


def adds_label(event: dict, name: str) -> bool:
    """Whether ``event`` is a ``labeled`` event for the label ``name``."""
    label = event.get("label")
    return event.get("event") == "labeled" and isinstance(label, dict) and label.get("name") == name


def parse_timestamp(text: str) -> datetime:
    """Parse a GitHub ISO 8601 time; raise ``ValueError`` without a UTC offset."""
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp has no UTC offset")
    return parsed
