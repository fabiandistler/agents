"""Tests for whose turn a pull request is (scripts/pr_turn.py), each sentence word for word."""

from __future__ import annotations

import conflict_merge_policy
import pytest
import rework_policy
import rework_testkit
from factory_handoff import REVIEW_RETRY, format_marker
from pr_card_record import PARTIAL_REASON
from pr_context_testkit import file_entry, make_context
from pr_publish_testkit import make_card, make_review
from pr_turn import AGENT, CLICK, MERGES, NOBODY, READ, Turn, turn_of
from rework_testkit import HEAD, OTHER_HEAD, REPO, THIRD_HEAD, comment, marker
from test_rework_policy import STOP_CASES

AGENT_BRANCH = {"head_ref": "agent/x"}
ROUND_ONE = comment(marker(1, OTHER_HEAD))
ROUND_TWO = comment(marker(2, THIRD_HEAD))
ROUND_HERE = comment(marker(1, HEAD))
NO_CARD = {"card": None}
UNAVAILABLE = {"status": "unavailable", "verdict": None, "findings": [], **NO_CARD}
FORK = {**UNAVAILABLE, "status": "skipped"}
LIMITED = {
    **UNAVAILABLE,
    "provider_status": 429,
    "provider_limit": {"kind": "5-hour", "resets_at": "2026-12-25T21:00Z"},
}
UNREAD_RESET = {**LIMITED, "provider_limit": {"kind": "weekly", "resets_at": None}}
OVERLOADED = {**LIMITED, "provider_status": 529}
RERUN_HERE = comment(format_marker(REVIEW_RETRY, head=HEAD))
RERUN_BEFORE = comment(format_marker(REVIEW_RETRY, head=OTHER_HEAD))
CONSOLIDATION = {"head_ref": "agent/consolidation-2026-12-21"}
CHANGES = {"changes_requested": True, "inline_review_on_head": False}
HANDED_OFF = comment(conflict_merge_policy.handoff_comment(HEAD, OTHER_HEAD, "unsure", "https://x"))


def flagged(*severities: str, verdict: str = "concerns") -> dict:
    return {"verdict": verdict, "findings": [{"severity": severity} for severity in severities]}


UNSEEN = {**flagged("warning"), **NO_CARD, "partial": True}


def turn(state: str = "off", review: dict | None = None, **context):
    self_merge_on = context.pop("self_merge_on", True)
    return turn_of(
        make_context(head_sha=HEAD, **context),
        make_review(**(review or {})),
        state,
        self_merge_on,
    )


