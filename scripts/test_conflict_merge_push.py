"""The merge-and-push CLI over a throwaway repository with a local bare remote (spec #1461).

Seam 2 of the Conflict merge spec: ``classify``, ``push`` and ``give-up`` run in
a clone of a bare remote, with a fake client for the re-read of the pull
request. Each refusal leaves the remote's branch where it was.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import conflict_merge_push as cmp
import pr_github_client
import pytest

SCRIPT = Path(__file__).resolve().parent / "conflict_merge_push.py"
REPO = "fabiandistler/agents"
PR = 42
BRANCH = "agent/issue-7"
CONFLICTED = "notes.txt"
RESOLVED = "notes: both sides kept\n"
# Pull request text that must never reach a log line.
TITLE = "Pull request title that must stay out of the log"


def _git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(  # noqa: S603 -- fixed argv built by the test.
        ["git", *args],  # noqa: S607 -- git resolves from PATH.
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.strip()


def _bare(remote: Path, *args: str) -> str:
    return _git(remote.parent, "--git-dir", str(remote), *args)


def _commit(cwd: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        (cwd / name).parent.mkdir(parents=True, exist_ok=True)
        (cwd / name).write_text(text, encoding="utf-8")
    _git(cwd, "add", "-A")
    _git(cwd, "commit", "-qm", message)
    return _git(cwd, "rev-parse", "HEAD")


@dataclass
class Checkout:
    """The clone on the pull request's branch, its bare remote, and the gate's two commits."""

    root: Path
    remote: Path
    clone: Path
    head: str
    main: str
    work_dir: Path
    check: Path

    def remote_tip(self) -> str:
        return _bare(self.remote, "rev-parse", f"refs/heads/{BRANCH}")

    def outcome(self) -> dict | None:
        path = self.work_dir / cmp.OUTCOME_FILE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def classify(self, head: str | None = None) -> int:
        return cmp.main(
            [
                "classify",
                *("--work-dir", str(self.work_dir), "--repo", REPO, "--pr", str(PR)),
                *("--branch", BRANCH, "--head", head or self.head, "--main", self.main),
                *("--check-script", str(self.check)),
            ]
        )

    def start_merge(self) -> None:
        """The plain step after the setup command: the merge the model resolves."""
        completed = subprocess.run(  # noqa: S603 -- fixed argv built by the test.
            ["git", "merge", "--no-ff", "--no-commit", self.main],  # noqa: S607
            cwd=self.clone,
            capture_output=True,
            check=False,
        )
        assert completed.returncode == 1  # git stops at the conflict

    def resolve(self, text: str = RESOLVED) -> None:
        (self.clone / CONFLICTED).write_text(text, encoding="utf-8")

    def push(self, client: FakePull | None) -> int:
        return cmp.main(["push", "--work-dir", str(self.work_dir)], client=client)

    def set_check(self, body: str) -> None:
        self.check.write_text(f"set -u\n{body}\n", encoding="utf-8")


@dataclass
class FakePull:
    """Serves the live pull request for the re-read before the push."""

    sha: str
    state: str = "open"
    draft: bool = False
    labels: list[str] = field(default_factory=list)
    ref: str = BRANCH
    failing: bool = False
    reads: list[str] = field(default_factory=list)

    def get(self, path: str, params: dict | None = None, accept: str | None = None):
        self.reads.append(path)
        if self.failing:
            raise pr_github_client.FetchError(f"GitHub API returned 502 for {path}", status=502)
        assert path == f"/repos/{REPO}/pulls/{PR}"
        payload = {
            "number": PR,
            "title": TITLE,
            "body": TITLE,
            "state": self.state,
            "draft": self.draft,
            "labels": [{"name": name} for name in self.labels],
            "head": {"ref": self.ref, "sha": self.sha},
        }
        return pr_github_client.Response(status=200, body=json.dumps(payload).encode("utf-8"))


def _checkout(tmp_path: Path, monkeypatch, main_files: dict[str, str]) -> Checkout:
    for name, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{name}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{name}", value)
    remote, seed, clone = tmp_path / "remote.git", tmp_path / "seed", tmp_path / "clone"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    _git(tmp_path, "init", "-q", "-b", "main", str(seed))
    _git(seed, "remote", "add", "origin", str(remote))
    base = {CONFLICTED: "notes: base\n", "other.txt": "other: base\n", ".gitignore": "*.log\n"}
    _commit(seed, base, "base")
    _git(seed, "switch", "-qc", BRANCH)
    head = _commit(seed, {CONFLICTED: "notes: branch\n"}, "branch work")
    _git(seed, "switch", "-q", "main")
    main = _commit(seed, main_files, "main work")
    _git(seed, "push", "-q", "origin", "main", BRANCH)
    _git(tmp_path, "clone", "-q", "-b", BRANCH, str(remote), str(clone))
    check = tmp_path / "check-command.sh"
    checkout = Checkout(tmp_path, remote, clone, head, main, tmp_path / "work", check)
    checkout.set_check("exit 0")
    monkeypatch.chdir(clone)
    return checkout


@pytest.fixture
def conflicted(tmp_path, monkeypatch) -> Checkout:
    """Main changed the branch's file and another one: one conflict, one clean merge."""
    return _checkout(
        tmp_path, monkeypatch, {CONFLICTED: "notes: main\n", "other.txt": "other: main\n"}
    )


