"""Tests for whose turn a pull request is (scripts/pr_turn.py), each sentence word for word."""

from __future__ import annotations

import conflict_merge_policy
import pytest
import rework_policy
import rework_testkit
from pr_card_record import PARTIAL_REASON
from pr_context_testkit import make_context
from pr_publish_testkit import make_card, make_through_review
from pr_turn import AGENT, CLICK, MERGES, NOBODY, READ, Turn, turn_of
from rework_testkit import HEAD, OTHER_HEAD, REPO, THIRD_HEAD, comment, marker
from test_rework_policy import STOP_CASES

AGENT_BRANCH = {"head_ref": "agent/x"}
ROUND_ONE = comment(marker(1, OTHER_HEAD))
ROUND_TWO = comment(marker(2, THIRD_HEAD))
NO_REVIEW = {"verdict": None, "findings": [], "card": None}
CHANGES = {"changes_requested": True, "inline_review_on_head": False}
HANDED_OFF = comment(conflict_merge_policy.handoff_comment(HEAD, OTHER_HEAD, "unsure", "https://x"))


def flagged(*severities: str, verdict: str = "concerns") -> dict:
    return {"verdict": verdict, "findings": [{"severity": severity} for severity in severities]}


def turn(state: str = "off", review: dict | None = None, dispatched: bool = False, **context):
    return turn_of(
        make_context(head_sha=HEAD, **context),
        make_through_review(**(review or {})),
        state,
        dispatched,
    )


@pytest.mark.parametrize(
    ("review", "comments", "work"),
    [
        (flagged("warning", "info", "blocker"), [], "bessert 2 Fehler nach (Runde 1 von 2)"),
        (flagged("blocker", verdict="block"), [ROUND_ONE], "bessert 1 Fehler nach (Runde 2 von 2)"),
        (flagged("info"), [], "bessert nach (Runde 1 von 2)"),
        (
            {**flagged("warning"), "card": None, "partial": True},
            [],
            "bessert 1 Fehler nach (Runde 1 von 2)",
        ),
    ],
    ids=["round 1", "round 2", "only info findings", "before any reason to read"],
)
def test_an_agent_takes_the_faults_on_its_branch(review, comments, work):
    line = (
        f"**Noch nichts zu tun.** Der Agent {work}. "
        "Schafft er es nicht, hängt danach `needs-review` am PR."
    )
    taken = turn("human", review, comments=comments, mergeable=False, **AGENT_BRANCH)
    assert taken == Turn(AGENT, line)


@pytest.mark.parametrize("branch", ["agent/x", "maintenance/x", "claude/x"])
def test_an_agent_resolves_the_conflict_of_a_bot_branch_first(branch):
    line = "**Noch nichts zu tun.** Konflikt mit `main`, den löst zuerst ein Agent."
    unavailable = {"status": "unavailable", **NO_REVIEW}
    for review in ({}, unavailable, {"card": make_card()}):
        assert turn("off", review, mergeable=False, head_ref=branch) == Turn(AGENT, line)


READ_CASES = {
    "review unavailable": (
        {},
        {"status": "unavailable", **NO_REVIEW},
        "Das Review ist ausgefallen; das Label `review:rerun` startet es neu.",
    ),
    "fork": (
        {"fork": True, "head_ref": "claude/x", "mergeable": False},
        {"status": "skipped", **NO_REVIEW},
        "Der PR kommt aus einem Fork, und Forks prüft kein Modell. "
        + "Konflikt mit `main`, den hier kein Agent löst.",
    ),
    "no card": (
        {},
        {"card": None},
        "Es gibt keine Lesekarte; das Label `review:rerun` startet das Review neu.",
    ),
    "partial review": ({}, {"partial": True}, "Das Review sah nur einen Teil des Diffs."),
    "partial review, partial card": (
        {},
        {"partial": True, "card": make_card(lane_reason=PARTIAL_REASON)},
        PARTIAL_REASON,
    ),
    "lane Lesen": ({}, {"card": make_card(lane_reason="Löscht Daten.")}, "Löscht Daten."),
    "lane Zurück": ({}, {"card": make_card(lane="Zurück", lane_reason="Lücke.")}, "Lücke."),
    "changes requested": ({"reviews": CHANGES}, {}, "Ein Reviewer verlangt Änderungen."),
    "consolidation": (
        {"head_ref": "agent/consolidation-2026-12-21"},
        {},
        "Dieser PR kürzt Regeln (Konsolidierung), das prüfst immer du.",
    ),
    "conflict on another branch": (
        {"mergeable": False},
        {},
        "Konflikt mit `main`, den hier kein Agent löst.",
    ),
    "conflict with another base": (
        {"mergeable": False, "base_ref": "next", **AGENT_BRANCH},
        {},
        "Konflikt mit `next`, den hier kein Agent löst.",
    ),
    "conflict under do-not-merge": (
        {"mergeable": False, "labels": ["do-not-merge"], **AGENT_BRANCH},
        {},
        "Konflikt mit `main`, den hier kein Agent löst.",
    ),
    "conflict an agent gave up on": (
        {"mergeable": False, "comments": [HANDED_OFF], **AGENT_BRANCH},
        {},
        "Konflikt mit `main`, den hier kein Agent löst.",
    ),
    "everything at once, the text of the card last": (
        {"mergeable": False, "reviews": CHANGES},
        {**flagged("warning"), "partial": True, "card": make_card(lane_reason="Löscht Daten.")},
        "Das Review sah nur einen Teil des Diffs. 1 Fehler ist offen, und auf diesem Branch "
        + "bessert kein Agent von allein nach. Ein Reviewer verlangt Änderungen. "
        + "Konflikt mit `main`, den hier kein Agent löst. Löscht Daten.",
    ),
}


