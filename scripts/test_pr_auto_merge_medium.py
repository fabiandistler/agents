"""Tests for the medium tier of auto-merge (ADR-0038), through ``plan_publish``.

``PR_AUTO_MERGE=medium`` arms a low pull request and a medium one in the tier;
``true`` stays low-only. A tier pull request the bot arms asks no human.
"""

from __future__ import annotations

from typing import Any

import pr_comment
import pr_plan
import pytest
from pr_context_testkit import file_edit, file_entry, make_context
from pr_publish_testkit import MAINTAINER, actions_of, make_assessment, make_review

MEDIUM = "medium"
TEST_FILE = file_entry("scripts/test_widget.py")


def tier_context(*files: dict, **overrides: Any) -> dict:
    """A pull request whose protected-skills list names only `documentation`."""
    overrides.setdefault("protected_skills_file", "documentation\n")
    return make_context(files=list(files) or [TEST_FILE], **overrides)


def publish(context: dict, auto_merge: bool | str | None = MEDIUM, **review_overrides: Any) -> dict:
    return pr_plan.plan_publish(
        context, make_assessment(), make_review(**review_overrides), auto_merge=auto_merge
    )


def arms(plan: dict) -> bool:
    return len(actions_of(plan, "enable_auto_merge")) == 1


def signals(plan: dict) -> tuple[bool, bool, bool]:
    """Whether the plan adds needs-review, asks the human-first questions, names the tier."""
    added = [label for action in actions_of(plan, "set_labels") for label in action["add"]]
    body = actions_of(plan, "upsert_comment")[0]["body"]
    questions = pr_comment.HUMAN_QUESTIONS[0] in body
    return "needs-review" in added, questions, "medium tier (ADR-0038)" in body


TIER_PULL_REQUESTS = [
    ("tests", [TEST_FILE]),
    ("unprotected skill", [file_entry("skills/widget/evals.json")]),
    ("plugins", [file_entry("plugins/engineering/agents/widget.md")]),
    ("catalogue", [file_entry("skills.json")]),
    (
        "tests with docs, a report and its run record",
        [
            TEST_FILE,
            file_entry("docs/guide.md"),
            file_entry("maintenance/reports/scan.md"),
            file_entry("maintenance/runs/scan.md"),
        ],
    ),
    (
        "300 lines in 20 files",
        [file_entry(f"scripts/test_widget_{n}.py", additions=15) for n in range(20)],
    ),
]


@pytest.mark.parametrize(
    "files", [case[1] for case in TIER_PULL_REQUESTS], ids=[case[0] for case in TIER_PULL_REQUESTS]
)
def test_a_tier_pull_request_arms_with_medium_only(files):
    context = tier_context(*files)

    plan = publish(context)

    assert plan["decision"]["risk"] == "medium"
    assert arms(plan)
    assert plan["decision"]["auto_merge"] == "enabled"
    for low_only in (True, "true"):
        assert not arms(publish(context, auto_merge=low_only)), low_only


def test_medium_still_arms_a_low_pull_request():
    plan = publish(make_context())

    assert plan["decision"]["risk"] == "low"
    assert arms(plan)


@pytest.mark.parametrize("value", ["Medium", "MEDIUM", " medium", "medium,true", "high", "false"])
def test_any_other_variable_value_keeps_auto_merge_off(value):
    assert not arms(publish(tier_context(), auto_merge=value))
    assert not arms(publish(make_context(), auto_merge=value))


OUTSIDE_THE_TIER = [
    ("protected skill", [file_entry("skills/documentation/evals.json")], {}),
    ("unreadable list", [file_entry("skills/widget/evals.json")], {"protected_skills_file": None}),
    ("size over 300", [file_entry("scripts/test_widget.py", additions=301)], {}),
    ("over 20 files", [file_entry(f"scripts/test_widget_{n}.py") for n in range(21)], {}),
    ("deletion", [file_entry("scripts/test_widget.py", status="removed", additions=0)], {}),
    ("rename", [file_entry("test/b.bats", status="renamed", renamed_from="test/a.bats")], {}),
    ("binary", [file_entry("skills/widget/assets/logo.png", binary=True)], {}),
    ("skill script", [file_entry("skills/widget/scripts/run.py")], {}),
    ("member script", [file_entry("skills/widget/members/part/scripts/run.py")], {}),
    ("agent-docs", [TEST_FILE, file_entry("docs/agents/widget.md")], {}),
    ("adr", [TEST_FILE, file_entry("docs/adr/0099-widget.md")], {}),
    ("policy-docs", [TEST_FILE, file_entry("README.md")], {}),
    ("instructions", [TEST_FILE, file_entry("instructions/30-python.md")], {}),
    ("claude-mirror", [TEST_FILE, file_entry(".claude/rules/widget.md")], {}),
    ("maintenance", [TEST_FILE, file_entry("maintenance/widget.md")], {}),
    ("scripts", [TEST_FILE, file_entry("scripts/skill_audit_select.py")], {}),
]