@pytest.fixture
def resolved(conflicted) -> Checkout:
    """Classified, merged, and resolved by the model: ready for ``push``."""
    assert conflicted.classify() == cmp.EXIT_OK
    conflicted.start_merge()
    conflicted.resolve()
    return conflicted


def test_a_clean_merge_needs_no_model(tmp_path, monkeypatch, capsys):
    checkout = _checkout(tmp_path, monkeypatch, {"other.txt": "other: main\n"})
    assert checkout.classify() == cmp.EXIT_OK
    assert json.loads(capsys.readouterr().out)["outcome"] == cmp.CLEAN
    assert checkout.outcome() == {
        "outcome": cmp.CLEAN,
        "pull_request": PR,
        "head": checkout.head,
        "main": checkout.main,
    }
    assert checkout.remote_tip() == checkout.head


def test_a_moved_head_ends_before_the_merge(conflicted):
    assert conflicted.classify(head="f" * 40) == cmp.EXIT_OK
    assert conflicted.outcome()["outcome"] == cmp.MOVED
    assert not (conflicted.work_dir / cmp.STATE_FILE).exists()


def test_a_conflict_records_its_paths_for_the_model(conflicted, capsys):
    assert conflicted.classify() == cmp.EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"outcome": None, "paths": [CONFLICTED]}
    assert conflicted.outcome() is None
    stored = json.loads((conflicted.work_dir / cmp.STATE_FILE).read_text(encoding="utf-8"))
    assert (stored["paths"], stored["branch"], stored["head"]) == (
        [CONFLICTED],
        BRANCH,
        conflicted.head,
    )


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", ".claude/settings.json"])
def test_a_conflict_on_a_protected_path_is_unsure_before_any_model_run(tmp_path, monkeypatch, path):
    remote, seed = tmp_path / "remote.git", tmp_path / "seed"
    checkout = _checkout(tmp_path, monkeypatch, {CONFLICTED: "notes: main\n"})
    # Both sides add the protected file with different text.
    _git(seed, "switch", "-q", BRANCH)
    checkout.head = _commit(seed, {path: "branch\n"}, "branch protected")
    _git(seed, "switch", "-q", "main")
    checkout.main = _commit(seed, {path: "main\n"}, "main protected")
    _git(seed, "push", "-q", "origin", "main", BRANCH)
    _git(checkout.clone, "pull", "-q", "--ff-only")
    _git(checkout.clone, "fetch", "-q", str(remote), "main")
    assert checkout.classify() == cmp.EXIT_OK
    assert checkout.outcome() == {
        "outcome": cmp.UNSURE,
        "pull_request": PR,
        "head": checkout.head,
        "main": checkout.main,
        "category": cmp.PROTECTED_PATH,
        "paths": [path],
    }


