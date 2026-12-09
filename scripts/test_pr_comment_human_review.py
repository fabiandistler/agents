"""Tests for the human-first layout of the sticky review comment (#1197).

When a review ran at risk medium or high, the comment opens with questions for
the human reviewer and collapses the bot's verdict, summary and findings; risk
low is unchanged. A review that did not run has no findings to anchor on, so
its comment asks no questions at any risk.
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
    context: dict | None = None,
) -> str:
    """The comment at ``risk``, rendered from a policy that named ``scripts/a.py``."""
    review = review or make_review(risk=risk, verdict="concerns")
    policy = {"risk": policy_risk or risk, "reasons": ["scripts: scripts/a.py"]}
    context = context or make_context()
    action = pr_comment.comment_action(context, risk, policy, review, auto_merge_state)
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


@pytest.mark.parametrize(
    ("status", "summary", "draft", "consequence"),
    [
        (
            "unavailable",
            "Review unavailable: the provider is not configured.",
            False,
            "Auto-merge stays off until a review succeeds.",
        ),
        (
            "skipped",
            "Review skipped: the pull request is a draft.",
            True,
            "Auto-merge stays off until the pull request is ready for review.",
        ),
    ],
    ids=["unavailable", "skipped-draft"],
)
@pytest.mark.parametrize("risk", ["medium", "high"])
def test_a_review_that_did_not_run_keeps_its_notice_and_asks_no_questions(
    risk, status, summary, draft, consequence
):
    review = make_review(status=status, risk=None, verdict=None, summary=summary, findings=[])
    context = make_context(draft=draft)

    body = human_review_body(risk, review, context=context)

    assert f"## Automated PR review: risk **{risk}**, review {status}\n" in body
    assert f"> {summary}" in body
    assert consequence in body
    assert QUESTIONS_HEADING not in body
    assert "<details>" not in body
    low = human_review_body("low", review, context=context)
    assert body == low.replace("risk **low**", f"risk **{risk}**", 1)


# A full human-first comment as main rendered it after #1220, pinned byte for byte.
HIGH_RISK_LINES = (
    pr_comment.COMMENT_MARKER,
    "## Automated PR review: risk **high**",
    "",
    "Reviewed commit `abc1234`.",
    "",
    "**Before you open the bot's findings** (risk: high)",
    "1. Does the diff do what the issue asked, and nothing more?",
    "2. Does it break a constraint or boundary of the system that tests cannot see?",
    "3. Is there complexity the issue did not ask for: extra validation, options, layers?",
    "4. Did existing tests get weaker: deleted assertions, new skips, rewritten snapshots?",
    "",
    "<details><summary>Bot verdict and findings (1)</summary>",
    "",
    "Verdict: **concerns**",
    "",
    "The documentation change is accurate and complete.",
    "",
    "**Findings**",
    "",
    "- `docs/guide.md:12` — **info**: The heading could name the command it documents.",
    "  - Fix: Use the command name in the heading.",
    "",
    "</details>",
    "",
    "**Risk reasons**",
    "",
    "- scripts: scripts/a.py",
    "",
    "---",
    "Advisory only: this bot never approves a pull request and never merges one directly.",
)


def test_a_review_that_ran_at_high_risk_renders_the_human_first_layout_byte_for_byte():
    body = human_review_body("high", make_review(risk="high", verdict="concerns"))

    assert body == "\n".join(HIGH_RISK_LINES)


# A full low-risk comment as main rendered it before #1197, pinned byte for byte.
LOW_RISK_LINES = (
    pr_comment.COMMENT_MARKER,
    "## Automated PR review: risk **low**, verdict **pass**",
    "",
    "Reviewed commit `abc1234`.",
    "",
    "The documentation change is accurate and complete.",
    "",
    (
        "> **Partial review.** Parts of the diff were not reviewed: hidden markup was removed "
        "from the diff. Auto-merge stays off."
    ),
    "",
    (
        "> **Sent without base content:** `scripts/a.py`. It did not fit the review limits or "
        "could not be fetched. Findings that depend on the unchanged lines of these files may "
        "be missing."
    ),
    "",
    (
        "> **Auto-merge could not be armed.** GitHub reports the pull request as already "
        "mergeable or as having a failing check, so it waits for a human merge."
    ),
    "",
    "**Risk reasons**",
    "",
    "- scripts: scripts/a.py",
    "",
    "**Findings**",
    "",
    "- `docs/guide.md:12` — **info**: The heading could name the command it documents.",
    "  - Fix: Use the command name in the heading.",
    "",
    "---",
    "Advisory only: this bot never approves a pull request and never merges one directly.",
)


def test_low_risk_comment_renders_byte_for_byte_as_before_the_human_first_layout():
    review = make_review(
        partial=True,
        omissions=omissions(diff_markup_removed=True, base_content_missing=["scripts/a.py"]),
    )

    body = human_review_body("low", review, auto_merge_state="refused")

    assert body == "\n".join(LOW_RISK_LINES)


def test_low_risk_comment_keeps_the_verdict_in_the_heading_and_nothing_collapsed():
    body = comment_action(pr_plan.plan_publish(make_context(), make_assessment(), make_review()))[
        "body"
    ]

    assert "risk **low**, verdict **pass**" in body
    assert QUESTIONS_HEADING not in body
    assert "<details>" not in body