@pytest.mark.parametrize(
    ("files", "context_overrides"),
    [case[1:] for case in OUTSIDE_THE_TIER],
    ids=[case[0] for case in OUTSIDE_THE_TIER],
)
def test_a_pull_request_outside_the_tier_never_arms(files, context_overrides):
    plan = publish(tier_context(*files, **context_overrides))

    assert plan["decision"]["risk"] in ("medium", "high")
    assert not arms(plan)


TIER_BLOCKERS = [
    ("verdict concerns", {}, {"verdict": "concerns"}),
    ("verdict block", {}, {"verdict": "block"}),
    ("partial review", {}, {"partial": True}),
    ("review unavailable", {}, {"status": "unavailable", "verdict": None}),
    ("review raises the risk to high", {}, {"risk": "high"}),
    ("draft", {"draft": True}, {}),
    ("consolidation branch", {"head_ref": "agent/consolidation-2026-12-14"}, {}),
]


@pytest.mark.parametrize(
    ("context_overrides", "review_overrides"),
    [case[1:] for case in TIER_BLOCKERS],
    ids=[case[0] for case in TIER_BLOCKERS],
)
def test_the_other_gates_still_hold_a_tier_pull_request(context_overrides, review_overrides):
    plan = publish(tier_context(**context_overrides), **review_overrides)

    assert not arms(plan)


BOT_ARMED = {"labels": ["risk:medium", "review:pass", "auto-merge:bot"], "auto_merge_active": True}


@pytest.mark.parametrize(
    ("more", "state"), [([], "kept"), ([file_entry("docs/agents/x.md")], "disabled")]
)
def test_the_bots_tier_auto_merge_is_disabled_once_a_path_leaves_the_tier(more, state):
    plan = publish(tier_context(TEST_FILE, *more, **BOT_ARMED))

    assert plan["decision"]["auto_merge"] == state
    assert len(actions_of(plan, "disable_auto_merge")) == (state == "disabled")


SKILL_MD = "skills/widget/SKILL.md"
SKILL_BASE = "---\nname: widget\ndescription: Does widget.\n---\n\n# Widget\n\nBody line.\n"


@pytest.mark.parametrize(
    ("new", "armed"),
    [
        (SKILL_BASE.replace("Body line.", "Body line, clearer."), True),
        (SKILL_BASE.replace("Does widget.", "Does widget and more."), False),
    ],
    ids=["body edit arms", "frontmatter edit stays off"],
)
def test_a_skill_md_stays_in_the_tier_only_while_its_frontmatter_is_kept(new, armed):
    entry, diff = file_edit(SKILL_MD, SKILL_BASE, new)
    context = tier_context(TEST_FILE, entry, diff=diff, base_files={SKILL_MD: SKILL_BASE})

    plan = publish(context)

    assert plan["decision"]["risk"] == "medium"
    assert arms(plan) is armed


@pytest.mark.parametrize("author", ["someone-else", MAINTAINER])
def test_a_tier_pull_request_the_bot_arms_asks_no_human(author):
    plan = publish(tier_context(author=author, labels=["needs-review"]))

    assert arms(plan)
    assert signals(plan) == (False, False, True)
    assert "needs-review" in actions_of(plan, "set_labels")[0]["remove"]


@pytest.mark.parametrize(
    ("files", "auto_merge", "refused"),
    [
        ([TEST_FILE], "true", False),
        ([TEST_FILE, file_entry("docs/agents/x.md")], MEDIUM, False),
        ([TEST_FILE], MEDIUM, True),
    ],
    ids=["variable true", "path outside the tier", "github refused"],
)
def test_a_medium_pull_request_the_tier_does_not_arm_asks_a_human_as_before(
    files, auto_merge, refused
):
    def plan_with(variable: bool | str) -> dict:
        return pr_plan.plan_publish(
            tier_context(*files),
            make_assessment(),
            make_review(),
            auto_merge=variable,
            auto_merge_refused=refused,
        )

    plan = plan_with(auto_merge)

    assert not arms(plan)
    assert signals(plan) == (True, True, False)
    if not refused:
        assert plan == plan_with(False)


def test_a_low_pull_request_armed_under_medium_keeps_its_signals():
    plan = publish(make_context(author=MAINTAINER))

    assert arms(plan)
    assert signals(plan) == (True, False, False)
