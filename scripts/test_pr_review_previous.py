"""Tests for the previous-review section of the review payload (scripts/pr_review_previous.py)."""

from __future__ import annotations

import pr_review
import pr_review_previous as previous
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


def test_no_room_leaves_the_section_out():
    assert previous.render_previous_review(PREVIOUS, 50) == ""


def test_a_malformed_previous_review_is_rejected():
    with pytest.raises(pr_review.ContextError, match="previous_review.verdict"):
        build(verdict="approve")


def test_the_harness_names_the_previous_review_as_untrusted_data():
    assert "PREVIOUS REVIEW" in PROMPT.read_text(encoding="utf-8")