@pytest.mark.parametrize(
    ("review", "comments", "work"),
    [
        (flagged("warning", "info", "blocker"), [], "bessert 2 Fehler nach (Runde 1 von 2)"),
        (flagged("blocker", verdict="block"), [ROUND_ONE], "bessert 1 Fehler nach (Runde 2 von 2)"),
        (flagged("info"), [], "bessert nach (Runde 1 von 2)"),
        # What is to read waits until the agent is done.
        (UNSEEN, [], "bessert 1 Fehler nach (Runde 1 von 2)"),
    ],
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
    line = (
        "**Noch nichts zu tun.** Konflikt mit `main`, den löst zuerst ein Agent. "
        "Schafft er es nicht, hängt danach `needs-review` am PR."
    )
    for review in ({}, UNAVAILABLE, {"card": make_card()}):
        assert turn("off", review, mergeable=False, head_ref=branch) == Turn(AGENT, line)


# What follows "Du bist dran.", the facts of the pull request, the review.
NO_RESOLVER = "Konflikt mit `main`, den hier kein Agent löst."
READ_CASES = [
    ("Das Review ist ausgefallen; das Label `review:rerun` startet es neu.", {}, UNAVAILABLE),
    ("Der PR kommt aus einem Fork, und Forks prüft kein Modell.", {"fork": True}, FORK),
    ("Es gibt keine Lesekarte; das Label `review:rerun` startet das Review neu.", {}, NO_CARD),
    ("Das Review sah nur einen Teil des Diffs.", {}, {"partial": True}),
    (PARTIAL_REASON, {}, {"partial": True, "card": make_card(lane_reason=PARTIAL_REASON)}),
    ("Löscht Daten.", {}, {"card": make_card(lane_reason="Löscht Daten.")}),
    ("Lücke.", {}, {"card": make_card(lane="Zurück", lane_reason="Lücke.")}),
    ("Ein Reviewer verlangt Änderungen.", {"reviews": CHANGES}, {}),
    ("Dieser PR kürzt Regeln (Konsolidierung), das prüfst immer du.", CONSOLIDATION, {}),
    (NO_RESOLVER, {"mergeable": False}, {}),
    (NO_RESOLVER, {"mergeable": False, "labels": ["do-not-merge"], **AGENT_BRANCH}, {}),
    (NO_RESOLVER, {"mergeable": False, "comments": [HANDED_OFF], **AGENT_BRANCH}, {}),
    (NO_RESOLVER.replace("main", "next"), {"mergeable": False, "base_ref": "next"}, {}),
    (
        # Everything at once; the model's own text stands last.
        "Das Review sah nur einen Teil des Diffs. "
        + "1 Fehler ist offen, und auf diesem Branch bessert kein Agent von allein nach. "
        + f"Ein Reviewer verlangt Änderungen. {NO_RESOLVER} Löscht Daten.",
        {"mergeable": False, "reviews": CHANGES},
        {**flagged("warning"), "partial": True, "card": make_card(lane_reason="Löscht Daten.")},
    ),
]


@pytest.mark.parametrize(("why", "context", "review"), READ_CASES)
def test_the_maintainer_reads_and_the_line_says_why(why, context, review):
    # An auto-merge that he armed himself changes nothing: what is to read comes first.
    for state in ("off", "human"):
        assert turn(state, review, **context) == Turn(READ, f"**Du bist dran.** {why}")


NO_AGENT_HERE = "auf diesem Branch bessert kein Agent von allein nach"
UNLINKED = {"head_ref": "agent/issue-12", "body": "Closes #13"}


@pytest.mark.parametrize(
    ("why", "context"),
    [
        (NO_AGENT_HERE, {"head_ref": "claude/x"}),
        (NO_AGENT_HERE, {"base_ref": "next"}),
        ("die 2 Runden des Agenten sind aufgebraucht", {"comments": [ROUND_ONE, ROUND_TWO]}),
        ("der Agent hatte für diesen Commit schon seine Runde", {"comments": [ROUND_HERE]}),
        ("`do-not-merge` hält den Agenten auf", {"labels": ["do-not-merge"]}),
        ("der Agent hilft erst, wenn im PR-Text `Closes #12` steht", UNLINKED),
    ],
)
def test_faults_that_no_agent_takes_are_the_maintainers(why, context):
    for review, open_faults in (
        (flagged("warning", "blocker"), "2 Fehler sind offen"),
        (flagged("warning", "info"), "1 Fehler ist offen"),
        (flagged("info"), "Das Review hat Bedenken"),
    ):
        line = f"**Du bist dran.** {open_faults}, und {why}."
        assert turn(review=review, **{**AGENT_BRANCH, **context}) == Turn(READ, line)


@pytest.mark.parametrize("comments", [[], [RERUN_BEFORE]])
def test_a_review_that_waits_for_the_usage_limit_calls_nobody(comments):
    line = (
        "**Noch nichts zu tun.** Das Nutzungslimit ist erreicht. "
        "Danach startet das Review von selbst neu."
    )
    for branch in ("agent/x", "claude/x"):
        assert turn("off", LIMITED, head_ref=branch, comments=comments) == Turn(AGENT, line)


@pytest.mark.parametrize(
    ("review", "comments"), [(LIMITED, [RERUN_HERE]), (UNREAD_RESET, []), (OVERLOADED, [])]
)
def test_a_review_that_nothing_starts_again_is_the_maintainers(review, comments):
    line = "**Du bist dran.** Das Review ist ausgefallen; das Label `review:rerun` startet es neu."
    assert turn("off", review, comments=comments) == Turn(READ, line)


def test_after_a_review_that_the_retry_sweep_started_no_agent_comes():
    line = (
        "**Du bist dran.** 1 Fehler ist offen, und nach einem nachgeholten Review startet erst "
        "das Label `review:rerun` den Agenten."
    )
    review = {**flagged("warning"), "dispatched": True}
    assert turn(review=review, **AGENT_BRANCH) == Turn(READ, line)


def test_concerns_without_a_finding_are_the_maintainers():
    line = "**Du bist dran.** Das Review hat Bedenken, und ohne Fundstelle bessert kein Agent nach."
    assert turn(review=flagged(), **AGENT_BRANCH) == Turn(READ, line)


@pytest.mark.parametrize("state", ["enabled", "kept", "human"])
def test_an_armed_pull_request_merges_itself(state):
    line = "**Nichts zu tun.** Mergt sich selbst, sobald die Checks grün sind."
    assert turn(state) == Turn(MERGES, line)


ONE_CLICK = "**Nichts zu lesen, dein Klick genügt.**"
REFUSAL = "GitHub nimmt den Selbst-Merge nicht an: Die Checks sind fertig, oder einer ist rot."
NOT_FREE = "nicht für den Selbst-Merge freigegeben."


@pytest.mark.parametrize("state", ["off", "disabled"])
@pytest.mark.parametrize("mergeable", [True, None])
def test_with_nothing_to_read_one_click_is_left(state, mergeable):
    assert turn(state, mergeable=mergeable) == Turn(CLICK, ONE_CLICK)


def test_the_click_says_that_github_refused_to_arm():
    assert turn("refused") == Turn(CLICK, f"{ONE_CLICK} {REFUSAL}")


@pytest.mark.parametrize(
    ("paths", "why"),
    [
        (["scripts/pr_risk.py"], f"`scripts/pr_risk.py` ist {NOT_FREE}"),
        (["a.py", "docs/b.md", "c.py"], f"`a.py` und 1 weitere Datei sind {NOT_FREE}"),
        (["a.py", "b", "c", "d"], f"`a.py` und 3 weitere Dateien sind {NOT_FREE}"),
        (["a`b\n@x.py"], f"`a'b @x.py` ist {NOT_FREE}"),
    ],
)
def test_the_click_names_the_files_that_wait_only_while_the_switch_is_on(paths, why):
    files = [file_entry(path) for path in paths]
    assert turn(files=files) == Turn(CLICK, f"{ONE_CLICK} {why}")
    assert turn(files=files, self_merge_on=False) == Turn(CLICK, ONE_CLICK)


@pytest.mark.parametrize(
    ("context", "why"),
    [
        (
            {"self_merge_paths_file": None},
            "Die Liste `.github/self-merge-paths.txt` fehlt oder ist nicht lesbar.",
        ),
        (
            {"diff_status": "truncated"},
            "Der Diff ist gekürzt oder fehlt, er könnte verbergen, was wartet.",
        ),
    ],
)
def test_the_click_names_what_holds_every_file_instead_of_a_file(context, why):
    files = [file_entry("docs/a.md"), file_entry("b.py")]
    assert turn(files=files, **context) == Turn(CLICK, f"{ONE_CLICK} {why}")
    assert turn(files=files, self_merge_on=False, **context) == Turn(CLICK, ONE_CLICK)


def test_the_click_names_the_branch_it_merges_into_unless_it_is_the_default_one():
    line = f"{ONE_CLICK} Der Klick mergt ihn nach `agent/lower`, nicht nach `main`."
    for files in ([file_entry("docs/a.md")], [file_entry("a.py")]):
        assert turn(files=files, base_ref="agent/lower") == Turn(CLICK, line)


def test_the_click_does_not_go_past_do_not_merge():
    line = "**Nichts zu lesen.** Das Label `do-not-merge` hält den Merge auf."
    for state in ("off", "refused"):
        held = turn(state, labels=["do-not-merge"], files=[file_entry("a.py")])
        assert held == Turn(CLICK, line)


@pytest.mark.parametrize("review", [{}, flagged("warning"), FORK])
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
    dispatched = facts["run"]["event"] != rework_policy.REVIEW_EVENT
    review = make_review(**facts["review"], dispatched=dispatched)
    promised = turn_of(context, review, "off", self_merge_on=True)
    proceeds = rework_policy.decide(**facts).action == rework_policy.PROCEED
    assert (promised.whose == AGENT) == proceeds