def test_a_resolved_conflict_with_a_green_check_pushes_one_merge_commit(resolved, capsys):
    client = FakePull(sha=resolved.head)
    assert resolved.push(client) == cmp.EXIT_OK
    captured = capsys.readouterr()
    outcome = resolved.outcome()
    assert outcome["outcome"] == cmp.PUSHED
    tip = resolved.remote_tip()
    assert outcome["commit"] == tip
    parents = _bare(resolved.remote, "rev-list", "--parents", "-n", "1", tip).split()[1:]
    assert parents == [resolved.head, resolved.main]
    assert _bare(resolved.remote, "show", f"{tip}:{CONFLICTED}") + "\n" == RESOLVED
    assert _bare(resolved.remote, "show", f"{tip}:other.txt") == "other: main"
    assert _bare(resolved.remote, "log", "-1", "--format=%s", tip).startswith("Merge ")
    assert client.reads == [f"/repos/{REPO}/pulls/{PR}"]
    # The log names outcomes and SHAs, never file contents or pull request text.
    for text in (RESOLVED.strip(), "notes: main", TITLE):
        assert text not in captured.err + captured.out


def test_a_retry_after_a_fixed_marker_pushes(resolved, assert_exit_cause):
    resolved.resolve("<<<<<<< HEAD\nnotes: branch\n=======\nnotes: main\n>>>>>>> main\n")
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_RETRY)
    assert CONFLICTED in stderr and "notes: branch" not in stderr
    resolved.resolve()
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.PUSHED


def _edit_outside(checkout: Checkout) -> None:
    (checkout.clone / "other.txt").write_text("other: changed by the model\n", encoding="utf-8")


def _new_file(checkout: Checkout) -> None:
    (checkout.clone / "extra.txt").write_text("new\n", encoding="utf-8")


def _staged_outside(checkout: Checkout) -> None:
    _edit_outside(checkout)
    _git(checkout.clone, "add", "other.txt")
    _git(checkout.clone, "checkout", "--theirs", "--", "other.txt")


def _leftover_marker(checkout: Checkout) -> None:
    checkout.resolve("notes: kept\n>>>>>>> main\n")


@pytest.mark.parametrize(
    ("break_it", "path"),
    [
        (_edit_outside, "other.txt"),
        (_new_file, "extra.txt"),
        (_staged_outside, "other.txt"),
        (_leftover_marker, CONFLICTED),
    ],
)
def test_a_scope_or_marker_failure_names_the_path_and_pushes_nothing(
    resolved, assert_exit_cause, break_it, path
):
    break_it(resolved)
    stdout, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_RETRY)
    assert path in stderr
    assert json.loads(stdout) == {"outcome": None, "retry": 1, "paths": [path]}
    assert resolved.outcome() is None
    assert resolved.remote_tip() == resolved.head


def test_the_third_scope_failure_is_final(resolved, assert_exit_cause):
    _edit_outside(resolved)
    for retry in (1, 2):
        assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_RETRY)
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.OUT_OF_SCOPE
    assert resolved.outcome()["paths"] == ["other.txt"]
    assert resolved.remote_tip() == resolved.head
    # The run is decided: a fourth call records nothing more.
    assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_USAGE)


