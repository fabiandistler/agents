"""The Conflict merge gate's `plan` over `factory_github_fake`: scope, lazy mergeability, exits."""

from __future__ import annotations

import json

import conflict_merge_gate
import conflict_merge_policy as policy
import pytest
from conflict_merge_gate_testkit import (
    CONFLICTED,
    MAIN,
    PR,
    PULLS_PATH,
    REPO,
    REPO_PATH,
    UNKNOWN,
    Clock,
    cli,
    decisions,
    gate_github,
    pull,
    run_plan,
    single_reads,
)
from pr_github_client import FetchError


@pytest.mark.parametrize("branch", ["agent/issue-42", "maintenance/weekly-2026", "claude/fix-x"])
def test_a_conflicted_bot_branch_is_fixed(branch):
    fake = gate_github(
        [pull(head={"ref": branch, "sha": "a" * 40, "repo": {"full_name": REPO}})],
        {PR: [CONFLICTED]},
    )
    assert decisions(run_plan(fake)) == {PR: (policy.FIX, "GitHub reports a merge conflict")}


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"draft": True}, "the pull request is a draft"),
        (
            {"head": {"ref": "agent/x", "sha": "a" * 40, "repo": {"full_name": "fork/agents"}}},
            "the head branch lives in another repository",
        ),
        (
            {"head": {"ref": "agent/x", "sha": "a" * 40, "repo": None}},
            "the head branch lives in another repository",
        ),
        (
            {"base": {"ref": "release", "repo": {"full_name": REPO}}},
            "the pull request does not target the default branch",
        ),
        (
            {"labels": [{"name": "do-not-merge"}]},
            "the pull request carries do-not-merge",
        ),
    ],
)
def test_each_scope_rule_skips_without_a_single_read(overrides, reason):
    fake = gate_github([pull(**overrides)], {PR: [CONFLICTED]})
    assert decisions(run_plan(fake)) == {PR: (policy.SKIP, reason)}
    assert single_reads(fake, PR) == 0


def test_a_named_pull_request_with_do_not_merge_is_skipped():
    # A single read, as with --pr, serves the labels GitHub holds on the issue.
    fake = gate_github([pull(labels=[{"name": "do-not-merge"}])], {PR: [CONFLICTED]})
    assert decisions(run_plan(fake, only=PR)) == {
        PR: (policy.SKIP, "the pull request carries do-not-merge")
    }


def test_a_closed_pull_request_is_skipped_without_a_mergeability_read():
    # Named, as with --pr: GitHub's open listing never holds a closed pull request.
    fake = gate_github([pull(state="closed")], {PR: [CONFLICTED]})
    assert decisions(run_plan(fake, only=PR)) == {PR: (policy.SKIP, "the pull request is not open")}
    assert single_reads(fake, PR) == 1


@pytest.mark.parametrize(
    "branch",
    [
        "feat/new-thing",
        "dependabot/pip/ruff-1.0",
        "agent/",
        "agent/-leading-dash",
        "agent/has space",
        "agent/semi;colon",
        "claude/$(id)",
        "maintenanceX/weekly",
    ],
)
def test_a_branch_outside_the_prefixes_or_with_unsafe_characters_is_skipped(branch):
    head = {"ref": branch, "sha": "a" * 40, "repo": {"full_name": REPO}}
    fake = gate_github([pull(head=head)], {PR: [CONFLICTED]})
    decision, reason = decisions(run_plan(fake))[PR]
    assert decision == policy.SKIP and "agent/, maintenance/ or claude/" in reason


def test_the_base_must_be_the_repositorys_default_branch():
    base = {"ref": "trunk", "repo": {"full_name": REPO}}
    fake = gate_github([pull(base=base)], {PR: [CONFLICTED]}, default_branch="trunk")
    assert decisions(run_plan(fake))[PR][0] == policy.FIX
    assert decisions(run_plan(gate_github(reads={PR: [CONFLICTED]}, default_branch="trunk")))[
        PR
    ] == (policy.SKIP, "the pull request does not target the default branch")


