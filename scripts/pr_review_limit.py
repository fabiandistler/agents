"""The subscription usage limit behind an unavailable review (ADR-0029).

A review call refused with HTTP 429 carries the CLI's message, such as
"You've hit your 5-hour limit · resets 2:50pm (UTC)". ``usage_limit`` reads
the limit kind and the reset time from it. An unread 5-hour reset falls back
to five hours after the failure, rounded up to the next whole minute; an unread
weekly one stays unknown, so the review-retry sweep leaves it to a person.
``comment_lines`` writes the sticky comment's retry sentence and the marker the sweep reads.

Pure and standard library only.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from factory_handoff import REVIEW_LIMIT, format_marker

FIVE_HOUR = "5-hour"
WEEKLY = "weekly"
# How far ahead a reset of each kind can lie; a later one is a misread.
WINDOWS = {FIVE_HOUR: timedelta(hours=5), WEEKLY: timedelta(days=7)}
UNKNOWN = "unknown"
TIME_FORMAT = "%Y-%m-%dT%H:%MZ"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

_LIMIT = re.compile(r"hit your (?P<kind>5-hour|weekly) limit\b(?P<rest>[^\n]*)")
_RESET = re.compile(
    r"resets (?:(?P<month>[A-Z][a-z]{2}) (?P<day>[0-9]{1,2}), )?"
    r"(?P<hour>[0-9]{1,2})(?::(?P<minute>[0-5][0-9]))?(?P<half>am|pm) \(UTC\)"
)


def usage_limit(message: str, failed_at: datetime) -> dict | None:
    """``{"kind", "resets_at"}`` of the usage limit ``message`` names, or None.

    ``resets_at`` is a UTC minute (``TIME_FORMAT``), or None for an unread weekly reset.
    """
    found = _LIMIT.search(message)
    if found is None:
        return None
    kind = found["kind"]
    # The message names whole minutes, so compare against the failure's minute.
    minute = _minute(failed_at)
    resets = _reset(found["rest"], minute)
    if resets is not None and not minute <= resets <= failed_at + WINDOWS[kind]:
        resets = None
    if resets is None and kind == FIVE_HOUR:
        fallback = failed_at + WINDOWS[FIVE_HOUR]
        # Round up, so a retry at the recorded minute never comes before the reset.
        resets = _minute(fallback)
        if resets != fallback:
            resets += timedelta(minutes=1)
    return {"kind": kind, "resets_at": resets.strftime(TIME_FORMAT) if resets else None}


def _minute(moment: datetime) -> datetime:
    """``moment`` in UTC with the seconds dropped."""
    return moment.astimezone(timezone.utc).replace(second=0, microsecond=0)


def _reset(text: str, since: datetime) -> datetime | None:
    """The first time from ``since``, the failure's minute, that the reset text names, or None."""
    found = _RESET.search(text)
    if found is None or not 1 <= int(found["hour"]) <= 12:
        return None
    hour = int(found["hour"]) % 12 + (12 if found["half"] == "pm" else 0)
    minute = int(found["minute"] or 0)
    base = since.astimezone(timezone.utc)
    if found["month"] is None:
        resets = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return resets if resets >= base else resets + timedelta(days=1)
    if found["month"] not in MONTHS:
        return None
    for year in (base.year, base.year + 1):
        try:
            resets = datetime(
                year,
                MONTHS.index(found["month"]) + 1,
                int(found["day"]),
                hour,
                minute,
                tzinfo=timezone.utc,
            )
        except ValueError:
            return None
        if resets >= base:
            return resets
    return None


def describe(limit: dict) -> str:
    """The summary of a review this limit left unavailable."""
    cause = f"Review unavailable: the subscription's {limit['kind']} usage limit was hit (HTTP 429)"
    resets = limit["resets_at"]
    if resets is None:
        return f"{cause}; its reset time could not be read."
    return f"{cause}; it resets at {resets[:10]} {resets[11:16]} UTC."


def _marker(review: dict, head_sha: object) -> str | None:
    """The marker the sweep reads, or None without a well-formed limit."""
    limit = review.get("provider_limit")
    if review.get("status") != "unavailable" or review.get("provider_status") != 429:
        return None
    if not isinstance(limit, dict) or limit.get("resets_at") == UNKNOWN:
        return None
    resets = limit.get("resets_at") or UNKNOWN
    try:
        return format_marker(REVIEW_LIMIT, head=head_sha, limit=limit.get("kind"), resets=resets)
    except ValueError:
        return None


def reruns_by_itself(review: dict, head_sha: object) -> bool:
    """Whether the sweep can run this review again: a usage limit whose reset time is known."""
    return _marker(review, head_sha) is not None and bool(review["provider_limit"]["resets_at"])


def comment_lines(review: dict, head_sha: object) -> list[str]:
    """The retry sentence and marker for the sticky comment; none without a well-formed limit.

    The artifact keeps an unread reset as None, and only the marker spells it
    ``unknown``; the literal string in the artifact counts as malformed.
    """
    marker = _marker(review, head_sha)
    if marker is None:
        return []
    if not reruns_by_itself(review, head_sha):
        return [">", "> No automatic re-run: add `review:rerun` after the reset.", marker]
    # Not known here: whether this repository runs the sweep, and whether the sweep already
    # spent this head's one re-run. So the sentence names both cases.
    sentence = (
        "If this repository runs the review-retry sweep and it has not re-run this head yet,"
        " it re-runs this review once after the reset (ADR-0029);"
        " otherwise add `review:rerun` after the reset."
    )
    return [">", f"> {sentence}", marker]