def _refuse(checkout: Checkout, message: str) -> None:
    hook = checkout.remote / "hooks" / "pre-receive"
    hook.write_text(f"#!/bin/sh\necho '{message}' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)


def _race(checkout: Checkout) -> None:
    """Another run pushed to the branch after the re-read: git refuses a non-fast-forward."""
    other = checkout.root / "other"
    _git(checkout.root, "clone", "-q", "-b", BRANCH, str(checkout.remote), str(other))
    _commit(other, {"race.txt": "race\n"}, "race")
    _git(other, "push", "-q", "origin", BRANCH)


WORKFLOW_REFUSAL = (
    "refusing to allow a GitHub App to create or update workflow "
    "`.github/workflows/ci.yml` without `workflows` permission"
)


@pytest.mark.parametrize(
    ("client_kwargs", "prepare", "outcome"),
    [
        ({"sha": "f" * 40}, None, cmp.MOVED),
        ({"ref": "agent/issue-8"}, None, cmp.MOVED),
        ({"state": "closed"}, None, cmp.CLOSED),
        ({"draft": True}, None, cmp.CLOSED),
        ({"labels": ["do-not-merge"]}, None, cmp.CLOSED),
        ({}, lambda c: c.set_check("exit 1"), cmp.CHECKS_RED),
        ({}, lambda c: _refuse(c, "protected branch"), cmp.PUSH_REFUSED),
        ({}, lambda c: _refuse(c, WORKFLOW_REFUSAL), cmp.WORKFLOW_PERMISSION),
    ],
)
def test_each_refusal_leaves_the_remote_unchanged_and_names_its_outcome(
    resolved, client_kwargs, prepare, outcome
):
    if prepare is not None:
        prepare(resolved)
    client = FakePull(**{"sha": resolved.head, **client_kwargs})
    assert resolved.push(client) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == outcome
    assert resolved.remote_tip() == resolved.head


def test_a_lost_race_is_a_refused_push_that_keeps_the_other_push(resolved):
    _race(resolved)
    raced = resolved.remote_tip()
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.PUSH_REFUSED
    assert resolved.remote_tip() == raced


def test_a_red_check_reads_no_pull_request(resolved):
    resolved.set_check("exit 1")
    client = FakePull(sha=resolved.head)
    assert resolved.push(client) == cmp.EXIT_OK
    assert client.reads == []
    assert (resolved.work_dir / cmp.CHECK_LOG).exists()


def test_a_check_that_rewrites_a_conflicted_path_runs_once_more(resolved):
    resolved.set_check(f"printf 'notes: formatted\\n' > {CONFLICTED}\necho run >> runs.log")
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.PUSHED
    assert (resolved.clone / "runs.log").read_text(encoding="utf-8") == "run\nrun\n"
    assert _bare(resolved.remote, "show", f"{resolved.remote_tip()}:{CONFLICTED}") == (
        "notes: formatted"
    )


@pytest.mark.parametrize(
    "body",
    [
        "printf 'other: rewritten\\n' > other.txt",  # outside the conflicted paths
        f"date +%N >> {CONFLICTED}",  # rewrites on every run
    ],
)
def test_a_check_that_keeps_rewriting_is_red(resolved, body):
    resolved.set_check(body)
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.CHECKS_RED
    assert resolved.remote_tip() == resolved.head


def test_give_up_records_unsure_with_its_category(resolved, capsys, assert_exit_cause):
    argv = ["give-up", "--work-dir", str(resolved.work_dir), "--category", "needs-context"]
    assert cmp.main(argv) == cmp.EXIT_OK
    assert json.loads(capsys.readouterr().out)["category"] == "needs-context"
    assert resolved.outcome()["outcome"] == cmp.UNSURE
    assert resolved.remote_tip() == resolved.head
    # Exactly one outcome file per run.
    assert_exit_cause(cmp.main(argv), cmp.EXIT_USAGE)
    assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_USAGE)
    assert resolved.outcome()["category"] == "needs-context"


