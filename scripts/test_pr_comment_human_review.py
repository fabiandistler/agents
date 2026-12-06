"""Tests for the human-first layout of the sticky review comment (#1197).

At risk medium or high the comment opens with questions for the human reviewer
and collapses the bot's verdict, summary and findings; risk low is unchanged.
"""

from __future__ import annotations

import pr_comment
import pr_plan
import pytest
from pr_context_testkit import make_context
from pr_publish_testkit import comment_action, make_assessment, make_review, omissions

QUESTIONS_HEADING = "**Before you open the bot's findings**"


def human_review_body(
    risk: str,
    review: dict | None = None,
    policy_risk: str | None = None,
    auto_merge_state: str = "off",
) -> str:
    """The comment at ``risk``, rendered from a policy that named ``scripts/a.py``."""
    review = review or make_review(risk=risk, verdict="concerns")
    policy = {"risk": policy_risk or risk, "reasons": ["scripts: scripts/a.py"]}
    action = pr_comment.comment_action(make_context(), risk, policy, review, auto_merge_state)
    assert action is not None, "a fresh pull request always gets a comment action"
    return action["body"]


def collapsed_part(body: str) -> str:
    start = body.index("<details>")
    return body[start : body.index("</details>", start)]


def visible_part(body: str) -> str:
    start = body.index("<details>")
    return body[:start] + body[body.index("</details>", start) :]


@pytest.mark.parametrize("risk", ["medium", "high"])
def test_human_review_comment_asks_the_four_questions_before_the_collapsed_verdict(risk):
    body = human_review_body(risk)

    assert f"{QUESTIONS_HEADING} (risk: {risk})" in body
    for number in range(1, 5):
        assert f"\n{number}. " in body
    assert "Did existing tests get weaker" in body
    assert body.index(QUESTIONS_HEADING) < body.index("<details>")
    assert "<details><summary>Bot verdict and findings (1)</summary>" in body


@pytest.mark.parametrize("risk", ["medium", "high"])
def test_human_review_comment_collapses_verdict_summary_and_findings(risk):
    body = human_review_body(risk)

    assert f"## Automated PR review: risk **{risk}**\n" in body
    hidden, shown = collapsed_part(body), visible_part(body)
    for bot_view in (
        "Verdict: **concerns**",
        "The documentation change is accurate and complete.",
        "**Findings**",
        "The heading could name the command it documents.",
    ):
        assert bot_view in hidden
        assert bot_view not in shown
    assert "verdict **concerns**" not in body


def test_human_review_comment_collapses_an_unparseable_response():
    review = make_review(risk="high", verdict="concerns", summary="", findings=[], raw="RISK low")

    body = human_review_body("high", review)

    assert "could not be parsed" in collapsed_part(body)
    assert "Bot verdict and findings (0)" in body


def test_human_review_comment_keeps_notices_reasons_and_footer_visible():
    review = make_review(
        risk="high",
        verdict="concerns",
        partial=True,
        omissions=omissions(diff_markup_removed=True, base_content_missing=["scripts/a.py"]),
    )
    body = human_review_body("high", review, policy_risk="medium")

    shown = visible_part(body)
    assert "> **Partial review.**" in shown
    assert "> **Sent without base content:**" in shown
    assert "**Risk reasons**" in shown
    assert "- scripts: scripts/a.py" in shown
    assert "raised the risk from medium to high" in shown
    assert "Advisory only" in shown
    assert body.index("</details>") < body.index("**Risk reasons**")


def test_human_review_comment_keeps_the_refused_auto_merge_notice_visible():
    review = make_review(risk="medium", verdict="pass")

    body = human_review_body("medium", review, auto_merge_state="refused")

    assert "Auto-merge could not be armed." in visible_part(body)


def test_unavailable_review_at_high_risk_keeps_its_notice_visible_and_has_nothing_to_collapse():
    review = make_review(
        status="unavailable",
        risk="high",
        verdict=None,
        summary="Review unavailable: the provider is not configured.",
        findings=[],
    )

    body = human_review_body("high", review)

    assert "## Automated PR review: risk **high**, review unavailable" in body
    assert "> Review unavailable: the provider is not configured." in body
    assert "Auto-merge stays off until a review succeeds." in body
    assert QUESTIONS_HEADING in body
    assert "<details>" not in body


def test_low_risk_comment_keeps_the_verdict_in_the_heading_and_nothing_collapsed():
    body = comment_action(pr_plan.plan_publish(make_context(), make_assessment(), make_review()))[
        "body"
    ]

    assert "risk **low**, verdict **pass**" in body
    assert QUESTIONS_HEADING not in body
    assert "<details>" not in body
