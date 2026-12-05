"""Small edits to unprotected skills (ADR-0025): scripts/pr_risk_skills.py."""

from __future__ import annotations

import pr_risk_skills
import pytest


def test_the_list_parses_comments_blank_lines_and_crlf():
    text = "# head\r\ntldr  # why\r\n\r\nwas\r\n"

    assert pr_risk_skills.parse_protected_skills(text) == frozenset({"tldr", "was"})


@pytest.mark.parametrize("listed", [None, 7, "", "Tldr\n", "skills/tldr\n"])
def test_a_missing_or_unparsable_list_is_unreadable(listed):
    assert pr_risk_skills.parse_protected_skills(listed) is None