@pytest.mark.parametrize(("context", "review", "why"), READ_CASES.values(), ids=READ_CASES.keys())
def test_the_maintainer_reads_and_the_line_says_why(context, review, why):
    # An auto-merge that he armed himself changes nothing: what is to read comes first.
    for state in ("off", "human"):
        assert turn(state, review, **context) == Turn(READ, f"**Du bist dran.** {why}")


@pytest.mark.parametrize(
    ("context", "why"),
    [
        ({"head_ref": "claude/x"}, "auf diesem Branch bessert kein Agent von allein nach"),
        ({"base_ref": "next"}, "auf diesem Branch bessert kein Agent von allein nach"),
        ({"comments": [ROUND_ONE, ROUND_TWO]}, "die 2 Runden des Agenten sind aufgebraucht"),
        (
            {"comments": [comment(marker(1, HEAD))]},
            "der Agent hatte für diesen Commit schon seine Runde",
        ),
        ({"labels": ["do-not-merge"]}, "`do-not-merge` hält den Agenten auf"),
        (
            {"head_ref": "agent/issue-12", "body": "Closes #13"},
            "der Agent hilft erst, wenn im PR-Text `Closes #12` steht",
        ),
        (
            {"dispatched": True},
            "nach einem nachgeholten Review startet erst das Label `review:rerun` den Agenten",
        ),
    ],
    ids=["claude/", "other base", "rounds used up", "head had its round", "veto", "issue", "retry"],
)
def test_faults_that_no_agent_takes_are_the_maintainers(context, why):
    context = {**AGENT_BRANCH, **context}
    for severities, open_faults in (
        (("warning", "blocker"), "2 Fehler sind offen"),
        (("warning", "info"), "1 Fehler ist offen"),
        (("info",), "Das Review hat Bedenken"),
    ):
        line = f"**Du bist dran.** {open_faults}, und {why}."
        assert turn(review=flagged(*severities), **context) == Turn(READ, line)


def test_concerns_without_a_finding_are_the_maintainers():
    line = "**Du bist dran.** Das Review hat Bedenken, und ohne Fundstelle bessert kein Agent nach."
    assert turn(review=flagged(), **AGENT_BRANCH) == Turn(READ, line)


@pytest.mark.parametrize("state", ["enabled", "kept", "human"])
def test_an_armed_pull_request_merges_itself(state):
    line = "**Nichts zu tun.** Mergt sich selbst, sobald die Checks grün sind."
    assert turn(state) == Turn(MERGES, line)


@pytest.mark.parametrize("state", ["off", "disabled", "refused"])
@pytest.mark.parametrize("mergeable", [True, None])
def test_with_nothing_to_read_one_click_is_left(state, mergeable):
    line = "**Nichts zu lesen, dein Klick genügt.**"
    assert turn(state, mergeable=mergeable) == Turn(CLICK, line)


def test_the_click_does_not_go_past_do_not_merge():
    line = "**Nichts zu lesen.** Das Label `do-not-merge` hält den Merge auf."
    assert turn(labels=["do-not-merge"]) == Turn(CLICK, line)


@pytest.mark.parametrize("review", [{}, flagged("warning"), {"status": "skipped", **NO_REVIEW}])
def test_a_draft_is_nobodys_turn(review):
    assert turn(review=review, draft=True, mergeable=False, **AGENT_BRANCH) == Turn(NOBODY, "")


# What publish cannot know when it writes the line: the end of its own run, the issue's state,
# a commit or a close that comes later. A review of another pull request aborts the plan.
LATER = ("run failed", "run cancelled", "run of", "run for", "run without", "pull request closed")
LATER += ("issue ", "linked number", "review without head", "context for", "head moved on")
GATE_CASES = {name: case for name, case in STOP_CASES.items() if not name.startswith(LATER)}


@pytest.mark.parametrize("overrides", [{}, *GATE_CASES.values()], ids=["proceeds", *GATE_CASES])
def test_the_line_promises_an_agent_exactly_when_reworks_gate_proceeds(overrides):
    facts = rework_testkit.facts(**overrides)
    pull = facts["pull"]
    context = make_context(
        head_sha=HEAD,
        head_ref=pull["head"]["ref"],
        base_ref=pull["base"]["ref"],
        fork=pull["head"]["repo"]["full_name"] != REPO,
        draft=pull["draft"],
        body=pull["body"] or "",
        labels=[label["name"] for label in pull["labels"]],
        comments=facts["comments"],
    )
    promised = turn_of(
        context,
        make_through_review(**facts["review"]),
        "off",
        facts["run"]["event"] != rework_policy.REVIEW_EVENT,
    )
    proceeds = rework_policy.decide(**facts).action == rework_policy.PROCEED
    assert (promised.whose == AGENT) == proceeds
