"""Tests for github_events.py: the label-event match and the timestamp parser."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from github_events import adds_label, parse_timestamp


@pytest.mark.parametrize(
    ("event", "adds"),
    [
        ({"event": "labeled", "label": {"name": "x"}}, True),
        ({"event": "labeled", "label": {"name": "y"}}, False),
        ({"event": "unlabeled", "label": {"name": "x"}}, False),
        ({"event": "labeled", "label": "x"}, False),
        ({"event": "labeled"}, False),
    ],
)
def test_adds_label_matches_only_a_labeled_event_of_that_name(event, adds):
    assert adds_label(event, "x") is adds


def test_parse_timestamp_reads_the_z_suffix_as_utc():
    assert parse_timestamp("2026-01-01T10:00:00Z") == datetime(
        2026, 1, 1, 10, 0, tzinfo=timezone.utc
    )


def test_parse_timestamp_rejects_a_time_without_offset():
    with pytest.raises(ValueError, match="UTC offset"):
        parse_timestamp("2026-01-01T10:00:00")
