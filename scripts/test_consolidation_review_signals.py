"""Consolidation gate: review findings, Rework markers and maintainer commits (#1208).

Each signal drives `run_gate` through `factory_github_fake`: it is attributed by the
spec's rules (#1201, "Attributing signals") and changes the selection; one from
before the watermark or by an untrusted author does not.
"""

from __future__ import annotations

from datetime import timedelta

import consolidation_gate
import pr_plan
from consolidation_candidates import Checkout
from consolidation_gate_testkit import (
    FLOOR,
    REPO,
    TODAY,
    Branch,
    FakeRepo,
    after,
    api_pull,
    comment,
    commit,
    write_tree,
)
from consolidation_signals import SIGNAL_SOURCES, GateView, collect_signals
from factory_handoff import REVIEW_STICKY, WORKFLOW_BOT_LOGIN, format_marker
from pr_context_testkit import file_entry, make_context
from pr_publish_testkit import comment_action, make_assessment, make_card, make_review
from retro_gate_testkit import rework

REVIEW_PROMPT = "scripts/pr_review_prompt.md"
CANDIDATES = ["AGENTS.md", "docs/agents/", REVIEW_PROMPT]
CLEAN = {
    "AGENTS.md": "Nothing dead here.\n",
    "docs/agents/a.md": "Nothing dead here.\n",
    "docs/agents/b.md": "Nothing dead here.\n",
    "docs/agents/implementer-queue.md": "Nothing dead here.\n",
    REVIEW_PROMPT: "Review the diff.\n",
}


def gate(client, root):
    return consolidation_gate.run_gate(client, REPO, Checkout(root, tuple(CANDIDATES)), TODAY)


def sticky(findings: str, login: str = WORKFLOW_BOT_LOGIN) -> dict:
    body = (
        f"{format_marker(REVIEW_STICKY)}\n"
        "## Automated PR review: risk **medium**, verdict **concerns**\n\n"
        "**Risk reasons**\n\n- touches `docs/agents/a.md`\n\n"
        f"**Findings**\n\n{findings}\n\n---\nAdvisory only."
    )
    return comment(body, login)


def reviewed_pull(number: int, merged_hours: int, verdict: str = "review:concerns") -> dict:
    return api_pull(number, merged_at=after(merged_hours), labels=(verdict,))


# --- Review findings ---------------------------------------------------------


