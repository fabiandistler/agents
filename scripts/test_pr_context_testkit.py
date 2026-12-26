"""Tests for the shared PR context testkit (scripts/pr_context_testkit.py).

The seam is the testkit interface: ``make_context``, ``MISSING`` and
``file_entry``. The strict check in ``pr_context`` is the independent judge of
what counts as a complete context.
"""

from __future__ import annotations

import pr_context
import pr_risk
import pytest
from pr_context_testkit import MISSING, file_entry, make_context


def test_default_context_passes_the_check() -> None:
    assert pr_context.check_context(make_context()) == []


def test_default_context_has_every_field_but_the_optional_ones() -> None:
    left_out = pr_context.OPTIONAL_FIELDS - {"self_merge_paths_file"}
    assert set(make_context()) == set(pr_context.FIELDS) - left_out


def test_override_replaces_a_field() -> None:
    context = make_context(title="Another title", labels=["risk:low"])

    assert context["title"] == "Another title"
    assert context["labels"] == ["risk:low"]
    assert pr_context.check_context(context) == []


def test_override_adds_the_optional_field() -> None:
    issue = {"number": 7, "status": "ok", "title": "t", "body": "b", "brief": ""}

    context = make_context(linked_issues=[issue])

    assert context["linked_issues"] == [issue]
    assert pr_context.check_context(context) == []


def test_missing_removes_a_required_field() -> None:
    context = make_context(head_sha=MISSING)

    assert "head_sha" not in context
    assert pr_context.check_context(context) == [
        pr_context.Finding(("head_sha",), "a non-empty string")
    ]


def test_missing_removes_the_optional_field_without_a_finding() -> None:
    context = make_context(linked_issues=MISSING)

    assert "linked_issues" not in context
    assert pr_context.check_context(context) == []


def test_missing_combines_with_overrides() -> None:
    context = make_context(draft=MISSING, fork=True)

    assert "draft" not in context
    assert context["fork"] is True
    assert [finding.path for finding in pr_context.check_context(context)] == [("draft",)]


def test_a_misspelled_field_is_rejected() -> None:
    with pytest.raises(TypeError):
        make_context(head_shaa="abc1234")


def test_contexts_do_not_share_mutable_defaults() -> None:
    first = make_context()
    first["labels"].append("risk:low")
    first["files"].append(file_entry("a.py"))
    first["reviews"]["changes_requested"] = True

    second = make_context()

    assert second["labels"] == []
    assert len(second["files"]) == 1
    assert second["reviews"] == {"changes_requested": False, "inline_review_on_head": False}


def test_default_context_is_an_open_docs_only_change_the_risk_policy_rates_low() -> None:
    decision = pr_risk.classify_pull_request(make_context())

    assert decision["risk"] == "low"


def test_file_entry_is_complete() -> None:
    entry = file_entry("docs/guide.md")

    assert entry == {
        "path": "docs/guide.md",
        "status": "modified",
        "additions": 1,
        "deletions": 0,
        "binary": False,
        "renamed_from": None,
    }
    assert pr_context.check_context(make_context(files=[entry])) == []


def test_file_entry_overrides_each_field() -> None:
    entry = file_entry(
        "new.md", status="renamed", additions=0, deletions=2, binary=True, renamed_from="old.md"
    )

    assert entry["status"] == "renamed"
    assert entry["renamed_from"] == "old.md"
    assert (entry["additions"], entry["deletions"], entry["binary"]) == (0, 2, True)
    assert pr_context.check_context(make_context(files=[entry])) == []
