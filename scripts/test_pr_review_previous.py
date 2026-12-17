"""Tests for the previous-review section of the review payload (scripts/pr_review_previous.py)."""

from __future__ import annotations

import pr_review
import pr_review_previous as previous
import pr_review_reference as reference
import pytest
from pr_context_testkit import make_context
from pr_review_testkit import PROMPT, REVIEW_SNAPSHOT_FIELDS, user_payload

END_OF_BASE = "=== end docs/review.md ==="
DELTA = "diff --git a/docs/review.md b/docs/review.md\n@@ -1 +1 @@\n-Old\n+New\n"
PREVIOUS = {
    "head_sha": "c" * 40,
    "verdict": "concerns",
    "findings": [
        {
            "path": "docs/review.md",
            "line": 3,
            "severity": "warning",
            "message": "The heading is stale.",
            "suggestion": "Rename it.",
        },
        {
            "path": "scripts/tool.py",
            "line": None,
            "severity": "info",
            "message": "Wording.",
            "suggestion": "",
        },
    ],
    "delta": DELTA,
    "delta_status": "complete",
}
COMMENT = {"id": 1, "body": "LATE-COMMENT", "author": "maintainer", "author_association": "OWNER"}


def build(**previous_review: object) -> tuple[dict, pr_review.InputCoverage]:
    fields = {**REVIEW_SNAPSHOT_FIELDS, "comments": [COMMENT]}
    return pr_review.build_request(
        make_context(**fields, previous_review={**PREVIOUS, **previous_review})
    )


def test_a_re_review_payload_states_the_previous_review_after_the_base_content():
    request, coverage = build()

    after_base = user_payload(request).split(END_OF_BASE, 1)[1]
    assert after_base.startswith(
        "\n\n"
        f"{previous.PREVIOUS_REVIEW_HEADER}\n"
        f"Reviewed commit: {'c' * 40}\n"
        "Verdict: concerns\n"
        "Findings:\n"
        "- docs/review.md:3 [warning] The heading is stale. | fix: Rename it.\n"
        "- scripts/tool.py [info] Wording. | fix: none\n"
        f"{previous.DELTA_LABEL}\n"
        f"{DELTA}"
        "=== END OF DELTA ===\n"
    )
    assert after_base.index("PREVIOUS REVIEW") < after_base.index("LATE-COMMENT")
    assert coverage.partial is False


def test_a_first_review_payload_has_no_previous_review_section():
    request, _ = pr_review.build_request(make_context(**REVIEW_SNAPSHOT_FIELDS))

    assert "PREVIOUS REVIEW" not in user_payload(request)


def test_a_truncated_delta_is_named():
    request, _ = build(delta_status="truncated")

    assert previous.DELTA_TRUNCATED in user_payload(request)


def test_the_delta_is_cut_to_the_room_and_the_findings_stay():
    section = previous.render_previous_review({**PREVIOUS, "delta": "+x\n" * 5000}, 1_500)

    assert len(section.encode("utf-8")) <= 1_500
    assert "[warning] The heading is stale." in section
    assert previous.DELTA_TRUNCATED in section


def test_no_room_for_the_section_leaves_a_note_or_nothing():
    assert previous.render_previous_review(PREVIOUS, 200) == previous.PREVIOUS_REVIEW_DROPPED
    assert previous.render_previous_review(PREVIOUS, 50) == ""


def test_the_delta_has_its_own_cap_whatever_the_room():
    section = previous.render_previous_review({**PREVIOUS, "delta": "+x\n" * 50_000}, 300_000)

    assert len(section.encode("utf-8")) < previous.MAX_DELTA_BYTES + previous.MAX_FINDINGS_BYTES
    assert previous.DELTA_TRUNCATED in section


def test_the_findings_get_a_bounded_share_and_a_count_of_the_rest():
    long_finding = {"path": "a.py", "line": 1, "severity": "warning", "suggestion": ""}
    findings = [{**long_finding, "message": "word " * 380} for _ in range(20)]

    section = previous.render_previous_review({**PREVIOUS, "findings": findings}, 300_000)

    shown = section.count("[warning] word word")
    assert 0 < shown < 20
    assert f"({20 - shown} more findings not shown: no room)" in section


def test_the_contract_and_comments_keep_their_room_and_the_previous_review_is_cut():
    contract = "## Agent Brief\nCONTRACT-TEXT " + "c" * 3_000
    issues = [{"number": 7, "status": "ok", "title": "t", "body": "b", "brief": contract}]
    context = make_context(
        comments=[COMMENT],
        linked_issues=issues,
        previous_review={**PREVIOUS, "delta": "+x\n" * 10_000},
    )

    sections = reference.render_reference(context, 8_000)

    assert len(sections.encode("utf-8")) <= 8_000
    assert "CONTRACT-TEXT" in sections and "LATE-COMMENT" in sections
    assert previous.DELTA_TRUNCATED in sections
    assert sections.index("PREVIOUS REVIEW") < sections.index("CONTRACT-TEXT")


def test_a_previous_review_without_room_is_named_as_dropped():
    context = make_context(comments=[COMMENT], previous_review=PREVIOUS)
    comments_only = reference.render_reference(make_context(comments=[COMMENT]), 10_000)
    room = len(comments_only.encode("utf-8")) + len(previous.PREVIOUS_REVIEW_DROPPED) + 60

    sections = reference.render_reference(context, room)

    assert sections == previous.PREVIOUS_REVIEW_DROPPED + comments_only


def test_a_malformed_previous_review_is_rejected():
    with pytest.raises(pr_review.ContextError, match="previous_review.verdict"):
        build(verdict="approve")


def test_the_harness_names_the_previous_review_as_untrusted_data():
    assert "PREVIOUS REVIEW" in PROMPT.read_text(encoding="utf-8")