def test_null_then_a_conflict_is_fixed_after_a_reread():
    clock = Clock()
    fake = gate_github(reads={PR: [UNKNOWN, CONFLICTED]})
    assert decisions(run_plan(fake, clock))[PR][0] == policy.FIX
    assert single_reads(fake, PR) == 2
    assert clock.waits == [policy.REREAD_WAITS[0]] and clock.logged == []


def test_null_throughout_is_unknown_skipped_and_logged_after_five_rereads():
    clock = Clock()
    fake = gate_github(reads={PR: [UNKNOWN]})
    assert decisions(run_plan(fake, clock)) == {
        PR: (policy.SKIP, "GitHub's mergeability stayed unknown")
    }
    assert single_reads(fake, PR) == 6
    assert clock.waits == list(policy.REREAD_WAITS)
    assert sum(clock.waits) == 120 and clock.waits == sorted(clock.waits)
    assert clock.logged == [
        f"pull request #{PR}: mergeability unknown after the last read; skipped"
    ]


@pytest.mark.parametrize("state", ["clean", "behind", "blocked", "unstable", "dirty", "unknown"])
def test_mergeable_true_is_skipped_whatever_the_state(state):
    fake = gate_github(reads={PR: [{"mergeable": True, "mergeable_state": state}]})
    assert decisions(run_plan(fake)) == {PR: (policy.SKIP, "GitHub reports no merge conflict")}


@pytest.mark.parametrize("state", ["blocked", "behind", "unknown", None])
def test_mergeable_false_without_dirty_is_not_a_conflict(state):
    fake = gate_github(reads={PR: [{"mergeable": False, "mergeable_state": state}]})
    assert decisions(run_plan(fake))[PR][0] == policy.SKIP


def test_every_candidate_is_read_once_before_any_wait_and_only_nulls_are_reread():
    clock = Clock()
    fake = gate_github(
        [pull(7), pull(3), pull(5, draft=True)],
        {3: [UNKNOWN, UNKNOWN, CONFLICTED], 7: [{"mergeable": True}]},
    )
    report = run_plan(fake, clock)
    assert [entry["number"] for entry in report["pull_requests"]] == [3, 5, 7]
    assert decisions(report)[3][0] == policy.FIX
    assert (single_reads(fake, 3), single_reads(fake, 7), single_reads(fake, 5)) == (3, 1, 0)
    first_reads = [path for path in fake.requests if path.startswith(f"GET {PULLS_PATH}/")][:2]
    assert first_reads == [f"GET {PULLS_PATH}/7", f"GET {PULLS_PATH}/3"]
    assert clock.waits == list(policy.REREAD_WAITS[:2])


def test_no_candidate_means_no_wait_and_no_single_read():
    clock = Clock()
    fake = gate_github([])
    assert run_plan(fake, clock) == {
        "repository": REPO,
        "default_branch": "main",
        "main_sha": MAIN,
        "pull_requests": [],
        "fixes": [],
    }
    assert clock.waits == [] and fake.requests == [
        f"GET {path}" for path in (REPO_PATH, f"{REPO_PATH}/branches/main", PULLS_PATH)
    ]


def test_cli_plan_prints_the_decisions_and_writes_nothing(monkeypatch, capsys):
    fake = gate_github(
        [
            pull(),
            pull(8, head={"ref": "feat/x", "sha": "b" * 40, "repo": {"full_name": REPO}}),
        ],
        {PR: [UNKNOWN, CONFLICTED]},
    )
    code = cli(monkeypatch, fake, ["plan", "--repo", REPO])
    assert code == conflict_merge_gate.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["repository"] == REPO
    assert [(entry["number"], entry["decision"]) for entry in report["pull_requests"]] == [
        (8, "skip"),
        (PR, "fix"),
    ]


