"""The Rework gate's writes against factory_github_fake: marker, findings file, handoff, stops."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest
import rework_gate
import rework_policy
from factory_github_fake import FakeGitHub
from factory_handoff import REVIEW_WORKFLOW
from pr_github_client import FetchError, GitHubClient
from rework_testkit import (
    HEAD,
    ISSUE,
    ISSUE_PATH,
    OTHER_HEAD,
    OWN_RUN,
    PERSON,
    PR,
    PR_COMMENTS,
    REPO,
    REVIEW_RUN,
    REWORK_DISPATCH,
    SLUG_BRANCH,
    THIRD_HEAD,
    add_rework_run,
    bodies,
    context,
    finding,
    gate_job,
    github,
    head,
    marker,
    pull,
    rest_comment,
    review,
    run,
    set_issue,
    slug_pull,
)
from test_rework_policy import STOP_CASES


def gate(fake: FakeGitHub, tmp_path: Path, review_payload: dict | None = None, **kwargs):
    return rework_gate.decide_rework(
        cast(GitHubClient, fake),
        REPO,
        REVIEW_RUN,
        review_payload or review(),
        kwargs.pop("context_payload", context()),
        own_run_id=OWN_RUN,
        findings_path=tmp_path / "rework" / "findings.json",
        write=kwargs.pop("write", True),
    )


def test_proceed_posts_the_round_marker_and_writes_the_findings_file(tmp_path):
    fake = github()
    decision = gate(fake, tmp_path)
    assert (decision.action, decision.round) == (rework_policy.PROCEED, 1)
    assert fake.writes() == [f"POST {PR_COMMENTS}"]
    assert bodies(fake) == [rework_policy.round_comment(1, HEAD)]
    handed = json.loads((tmp_path / "rework" / "findings.json").read_text(encoding="utf-8"))
    assert handed["findings"] == review()["findings"]
    assert handed["head_sha"] == HEAD and handed["branch"] == f"agent/issue-{ISSUE}"
    assert (handed["pull_request"], handed["issue"], handed["round"]) == (PR, ISSUE, 1)


def test_an_agent_branch_without_an_issue_proceeds_and_hands_off_by_comment_alone(tmp_path):
    fake = github(slug_pull())
    assert gate(fake, tmp_path).action == rework_policy.PROCEED
    handed = json.loads((tmp_path / "rework" / "findings.json").read_text(encoding="utf-8"))
    assert (handed["issue"], handed["branch"]) == (None, SLUG_BRANCH)
    fake = github(slug_pull(), comments=_two_rounds())
    assert gate(fake, tmp_path).action == rework_policy.HANDOFF
    assert fake.writes() == [f"POST {PR_COMMENTS}"]
    assert bodies(fake)[-1] == rework_policy.handoff_comment(HEAD)
    assert f"GET {ISSUE_PATH}" not in fake.requests


def test_a_dry_run_plans_without_writing(tmp_path):
    fake = github()
    assert gate(fake, tmp_path, write=False).action == rework_policy.PROCEED
    assert fake.writes() == []
    assert not (tmp_path / "rework" / "findings.json").exists()


def _fake_for(overrides: dict) -> tuple[FakeGitHub, dict, dict]:
    comments = [
        rest_comment(entry["body"], entry["author"]) for entry in overrides.get("comments", [])
    ]
    fake = github(overrides.get("pull"), comments=comments)
    if "run" in overrides:
        fake.runs[REVIEW_WORKFLOW] = [overrides["run"]]
    if "issue" in overrides:
        set_issue(fake, overrides["issue"])
    return fake, overrides.get("review", review()), overrides.get("context", context())


GATE_STOPS = {key: value for key, value in STOP_CASES.items() if value.get("issue", 0) is not None}


@pytest.mark.parametrize("overrides", GATE_STOPS.values(), ids=GATE_STOPS.keys())
def test_each_stop_writes_nothing_but_the_label_for_a_person(tmp_path, overrides):
    fake, review_payload, context_payload = _fake_for(overrides)
    decision = gate(fake, tmp_path, review_payload, context_payload=context_payload)
    assert decision.action == rework_policy.STOP
    assert fake.writes() == [f"POST /repos/{REPO}/issues/{PR}/labels"] * decision.needs_person
    assert not (tmp_path / "rework" / "findings.json").exists()


def test_a_verdict_without_findings_posts_no_marker(tmp_path):
    fake = github()
    decision = gate(fake, tmp_path, review(findings=[]))
    assert decision.action == rework_policy.STOP
    assert fake.writes() == []


def _earlier_run_working(fake: FakeGitHub) -> None:
    """An earlier run whose gate finished and whose model job still works."""
    add_rework_run(
        fake,
        OWN_RUN - 1,
        [
            gate_job(status="completed", started="2026-11-14T09:00:00Z"),
            gate_job("rework", status="in_progress"),
        ],
    )


def test_another_working_rework_run_stops_the_gate_and_queues_the_review_once(tmp_path):
    fake = github()
    _earlier_run_working(fake)
    assert gate(fake, tmp_path, write=False).action == rework_policy.STOP
    assert fake.writes() == []
    decision = gate(fake, tmp_path)
    assert (decision.action, decision.reason) == (
        rework_policy.STOP,
        "another rework run is working",
    )
    assert fake.writes() == [f"POST {PR_COMMENTS}"]
    assert bodies(fake) == [rework_policy.queued_comment(HEAD)]
    assert not (tmp_path / "rework" / "findings.json").exists()
    fake.requests.clear()
    assert gate(fake, tmp_path).action == rework_policy.STOP
    assert fake.writes() == [], "one queue comment per head"


def start_next(fake: FakeGitHub, write: bool = True) -> dict:
    return rework_gate.start_next(cast(GitHubClient, fake), REPO, OWN_RUN, "main", write=write)


def test_a_review_stopped_at_capacity_is_reworked_once_the_lock_frees(tmp_path):
    # PR #1222: gate run 47623090775 stopped its concerns while #1221's round 2
    # worked, and no later event started Rework for it (2026-12-06).
    fake = github()
    _earlier_run_working(fake)
    gate(fake, tmp_path)
    fake.requests.clear()
    assert start_next(fake) == {"action": "busy", "pull_request": None}
    assert fake.writes() == [], "the working run's own next job takes the queue over"
    fake.jobs[OWN_RUN - 1][1]["status"] = "completed"
    assert (start_next(fake, write=False), fake.writes()) == (
        {"action": "start", "pull_request": PR},
        [],
    )
    assert start_next(fake) == {"action": "start", "pull_request": PR}
    queue_comment = f"/repos/{REPO}/issues/comments/{fake.comments[PR][0]['id']}"
    assert fake.writes() == [f"PATCH {queue_comment}", f"POST {REWORK_DISPATCH}"]
    assert bodies(fake) == [rework_policy.started_comment(HEAD)]
    assert fake.dispatches == [{"workflow": "rework.yml", "ref": "main", "inputs": {"pr": str(PR)}}]
    # The dispatched run's gate takes the round; nothing is queued after it.
    assert gate(fake, tmp_path).round == 1
    fake.requests.clear()
    assert start_next(fake) == {"action": "empty", "pull_request": None}
    assert fake.writes() == []


def _queued() -> FakeGitHub:
    """A pull request whose review a capacity stop queued at its live head."""
    return github(comments=[rest_comment(rework_policy.queued_comment(HEAD))])


NO_LONGER_WAITING = {
    "newer head": lambda fake: fake.pulls.update({PR: pull(head=head(sha=OTHER_HEAD))}),
    "closed or merged": lambda fake: fake.pulls.update({PR: pull(state="closed")}),
    "pass verdict": lambda fake: fake.pulls.update({PR: pull(labels=[{"name": "review:pass"}])}),
    "round ran": lambda fake: fake.add_comment(PR, rest_comment(marker(1, HEAD))),
    "handed off": lambda fake: fake.add_comment(
        PR, rest_comment(rework_policy.handoff_comment(HEAD))
    ),
    "quoted by a person": lambda fake: fake.comments[PR][0].update(user=PERSON),
}


@pytest.mark.parametrize("change", NO_LONGER_WAITING.values(), ids=NO_LONGER_WAITING.keys())
def test_next_cancels_a_queued_review_that_no_longer_waits(change):
    fake = _queued()
    change(fake)
    assert start_next(fake) == {"action": "empty", "pull_request": None}
    assert fake.writes() == []


def test_a_failed_dispatch_puts_the_review_back_in_the_queue(monkeypatch, assert_exit_cause):
    fake = _queued()
    fake.refs.clear()
    monkeypatch.setattr(rework_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setenv("GITHUB_RUN_ID", str(OWN_RUN))
    code = rework_gate.main(["next", "--repo", REPO, "--ref", "main", "--write"])
    _, stderr = assert_exit_cause(code, rework_gate.EXIT_FAILED)
    assert f"GitHub API returned 422 for POST {REWORK_DISPATCH}" in stderr
    assert bodies(fake) == [rework_policy.queued_comment(HEAD)]


def _two_rounds() -> list[dict]:
    return [rest_comment(marker(1, OTHER_HEAD)), rest_comment(marker(2, THIRD_HEAD))]


def test_two_markers_hand_off_once_with_the_issue_swap(tmp_path):
    fake = github(comments=_two_rounds())
    decision = gate(fake, tmp_path)
    assert decision.action == rework_policy.HANDOFF
    assert fake.writes() == [
        f"POST {ISSUE_PATH}/labels",
        f"DELETE {ISSUE_PATH}/labels/ready-for-agent",
        f"POST {PR_COMMENTS}",
    ]
    assert fake.issues[ISSUE]["labels"] == ["ready-for-human"]
    assert bodies(fake)[-1] == rework_policy.handoff_comment(HEAD)
    assert not (tmp_path / "rework" / "findings.json").exists()


def test_a_failed_issue_swap_leaves_no_handoff_marker_so_a_rerun_hands_off(tmp_path):
    # The handoff marker makes a repeat a no-op, so it may only land once the
    # issue waits for a person; otherwise the issue would keep ready-for-agent.
    fake = github(comments=_two_rounds())
    label_add = f"POST {ISSUE_PATH}/labels"
    fake.failures[label_add] = FetchError(f"GitHub API returned 502 for {label_add}", status=502)
    with pytest.raises(FetchError):
        gate(fake, tmp_path)
    assert fake.writes() == [label_add]
    del fake.failures[label_add]
    fake.requests.clear()
    assert gate(fake, tmp_path).action == rework_policy.HANDOFF
    assert label_add in fake.writes()
    assert fake.issues[ISSUE]["labels"] == ["ready-for-human"]


def test_a_repeat_handoff_for_the_same_head_writes_nothing(tmp_path):
    fake = github(comments=_two_rounds())
    gate(fake, tmp_path)
    # Even with the label removed again by hand, the head's handoff marker holds.
    fake.requests.clear()
    decision = gate(fake, tmp_path)
    assert decision.action == rework_policy.STOP
    assert fake.writes() == []


def test_a_handoff_tolerates_a_ready_label_that_is_already_gone(tmp_path):
    fake = github(comments=_two_rounds())
    fake.issues[ISSUE]["labels"].clear()
    assert gate(fake, tmp_path).action == rework_policy.HANDOFF


def test_a_second_run_for_the_same_head_writes_nothing(tmp_path):
    fake = github()
    gate(fake, tmp_path)
    fake.requests.clear()
    assert gate(fake, tmp_path).action == rework_policy.STOP
    assert fake.writes() == []


@pytest.mark.parametrize(
    "pull_at",
    [
        lambda sha: pull(head=head(sha=sha)),
        lambda sha: slug_pull(head=head(ref=SLUG_BRANCH, sha=sha)),
    ],
    ids=["agent/issue-<n>", "agent/<name> without an issue"],
)
def test_a_rerun_of_a_reworked_head_stops_with_its_reason_and_spends_no_round(tmp_path, pull_at):
    # ADR-0027: round 1 on HEAD pushed nothing, a person adds review:rerun, and
    # the fresh review of the same head has findings again. The same holds on
    # every agent/ branch Rework serves, with or without an issue (ADR-0026).
    fake = github(pull_at(HEAD))
    assert gate(fake, tmp_path).round == 1
    fake.requests.clear()
    decision = gate(fake, tmp_path, review(findings=[finding("The body closes no issue")]))
    assert (decision.action, decision.reason) == (
        rework_policy.STOP,
        "a rework round already ran for this head; only a review of a new commit can start another",
    )
    assert fake.writes() == []
    # The review of a new commit still gets round 2: no loop, and the cap holds.
    fake.pulls[PR], fake.runs[REVIEW_WORKFLOW] = pull_at(OTHER_HEAD), [run(head_sha=OTHER_HEAD)]
    pushed = gate(
        fake, tmp_path, review(head_sha=OTHER_HEAD), context_payload=context(head_sha=OTHER_HEAD)
    )
    assert (pushed.action, pushed.round) == (rework_policy.PROCEED, 2)


REVIEWED = ["pr-context", "pr-review"]


def test_locate_takes_the_latest_successful_review_of_the_live_head():
    fake = github(
        review_runs=[
            {"id": 5, "conclusion": "success"},
            {"id": 8, "conclusion": "success"},
            {"id": 6, "conclusion": "success"},
        ],
        run_artifacts={5: REVIEWED, 8: REVIEWED, 6: REVIEWED},
    )
    assert rework_gate.locate_run(cast(GitHubClient, fake), REPO, PR) == 8


def test_locate_skips_a_newer_failed_run_and_a_newer_label_only_run():
    # A failed or cancelled review, and a run started by do-not-merge (which
    # skips the review and uploads no review artifact), must not shadow the review.
    fake = github(
        review_runs=[
            {"id": 5, "conclusion": "success"},
            {"id": 8, "conclusion": "failure"},
            {"id": 7, "conclusion": "cancelled"},
            {"id": 9, "conclusion": "success"},
        ],
        run_artifacts={5: REVIEWED, 8: REVIEWED, 7: REVIEWED, 9: []},
    )
    assert rework_gate.locate_run(cast(GitHubClient, fake), REPO, PR) == 5


def test_locate_takes_a_review_rerun_run_over_the_older_push_review():
    # A review:rerun run (6) uploads a review as a push run (5) does (ADR-0027);
    # a later do-not-merge run (7) uploads none.
    runs = [{"id": run_id, "conclusion": "success"} for run_id in (5, 6, 7)]
    fake = github(review_runs=runs, run_artifacts={5: REVIEWED, 6: REVIEWED, 7: []})
    assert rework_gate.locate_run(cast(GitHubClient, fake), REPO, PR) == 6


def test_locate_fails_when_no_successful_run_uploaded_a_review():
    fake = github(
        review_runs=[{"id": 8, "conclusion": "failure"}, {"id": 9, "conclusion": "success"}],
        run_artifacts={8: REVIEWED},
    )
    with pytest.raises(FetchError):
        rework_gate.locate_run(cast(GitHubClient, fake), REPO, PR)


def _cli_locate(monkeypatch, tmp_path, uploaded: list[str]) -> tuple[int, set[str], list]:
    fake = github(run_artifacts={REVIEW_RUN: uploaded})
    monkeypatch.setattr(rework_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    outputs = tmp_path / "outputs"
    arguments = ["locate", "--repo", REPO, "--run-id", str(REVIEW_RUN), "--outputs", str(outputs)]
    code = rework_gate.main(arguments)
    lines = set(outputs.read_text(encoding="utf-8").splitlines())
    return code, lines, fake.writes()


def test_cli_locate_stops_without_writes_when_the_run_uploaded_no_context(monkeypatch, tmp_path):
    # A run of the release job alone (human:released) uploads no artifact (#1278).
    code, lines, writes = _cli_locate(monkeypatch, tmp_path, [])
    assert code == rework_gate.EXIT_OK and writes == []
    assert {"action=stop", "reason=review run uploaded no context"} <= lines


def test_cli_locate_reads_a_run_that_uploaded_its_context(monkeypatch, tmp_path):
    code, lines, _ = _cli_locate(monkeypatch, tmp_path, ["pr-context"])
    assert code == rework_gate.EXIT_OK
    assert {f"run_id={REVIEW_RUN}", "action=read", "reason="} <= lines


def test_cli_decide_reports_and_writes_outputs(monkeypatch, tmp_path, capsys):
    fake = github()
    monkeypatch.setattr(rework_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setenv("GITHUB_RUN_ID", str(OWN_RUN))
    (tmp_path / "review.json").write_text(json.dumps(review()), encoding="utf-8")
    (tmp_path / "context.json").write_text(json.dumps(context()), encoding="utf-8")
    outputs = tmp_path / "outputs"
    code = rework_gate.main(
        [
            "decide",
            "--repo", REPO,
            "--run-id", str(REVIEW_RUN),
            "--review", str(tmp_path / "review.json"),
            "--context", str(tmp_path / "context.json"),
            "--findings", str(tmp_path / "findings.json"),
            "--outputs", str(outputs),
            "--write",
        ]
    )  # fmt: skip
    assert code == rework_gate.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert (report["action"], report["pull_request"], report["issue"], report["round"]) == (
        "proceed",
        PR,
        ISSUE,
        1,
    )
    lines = outputs.read_text(encoding="utf-8").splitlines()
    assert {"action=proceed", f"pull_request={PR}", f"issue={ISSUE}", "round=1"} <= set(lines)
    assert f"branch=agent/issue-{ISSUE}" in lines


def test_cli_stops_when_the_review_job_did_not_run(monkeypatch, tmp_path, capsys):
    fake = github()
    monkeypatch.setattr(rework_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setenv("GITHUB_RUN_ID", str(OWN_RUN))
    code = rework_gate.main(
        [
            "decide",
            "--repo", REPO,
            "--run-id", str(REVIEW_RUN),
            "--review", str(tmp_path / "absent.json"),
            "--context", str(tmp_path / "absent.json"),
            "--findings", str(tmp_path / "findings.json"),
        ]
    )  # fmt: skip
    assert code == rework_gate.EXIT_OK
    assert json.loads(capsys.readouterr().out)["action"] == "stop"
    assert fake.writes() == []


def test_cli_fails_on_a_malformed_artifact_without_writes(monkeypatch, tmp_path, assert_exit_cause):
    (tmp_path / "broken.json").write_text("not json", encoding="utf-8")
    fake = github()
    monkeypatch.setattr(rework_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setenv("GITHUB_RUN_ID", str(OWN_RUN))
    code = rework_gate.main(
        [
            "decide",
            "--repo", REPO,
            "--run-id", str(REVIEW_RUN),
            "--review", str(tmp_path / "broken.json"),
            "--context", str(tmp_path / "absent.json"),
            "--findings", str(tmp_path / "findings.json"),
        ]
    )  # fmt: skip
    stdout, stderr = assert_exit_cause(code, rework_gate.EXIT_FAILED)
    assert json.loads(stdout)["action"] == "failed"
    assert "artifact broken.json is missing or not JSON" in stderr
    assert fake.writes() == []


@pytest.mark.parametrize(
    "arguments",
    [
        ["locate", "--repo", REPO],
        ["locate", "--repo", "bad", "--pr", "1"],
        ["locate", "--repo", REPO, "--pr", "01"],
        ["locate", "--repo", REPO, "--pr", "\u0661"],
        ["decide"],
    ],
)
def test_cli_rejects_bad_usage(arguments, assert_exit_cause):
    with pytest.raises(SystemExit) as stopped:
        rework_gate.main(arguments)
    _, stderr = assert_exit_cause(stopped.value.code, rework_gate.EXIT_USAGE)
    assert "error:" in stderr


@pytest.mark.parametrize(
    ("flags", "cause"),
    [
        (["--pr=0", "--issue=", "--branch=agent/x"], "must be positive integers"),
        (["--pr=42", "--issue=", "--branch=feat/x"], "must be an agent branch"),
        (["--pr=42", "--issue=12", "--branch=agent/x"], "must be the one its branch names"),
    ],
)
def test_receive_refuses_a_gate_output_and_names_why(flags, cause, assert_exit_cause):
    code = rework_gate.main(["receive", "--round=1", *flags])
    _, stderr = assert_exit_cause(code, rework_gate.EXIT_FAILED)
    assert cause in stderr
