"""Tests for scripts/pr_review_limit.py: the usage limit behind an unavailable review."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pr_review_limit import usage_limit

FIVE_HOUR = "You've hit your 5-hour limit · resets {when}"
WEEKLY = "You've hit your weekly limit · resets {when}"


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("message", "failed_at", "kind", "resets_at"),
    [
        (
            FIVE_HOUR.format(when="2:50pm (UTC)"),
            "2026-12-05T14:07:26",
            "5-hour",
            "2026-12-05T14:50Z",
        ),
        (FIVE_HOUR.format(when="2am (UTC)"), "2026-12-05T23:10:00", "5-hour", "2026-12-06T02:00Z"),
        (
            WEEKLY.format(when="Dec 5, 9pm (UTC)"),
            "2026-12-04T13:00:00",
            "weekly",
            "2026-12-05T21:00Z",
        ),
        (WEEKLY.format(when="9pm (UTC)"), "2026-12-05T09:00:00", "weekly", "2026-12-05T21:00Z"),
        (
            WEEKLY.format(when="Jan 2, 12am (UTC)"),
            "2026-12-30T08:00:00",
            "weekly",
            "2027-01-02T00:00Z",
        ),
    ],
    ids=["5-hour", "5-hour-next-day", "weekly-date", "weekly-time", "weekly-new-year"],
)
def test_the_reset_time_is_read_from_the_message(message, failed_at, kind, resets_at) -> None:
    line = f"the claude CLI exited with status 1: subtype=success api_error_status=429 {message}"
    assert usage_limit(line, at(failed_at)) == {"kind": kind, "resets_at": resets_at}


@pytest.mark.parametrize(
    "when",
    ["soon", "2:50pm (CET)", "Dec 9, 2pm (UTC)", "13pm (UTC)"],
    ids=["no-time", "not-utc", "beyond-the-window", "no-such-hour"],
)
def test_an_unread_5_hour_reset_is_five_hours_after_the_failure(when: str) -> None:
    # Rounded up to the next minute, so a retry never comes before the real reset.
    limit = usage_limit(FIVE_HOUR.format(when=when), at("2026-12-05T14:07:26"))
    assert limit == {"kind": "5-hour", "resets_at": "2026-12-05T19:08Z"}


def test_a_fallback_on_a_whole_minute_is_not_rounded() -> None:
    limit = usage_limit(FIVE_HOUR.format(when="soon"), at("2026-12-05T14:07:00"))
    assert limit == {"kind": "5-hour", "resets_at": "2026-12-05T19:07Z"}


def test_a_reset_in_the_minute_of_the_failure_is_that_minute() -> None:
    limit = usage_limit(FIVE_HOUR.format(when="2:07pm (UTC)"), at("2026-12-05T14:07:26"))
    assert limit == {"kind": "5-hour", "resets_at": "2026-12-05T14:07Z"}


@pytest.mark.parametrize(
    "when", ["Dec 5", "Dec 5, 9pm (CET)", "Feb 30, 9pm (UTC)", "Dec 20, 9pm (UTC)"]
)
def test_an_unread_weekly_reset_stays_unknown(when: str) -> None:
    limit = usage_limit(WEEKLY.format(when=when), at("2026-12-04T13:00:00"))
    assert limit == {"kind": "weekly", "resets_at": None}


@pytest.mark.parametrize("message", ["Rate limit exceeded", "Overloaded", ""])
def test_a_message_without_a_usage_limit_names_none(message: str) -> None:
    assert usage_limit(message, at("2026-12-05T14:07:26")) is None
