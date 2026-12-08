"""The shared body reader of issues, pull requests and comments."""

from __future__ import annotations

import pytest
from agent_brief import item_body


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ({}, ""),
        ({"body": None}, ""),
        ({"body": ""}, ""),
        ({"body": "x"}, "x"),
        ({"body": 3}, ""),
        ({"body": ["x"]}, ""),
        ({"body": "  "}, "  "),
    ],
)
def test_item_body_reads_only_a_string_body(item: dict, expected: str) -> None:
    assert item_body(item) == expected