@pytest.mark.parametrize(
    ("named", "decided"),
    [
        (pull(8), ("fix", "GitHub reports a merge conflict")),
        (pull(8, state="closed"), ("skip", "the pull request is not open")),
    ],
)
def test_cli_plan_with_pr_decides_only_that_pull_request(monkeypatch, capsys, named, decided):
    fake = gate_github([pull(), named], {PR: [CONFLICTED], 8: [CONFLICTED]})
    code = cli(monkeypatch, fake, ["plan", "--repo", REPO, "--pr", "8"])
    assert code == conflict_merge_gate.EXIT_OK
    assert decisions(json.loads(capsys.readouterr().out)) == {8: decided}
    assert f"GET {PULLS_PATH}" not in fake.requests and single_reads(fake, PR) == 0


def test_cli_logs_an_unknown_pull_request_on_stderr(monkeypatch, capsys):
    code = cli(monkeypatch, gate_github(reads={PR: [UNKNOWN]}), ["plan", "--repo", REPO])
    assert code == conflict_merge_gate.EXIT_OK
    captured = capsys.readouterr()
    assert json.loads(captured.out)["pull_requests"][0]["decision"] == "skip"
    assert f"#{PR}: mergeability unknown" in captured.err


@pytest.mark.parametrize(
    ("failing", "status"),
    [(REPO_PATH, 404), (PULLS_PATH, 502), (f"{PULLS_PATH}/{PR}", 403)],
)
def test_cli_fails_on_a_github_api_error_naming_the_call_and_status(
    monkeypatch, assert_exit_cause, failing, status
):
    fake = gate_github()
    message = f"GitHub API returned {status} for GET {failing}"
    fake.failures[f"GET {failing}"] = FetchError(message, status=status)
    code = cli(monkeypatch, fake, ["plan", "--repo", REPO])
    stdout, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert json.loads(stdout)["action"] == "failed"
    assert f"{status} for GET {failing}" in stderr
    assert "secret pull request title" not in stderr + stdout


def test_cli_fails_on_a_malformed_pull_request_without_its_text(monkeypatch, assert_exit_cause):
    fake = gate_github([pull(number=0)])
    code = cli(monkeypatch, fake, ["plan", "--repo", REPO])
    stdout, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert f"GET {PULLS_PATH}" in stderr and "secret pull request title" not in stderr + stdout


def test_cli_fails_without_a_token(monkeypatch, assert_exit_cause):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    code = conflict_merge_gate.main(["plan", "--repo", REPO])
    _, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert "GITHUB_TOKEN is not set" in stderr


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["plan"],
        ["plan", "--repo", "not-a-repo"],
        ["decide"],
        ["plan", "--repo", REPO, "--write"],
        ["decide", "--repo", REPO, "--main", "C" * 40],
        ["decide", "--repo", REPO, "--main", "abc"],
        ["plan", "--repo", REPO, "--pr", "0"],
        ["plan", "--repo", REPO, "--pr", "8;id"],
    ],
)
def test_cli_rejects_bad_usage(arguments, assert_exit_cause):
    with pytest.raises(SystemExit) as stopped:
        conflict_merge_gate.main(arguments)
    _, stderr = assert_exit_cause(stopped.value.code, conflict_merge_gate.EXIT_USAGE)
    assert "error:" in stderr


def test_help_names_the_stdout_shape_exit_codes_and_examples(capsys):
    with pytest.raises(SystemExit) as stopped:
        conflict_merge_gate.main(["plan", "--help"])
    assert stopped.value.code == 0
    text = capsys.readouterr().out
    assert '"pull_requests": [{"number",' in text and '"decision", "reason"}]' in text
    assert "exit codes: 0 decided; 1 GitHub API error; 2 usage error." in text
    assert "conflict_merge_gate.py plan --repo owner/repo" in text