def test_no_git_call_rebases_forces_or_pushes_elsewhere(resolved, monkeypatch):
    calls: list[tuple[str, ...]] = []
    real = cmp._git_status

    def recording(*args: str):
        calls.append(args)
        return real(*args)

    monkeypatch.setattr(cmp, "_git_status", recording)
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    flat = [arg for call in calls for arg in call]
    assert "rebase" not in flat
    assert not any(arg in ("-f", "--force", "--mirror", "--all", "--tags") for arg in flat)
    assert not any(arg.startswith(("--force", "+")) for arg in flat)
    pushes = [call for call in calls if call[0] == "push"]
    assert pushes == [
        ("push", "--porcelain", "--no-follow-tags", "origin", f"HEAD:refs/heads/{BRANCH}")
    ]
    assert "rebase" not in SCRIPT.read_text(encoding="utf-8").replace("none rebases", "")


def test_a_github_api_error_records_nothing(resolved, assert_exit_cause):
    _, stderr = assert_exit_cause(
        resolved.push(FakePull(sha=resolved.head, failing=True)), cmp.EXIT_FAILED
    )
    assert "GitHub API returned 502" in stderr
    assert resolved.outcome() is None
    assert resolved.remote_tip() == resolved.head


def test_a_missing_token_records_nothing(resolved, assert_exit_cause, monkeypatch):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    _, stderr = assert_exit_cause(resolved.push(None), cmp.EXIT_FAILED)
    assert "GH_TOKEN is not set" in stderr
    assert resolved.outcome() is None


def test_an_aborted_merge_is_a_broken_state(resolved, assert_exit_cause):
    _git(resolved.clone, "merge", "--abort")
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_FAILED)
    assert f"no merge of {resolved.main} is in progress" in stderr
    assert resolved.outcome() is None


def test_a_main_commit_git_does_not_know_is_a_git_failure(conflicted, assert_exit_cause):
    conflicted.main = "e" * 40
    _, stderr = assert_exit_cause(conflicted.classify(), cmp.EXIT_FAILED)
    assert "git rev-parse exited" in stderr


def test_push_without_a_classified_conflict_is_a_usage_error(conflicted, assert_exit_cause):
    _, stderr = assert_exit_cause(conflicted.push(FakePull(sha=conflicted.head)), cmp.EXIT_USAGE)
    assert cmp.STATE_FILE in stderr


def test_a_second_classify_is_a_usage_error(conflicted, assert_exit_cause):
    assert conflicted.classify() == cmp.EXIT_OK
    assert_exit_cause(conflicted.classify(), cmp.EXIT_USAGE)


@pytest.mark.parametrize(
    "extra",
    [
        ["--branch", "feat/x", "--head", "a" * 40, "--main", "b" * 40],
        ["--branch", BRANCH, "--head", "A" * 40, "--main", "b" * 40],
        ["--branch", BRANCH, "--head", "a" * 40, "--main", "main"],
    ],
)
def test_bad_arguments_are_a_usage_error(tmp_path, assert_exit_cause, extra):
    completed = subprocess.run(  # noqa: S603 -- a fixed interpreter and this repository's script.
        [
            sys.executable,
            str(SCRIPT),
            "classify",
            *("--work-dir", str(tmp_path / "work"), "--repo", REPO, "--pr", str(PR)),
            *extra,
            *("--check-script", "check.sh"),
        ],
        cwd=tmp_path,
        env={"PATH": os.environ.get("PATH", "")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert_exit_cause(completed, cmp.EXIT_USAGE)
    assert not (tmp_path / "work").exists()


def test_help_documents_subcommands_outcome_file_and_exit_codes():
    completed = subprocess.run(  # noqa: S603 -- a fixed interpreter and this repository's script.
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=True
    )
    for text in ("classify", "push", "give-up", "outcome file", "exit codes", *cmp.OUTCOMES):
        assert text in completed.stdout
    for code in (cmp.EXIT_FAILED, cmp.EXIT_USAGE, cmp.EXIT_RETRY):
        assert f"{code} " in completed.stdout