def test_a_review_finding_citing_a_file_counts_for_that_file(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    finding = "- **concerns** `docs/agents/b.md`: the rule contradicts ADR-0026."
    client = FakeRepo(closed_pulls=[reviewed_pull(5, 3)], comments={5: [sticky(finding)]}).client()
    selection = gate(client, root)
    assert selection.selected == "docs/agents/b.md"
    assert selection.signals == 1


def test_an_uncited_review_finding_counts_for_the_review_prompt(tmp_path):
    """Its risk reasons name `docs/agents/a.md`: a changed path, not a citation."""
    root = write_tree(tmp_path, CLEAN)
    finding = "- **concerns** `scripts/foo.py:12`: the test asserts nothing."
    client = FakeRepo(closed_pulls=[reviewed_pull(5, 3)], comments={5: [sticky(finding)]}).client()
    selection = gate(client, root)
    assert selection.selected == REVIEW_PROMPT
    assert selection.signals == 1


def test_review_findings_before_the_watermark_or_not_by_the_bot_are_ignored(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    finding = "- **concerns** `docs/agents/b.md`: stale."
    closed = [reviewed_pull(5, 3), reviewed_pull(6, 4)]
    comments = {5: [sticky(finding)], 6: [sticky(finding, login="outsider")]}
    # The watermark sits after #5's merge; #6's sticky marker is quoted by an outsider.
    events = {6: [(consolidation_gate.CONSOLIDATION_DONE, after(3) + timedelta(minutes=1))]}
    closed[1]["labels"].append({"name": consolidation_gate.CONSOLIDATION_DONE})
    client = FakeRepo(closed_pulls=closed, comments=comments, label_events=events).client()
    selection = gate(client, root)
    assert selection.selected is None
    assert "no signal" in selection.reason


def test_a_file_that_only_the_reading_card_names_is_not_cited(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    finding = {"path": "scripts/foo.py", "line": 12, "severity": "warning", "message": "Empty."}
    place = {"path": "docs/agents/b.md", "start": 1, "end": 1, "question": "`docs/agents/b.md`?"}
    review = make_review(verdict="concerns", findings=[finding], card=make_card(places=[place]))
    body = comment_action(pr_plan.plan_publish(make_context(), make_assessment(), review))["body"]
    comments = {5: [comment(body, WORKFLOW_BOT_LOGIN)]}
    client = FakeRepo(closed_pulls=[reviewed_pull(5, 3)], comments=comments).client()
    selection = gate(client, root)
    assert (selection.selected, selection.signals) == (REVIEW_PROMPT, 1)


def test_a_passing_review_without_findings_is_no_signal(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    review = make_review(findings=[], card=make_card(before_now="**Findings** in AGENTS.md"))
    clean = pr_plan.plan_publish(make_context(), make_assessment(), review)
    body = comment_action(clean)["body"]
    pull = reviewed_pull(5, 3, verdict="review:pass")
    client = FakeRepo(
        closed_pulls=[pull], comments={5: [comment(body, WORKFLOW_BOT_LOGIN)]}
    ).client()
    assert gate(client, root).selected is None


# --- Rework markers ----------------------------------------------------------


def cited_rework(round_: int, text: str) -> dict:
    item = rework(round_)
    item["body"] += f"\n{text}"
    return item


def test_rework_markers_count_for_the_review_prompt_unless_they_cite_a_file(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    pull = reviewed_pull(5, 3, verdict="review:pass")
    comments = {5: [rework(1), rework(2), cited_rework(3, "Fixed per `AGENTS.md` and AGENTS.md.")]}
    client = FakeRepo(closed_pulls=[pull], comments=comments).client()
    selection = gate(client, root)
    assert selection.selected == REVIEW_PROMPT
    assert selection.signals == 2
    comments = {5: [rework(1), cited_rework(2, "See AGENTS.md."), cited_rework(3, "AGENTS.md")]}
    client = FakeRepo(closed_pulls=[pull], comments=comments).client()
    assert gate(client, root).selected == "AGENTS.md"


def test_rework_markers_before_the_watermark_or_not_by_the_bot_are_ignored(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    closed = [
        reviewed_pull(5, 3, verdict="review:pass"),
        reviewed_pull(6, 4, verdict="review:pass"),
    ]
    closed[1]["labels"].append({"name": consolidation_gate.CONSOLIDATION_DONE})
    events = {6: [(consolidation_gate.CONSOLIDATION_DONE, after(3) + timedelta(minutes=1))]}
    comments = {5: [rework(1)], 6: [rework(1, login="outsider"), rework(2, login="claude[bot]")]}
    client = FakeRepo(closed_pulls=closed, comments=comments, label_events=events).client()
    assert gate(client, root).selected is None


# --- Maintainer commits ------------------------------------------------------


def agent_pull(number: int, merged_hours: int, branch: str, repo: str = REPO) -> dict:
    return api_pull(number, merged_at=after(merged_hours), head=Branch(branch, repo))


def test_maintainer_commits_on_issue_branches_count_for_agents_md_and_the_runbook(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    pull = agent_pull(5, 3, "agent/issue-1201")
    commits = {5: [commit("Tighten the wording"), commit("Rename the helper")]}
    selection = gate(FakeRepo(closed_pulls=[pull], commits=commits).client(), root)
    assert selection.selected == "AGENTS.md"
    assert selection.signals == 2
    # The same commits count for the implementer's runbook too: one more signal tips it.
    finding = "- **concerns** `docs/agents/implementer-queue.md`: stale."
    client = FakeRepo(
        closed_pulls=[pull, reviewed_pull(6, 4)], commits=commits, comments={6: [sticky(finding)]}
    ).client()
    selection = gate(client, root)
    assert selection.selected == "docs/agents/implementer-queue.md"
    assert selection.signals == 3


def test_a_maintainer_commit_citing_a_file_counts_for_that_file_on_any_agent_branch(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    closed = [agent_pull(5, 3, "agent/issue-1201"), agent_pull(6, 4, "agent/retro-795")]
    commits = {
        5: [commit("Drop the stale rule from docs/agents/b.md")],
        6: [commit("Per docs/agents/b.md, keep one copy"), commit("Uncited, so context only")],
    }
    selection = gate(FakeRepo(closed_pulls=closed, commits=commits).client(), root)
    assert selection.selected == "docs/agents/b.md"
    assert selection.signals == 2


def test_other_commits_are_ignored(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    closed = [
        agent_pull(5, 3, "agent/issue-1201"),  # merged before the watermark
        agent_pull(6, 4, "agent/issue-1202"),
        agent_pull(7, 5, "agent/issue-1203", repo="someone/agents"),  # a fork
        agent_pull(8, 6, "feature/docs"),  # not an agent branch
    ]
    closed[1]["labels"].append({"name": consolidation_gate.CONSOLIDATION_DONE})
    events = {6: [(consolidation_gate.CONSOLIDATION_DONE, after(3) + timedelta(minutes=1))]}
    commits = {
        5: [commit("Maintainer fix before the watermark")],
        6: [
            commit("The implementer's commit", login="claude[bot]"),
            commit("A contributor's commit", login="drive-by"),
            commit("An unlinked author", login=None),
            commit("Merge branch 'main' into agent/issue-1202", parents=2),
        ],
        7: [commit("Maintainer commit on a fork")],
        8: [commit("Maintainer commit on a human branch")],
    }
    client = FakeRepo(closed_pulls=closed, commits=commits, label_events=events).client()
    assert gate(client, root).selected is None


# --- Skills and the context --------------------------------------------------


def test_a_signal_naming_a_skill_counts_for_its_skill_file(tmp_path):
    files = {**CLEAN, "skills/tdd/SKILL.md": "Red, then green.\n"}
    root = write_tree(tmp_path, {**files, ".github/protected-skills.txt": "tldr\n"})
    finding = "- **concerns**: the tdd skill and the `tdd` skill say it twice."
    client = FakeRepo(closed_pulls=[reviewed_pull(5, 3)], comments={5: [sticky(finding)]}).client()
    checkout = Checkout(root, (*CANDIDATES, "skills/"))
    selection = consolidation_gate.run_gate(client, REPO, checkout, TODAY)
    assert selection.selected == "skills/tdd/SKILL.md"
    assert selection.signals == 1


def test_the_context_shows_the_new_signals_by_trusted_authors_only(tmp_path):
    root = write_tree(tmp_path, CLEAN)
    pull = agent_pull(5, 3, "agent/issue-1201")
    pull["labels"] = [{"name": "review:concerns"}]
    comments = {
        5: [
            sticky("- **concerns**: Finding by the bot."),
            sticky("- **concerns**: Finding quoted by an outsider.", login="outsider"),
            cited_rework(1, "Round fixed by the bot."),
            {**cited_rework(2, "Round faked by an outsider."), "user": {"login": "outsider"}},
        ]
    }
    commits = {5: [commit("Maintainer fix."), commit("Contributor fix.", login="drive-by")]}
    client = FakeRepo(closed_pulls=[pull], comments=comments, commits=commits).client()
    text = consolidation_gate.build_context(
        client, REPO, root=root, file=REVIEW_PROMPT, since=FLOOR
    )
    attributed, other = text.split("## Other signals")
    assert "Finding by the bot." in attributed
    assert "Round fixed by the bot." in attributed
    assert "Maintainer fix." in other
    for untrusted in ("outsider", "Contributor fix."):
        assert untrusted not in text


# --- Comment reads -----------------------------------------------------------


def test_collect_signals_reads_each_pull_comment_thread_once(tmp_path):
    """Review findings, Rework rounds and Retro pulls share one read per thread (#1391)."""
    retro = api_pull(7, merged_at=after(5), head=Branch("agent/retro-7"))
    retro["author_association"] = "OWNER"
    closed = [reviewed_pull(5, 3), api_pull(6, merged_at=after(4)), retro]
    comments = {
        5: [sticky("- Stale wording in AGENTS.md."), rework(1)],
        6: [rework(1), rework(2)],
        7: [comment("Maintainer note on the retro.", "fabiandistler", "OWNER")],
    }
    client = FakeRepo(closed_pulls=closed, comments=comments).client()
    view = GateView(REPO, tuple(CANDIDATES), FLOOR, tuple(closed))

    signals = collect_signals(client, view, SIGNAL_SOURCES)

    comment_reads = [e for e in client.requests if e.startswith("GET ") and e.endswith("/comments")]
    paths = [f"GET /repos/{REPO}/issues/{number}/comments" for number in (5, 6, 7)]
    assert sorted(comment_reads) == paths
    uncached = [
        signal
        for source in SIGNAL_SOURCES
        for signal in source(
            FakeRepo(closed_pulls=closed, comments=comments).client(),
            GateView(REPO, tuple(CANDIDATES), FLOOR, tuple(closed)),
        )
    ]
    assert signals == uncached
    assert {signal.kind for signal in signals} == {
        "merged Retro pull request",
        "review finding",
        "Rework round",
    }


def test_a_new_view_reads_the_comment_threads_again():
    """The cache lives on the per-run view, not in the module."""
    closed = [reviewed_pull(5, 3)]
    client = FakeRepo(closed_pulls=closed, comments={5: [sticky("- A finding.")]}).client()
    for _ in range(2):
        view = GateView(REPO, tuple(CANDIDATES), FLOOR, tuple(closed))
        collect_signals(client, view, SIGNAL_SOURCES)
    path = f"GET /repos/{REPO}/issues/5/comments"
    assert client.requests.count(path) == 2


def test_a_passing_review_with_only_inline_findings_still_attributes_its_signal(tmp_path):
    path = "docs/agents/b.md"
    diff = f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-old\n+new"
    context = make_context(diff=diff, files=[file_entry(path)])
    review = make_review(findings=[{"path": path, "line": 1, "message": "Clarify the rule."}])
    sticky_body = comment_action(pr_plan.plan_publish(context, make_assessment(), review))["body"]
    client = FakeRepo(
        closed_pulls=[reviewed_pull(5, 3, verdict="review:pass")],
        comments={5: [comment(sticky_body, WORKFLOW_BOT_LOGIN)]},
    ).client()
    selection = gate(client, write_tree(tmp_path, CLEAN))
    assert selection.selected == path
    assert selection.signals == 1
