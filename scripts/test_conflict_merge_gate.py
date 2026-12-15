"""The Conflict merge gate's `plan` over a routed fake API: scope, lazy mergeability, exits."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import cast

import conflict_merge_gate
import conflict_merge_policy as policy
import pr_github_client
import pytest
from pr_github_client import GitHubClient

REPO = "fabiandistler/agents"
PR = 42
REPO_PATH = f"/repos/{REPO}"
PULLS_PATH = f"/repos/{REPO}/pulls"
CONFLICTED = {"mergeable": False, "mergeable_state": "dirty"}
UNKNOWN = {"mergeable": None, "mergeable_state": "unknown"}


def pull(number: int = PR, **overrides: object) -> dict:
    payload = {
        "number": number,
        "state": "open",
        "draft": False,
        "title": "secret pull request title",
        "head": {"ref": f"agent/issue-{number}", "sha": "a" * 40, "repo": {"full_name": REPO}},
        "base": {"ref": "main", "repo": {"full_name": REPO}},
        "labels": [],
    }
    payload.update(overrides)
    return payload


def json_response(payload: object) -> pr_github_client.Response:
    return pr_github_client.Response(status=200, body=json.dumps(payload).encode("utf-8"))


@dataclass
class FakeGitHub:
    """Serves the open pull requests, and each one's single reads in turn (the last repeats)."""

    pulls: list[dict] = field(default_factory=lambda: [pull()])
    reads: dict[int, list[dict]] = field(default_factory=dict)
    default_branch: str = "main"
    errors: dict[str, int] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    def get(
        self, path: str, params: dict | None = None, accept: str | None = None
    ) -> pr_github_client.Response:
        self.calls.append(path)
        if path in self.errors:
            status = self.errors[path]
            raise pr_github_client.FetchError(
                f"GitHub API returned {status} for GET {path}", status=status
            )
        if path == REPO_PATH:
            return json_response({"default_branch": self.default_branch})
        if path == PULLS_PATH:
            assert (params or {}).get("state") == "open"
            return json_response(self.pulls if (params or {}).get("page") == 1 else [])
        number = int(path.rsplit("/", 1)[1])
        sequence = self.reads.get(number, [{"mergeable": True, "mergeable_state": "clean"}])
        state = sequence.pop(0) if len(sequence) > 1 else sequence[0]
        listed = next(item for item in self.pulls if item["number"] == number)
        return json_response({**listed, **state})

    def single_reads(self, number: int) -> int:
        return self.calls.count(f"{PULLS_PATH}/{number}")

    def post(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        raise AssertionError(f"plan wrote POST {path}")

    def patch(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        raise AssertionError(f"plan wrote PATCH {path}")

    def delete(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        raise AssertionError(f"plan wrote DELETE {path}")


@dataclass
class Clock:
    waits: list[float] = field(default_factory=list)
    logged: list[str] = field(default_factory=list)


def run_plan(fake: FakeGitHub, clock: Clock | None = None) -> dict:
    clock = clock or Clock()
    return conflict_merge_gate.plan(
        cast(GitHubClient, fake), REPO, sleep=clock.waits.append, log=clock.logged.append
    )


def decisions(report: dict) -> dict[int, tuple[str, str]]:
    return {
        entry["number"]: (entry["decision"], entry["reason"]) for entry in report["pull_requests"]
    }


@pytest.mark.parametrize("branch", ["agent/issue-42", "maintenance/weekly-2026", "claude/fix-x"])
def test_a_conflicted_bot_branch_is_fixed(branch):
    fake = FakeGitHub(
        pulls=[pull(head={"ref": branch, "sha": "a" * 40, "repo": {"full_name": REPO}})],
        reads={PR: [CONFLICTED]},
    )
    assert decisions(run_plan(fake)) == {PR: (policy.FIX, "GitHub reports a merge conflict")}


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"state": "closed"}, "the pull request is not open"),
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
    fake = FakeGitHub(pulls=[pull(**overrides)], reads={PR: [CONFLICTED]})
    assert decisions(run_plan(fake)) == {PR: (policy.SKIP, reason)}
    assert fake.single_reads(PR) == 0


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
    fake = FakeGitHub(pulls=[pull(head=head)], reads={PR: [CONFLICTED]})
    decision, reason = decisions(run_plan(fake))[PR]
    assert decision == policy.SKIP and "agent/, maintenance/ or claude/" in reason


def test_the_base_must_be_the_repositorys_default_branch():
    base = {"ref": "trunk", "repo": {"full_name": REPO}}
    fake = FakeGitHub(pulls=[pull(base=base)], reads={PR: [CONFLICTED]}, default_branch="trunk")
    assert decisions(run_plan(fake))[PR][0] == policy.FIX
    assert decisions(run_plan(FakeGitHub(reads={PR: [CONFLICTED]}, default_branch="trunk")))[
        PR
    ] == (policy.SKIP, "the pull request does not target the default branch")


def test_null_then_a_conflict_is_fixed_after_a_reread():
    clock = Clock()
    fake = FakeGitHub(reads={PR: [UNKNOWN, CONFLICTED]})
    assert decisions(run_plan(fake, clock))[PR][0] == policy.FIX
    assert fake.single_reads(PR) == 2
    assert clock.waits == [policy.REREAD_WAITS[0]] and clock.logged == []


def test_null_throughout_is_unknown_skipped_and_logged_after_five_rereads():
    clock = Clock()
    fake = FakeGitHub(reads={PR: [UNKNOWN]})
    assert decisions(run_plan(fake, clock)) == {
        PR: (policy.SKIP, "GitHub's mergeability stayed unknown")
    }
    assert fake.single_reads(PR) == 6
    assert clock.waits == list(policy.REREAD_WAITS)
    assert sum(clock.waits) == 120 and clock.waits == sorted(clock.waits)
    assert clock.logged == [
        f"pull request #{PR}: mergeability unknown after the last read; skipped"
    ]


@pytest.mark.parametrize("state", ["clean", "behind", "blocked", "unstable", "dirty", "unknown"])
def test_mergeable_true_is_skipped_whatever_the_state(state):
    fake = FakeGitHub(reads={PR: [{"mergeable": True, "mergeable_state": state}]})
    assert decisions(run_plan(fake)) == {PR: (policy.SKIP, "GitHub reports no merge conflict")}


@pytest.mark.parametrize("state", ["blocked", "behind", "unknown", None])
def test_mergeable_false_without_dirty_is_not_a_conflict(state):
    fake = FakeGitHub(reads={PR: [{"mergeable": False, "mergeable_state": state}]})
    assert decisions(run_plan(fake))[PR][0] == policy.SKIP


def test_every_candidate_is_read_once_before_any_wait_and_only_nulls_are_reread():
    clock = Clock()
    fake = FakeGitHub(
        pulls=[pull(7), pull(3), pull(5, draft=True)],
        reads={3: [UNKNOWN, UNKNOWN, CONFLICTED], 7: [{"mergeable": True}]},
    )
    report = run_plan(fake, clock)
    assert [entry["number"] for entry in report["pull_requests"]] == [3, 5, 7]
    assert decisions(report)[3][0] == policy.FIX
    assert (fake.single_reads(3), fake.single_reads(7), fake.single_reads(5)) == (3, 1, 0)
    first_reads = [path for path in fake.calls if path.startswith(f"{PULLS_PATH}/")][:2]
    assert first_reads == [f"{PULLS_PATH}/7", f"{PULLS_PATH}/3"]
    assert clock.waits == list(policy.REREAD_WAITS[:2])


def test_no_candidate_means_no_wait_and_no_single_read():
    clock = Clock()
    fake = FakeGitHub(pulls=[])
    assert run_plan(fake, clock) == {
        "repository": REPO,
        "default_branch": "main",
        "pull_requests": [],
    }
    assert clock.waits == [] and fake.calls == [REPO_PATH, PULLS_PATH]


def _cli(monkeypatch, fake: FakeGitHub, arguments: list[str]) -> int:
    monkeypatch.setattr(conflict_merge_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setattr(conflict_merge_gate.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    return conflict_merge_gate.main(arguments)


def test_cli_plan_prints_the_decisions_and_writes_nothing(monkeypatch, capsys):
    fake = FakeGitHub(
        pulls=[
            pull(),
            pull(8, head={"ref": "feat/x", "sha": "b" * 40, "repo": {"full_name": REPO}}),
        ],
        reads={PR: [UNKNOWN, CONFLICTED]},
    )
    code = _cli(monkeypatch, fake, ["plan", "--repo", REPO])
    assert code == conflict_merge_gate.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["repository"] == REPO
    assert [(entry["number"], entry["decision"]) for entry in report["pull_requests"]] == [
        (8, "skip"),
        (PR, "fix"),
    ]


def test_cli_logs_an_unknown_pull_request_on_stderr(monkeypatch, capsys):
    code = _cli(monkeypatch, FakeGitHub(reads={PR: [UNKNOWN]}), ["plan", "--repo", REPO])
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
    fake = FakeGitHub(errors={failing: status})
    code = _cli(monkeypatch, fake, ["plan", "--repo", REPO])
    stdout, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert json.loads(stdout)["action"] == "failed"
    assert f"{status} for GET {failing}" in stderr
    assert "secret pull request title" not in stderr + stdout


def test_cli_fails_on_a_malformed_pull_request_without_its_text(monkeypatch, assert_exit_cause):
    fake = FakeGitHub(pulls=[pull(number=0)])
    code = _cli(monkeypatch, fake, ["plan", "--repo", REPO])
    stdout, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert f"GET {PULLS_PATH}" in stderr and "secret pull request title" not in stderr + stdout


def test_cli_fails_without_a_token(monkeypatch, assert_exit_cause):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    code = conflict_merge_gate.main(["plan", "--repo", REPO])
    _, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert "GITHUB_TOKEN is not set" in stderr


@pytest.mark.parametrize(
    "arguments",
    [[], ["plan"], ["plan", "--repo", "not-a-repo"], ["decide", "--repo", REPO]],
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
