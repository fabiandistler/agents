"""The merge-and-push CLI over a throwaway repository with a local bare remote (spec #1461).

Seam 2 of the Conflict merge spec: ``classify``, ``submit``, ``give-up`` and
``bundle`` run in a clone of a bare remote, without GH_TOKEN; ``push-bundle``
runs in a directory outside the clone, with a fake client for the re-read of
the pull request and the comment. Each refusal leaves the remote's branch
where it was.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import conflict_merge_git
import conflict_merge_push as cmp
import pr_github_client
import pytest

SCRIPT = Path(__file__).resolve().parent / "conflict_merge_push.py"
GIT_MODULE = SCRIPT.with_name("conflict_merge_git.py")
REPO = "fabiandistler/agents"
PR = 42
BRANCH = "agent/issue-7"
CONFLICTED = "notes.txt"
RESOLVED = "notes: both sides kept\n"
HOW = "kept the branch's line and main's line"
# Pull request text that must never reach a log line.
TITLE = "Pull request title that must stay out of the log"
PUSH_TOKEN = "token-for-the-push-job"  # noqa: S105 -- a fake for the tests.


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
class FakePull:
    """Serves the live pull request for push-bundle's re-read and records the comment."""

    sha: str
    state: str = "open"
    draft: bool = False
    labels: list[str] = field(default_factory=list)
    ref: str = BRANCH
    failing: bool = False
    comment_fails: bool = False
    reads: list[str] = field(default_factory=list)
    posts: list[tuple[str, dict]] = field(default_factory=list)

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

    def post(self, path: str, payload: dict):
        self.posts.append((path, payload))
        if self.comment_fails:
            raise pr_github_client.FetchError(f"GitHub API returned 502 for {path}", status=502)
        return pr_github_client.Response(status=201, body=b"{}")


@dataclass
class Checkout:
    """The clone on the pull request's branch, its bare remote, and the gate's two commits."""

    root: Path
    remote: Path
    clone: Path
    head: str
    main: str
    work_dir: Path
    check: str

    def remote_tip(self) -> str:
        return _bare(self.remote, "rev-parse", f"refs/heads/{BRANCH}")

    def outcome(self) -> dict | None:
        path = self.work_dir / cmp.OUTCOME_FILE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def target(self, head: str | None = None) -> list[str]:
        return [
            *("--work-dir", str(self.work_dir), "--repo", REPO, "--pr", str(PR)),
            *("--branch", BRANCH, "--head", head or self.head, "--main", self.main),
        ]

    def classify(self, head: str | None = None) -> int:
        return cmp.main(["classify", *self.target(head)])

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

    def submit(self, *resolutions: tuple[str, str]) -> int:
        """The model's call: it checks and stages the resolution and records it."""
        pairs = resolutions or ((CONFLICTED, HOW),)
        notes = [arg for path, how in pairs for arg in ("--resolution", path, how)]
        return cmp.main(["submit", "--work-dir", str(self.work_dir), *notes])

    def bundle(self) -> int:
        """The plain step after the model's turn: checks, runs the check command, commits."""
        work_dir = str(self.work_dir)
        return cmp.main(["bundle", "--work-dir", work_dir, f"--check-command={self.check}"])

    def push_bundle(self, client: FakePull | None) -> int:
        return cmp.main(["push-bundle", *self.target()], client=client)

    def set_check(self, body: str) -> None:
        self.check = f"set -u\n{body}\n"


def _checkout(tmp_path: Path, monkeypatch, main_files: dict[str, str]) -> Checkout:
    for name, value in (("NAME", "t"), ("EMAIL", "t@t")):
        monkeypatch.setenv(f"GIT_AUTHOR_{name}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{name}", value)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    # push-bundle's https://github.com/<repo> is this bare remote.
    monkeypatch.setattr(conflict_merge_git, "GITHUB", f"{tmp_path}/")
    remote, seed, clone = tmp_path / REPO, tmp_path / "seed", tmp_path / "clone"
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
    checkout = Checkout(tmp_path, remote, clone, head, main, tmp_path / "work", "exit 0")
    monkeypatch.chdir(clone)
    return checkout


def conflicted_checkout(tmp_path: Path, monkeypatch) -> Checkout:
    """Main changed the branch's file and another one: one conflict, one clean merge."""
    return _checkout(
        tmp_path, monkeypatch, {CONFLICTED: "notes: main\n", "other.txt": "other: main\n"}
    )


def resolve_checkout(checkout: Checkout) -> Checkout:
    """Classified, merged, and resolved by the model: ready for ``submit``."""
    assert checkout.classify() == cmp.EXIT_OK
    checkout.start_merge()
    checkout.resolve()
    return checkout


def submit_checkout(checkout: Checkout) -> Checkout:
    """Resolved and submitted by the model: ready for the plain step's ``bundle``."""
    assert resolve_checkout(checkout).submit() == cmp.EXIT_OK
    return checkout


@pytest.fixture
def conflicted(tmp_path, monkeypatch) -> Checkout:
    return conflicted_checkout(tmp_path, monkeypatch)


@pytest.fixture
def resolved(conflicted) -> Checkout:
    return resolve_checkout(conflicted)


@pytest.fixture
def submitted(conflicted) -> Checkout:
    return submit_checkout(conflicted)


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


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", ".claude/settings.json"])
def test_a_conflict_on_a_protected_path_is_unsure_before_any_model_run(tmp_path, monkeypatch, path):
    seed = tmp_path / "seed"
    checkout = _checkout(tmp_path, monkeypatch, {CONFLICTED: "notes: main\n"})
    # Both sides add the protected file with different text.
    _git(seed, "switch", "-q", BRANCH)
    checkout.head = _commit(seed, {path: "branch\n"}, "branch protected")
    _git(seed, "switch", "-q", "main")
    checkout.main = _commit(seed, {path: "main\n"}, "main protected")
    _git(seed, "push", "-q", "origin", "main", BRANCH)
    _git(checkout.clone, "pull", "-q", "--ff-only")
    _git(checkout.clone, "fetch", "-q", "origin", "main")
    assert checkout.classify() == cmp.EXIT_OK
    assert checkout.outcome() == {
        "outcome": cmp.UNSURE,
        "pull_request": PR,
        "head": checkout.head,
        "main": checkout.main,
        "category": cmp.PROTECTED_PATH,
        "paths": [path],
    }


def test_a_resolved_conflict_with_a_green_check_bundles_one_merge_commit(resolved, capsys):
    assert resolved.submit() == cmp.EXIT_OK
    assert resolved.bundle() == cmp.EXIT_OK
    captured = capsys.readouterr()
    outcome = resolved.outcome()
    assert outcome["outcome"] == cmp.READY
    assert outcome["resolutions"] == {CONFLICTED: HOW}
    bundle = str(resolved.work_dir / cmp.BUNDLE_FILE)
    assert _git(resolved.clone, "bundle", "list-heads", bundle).split() == [
        outcome["commit"],
        "HEAD",
    ]
    parents = _git(resolved.clone, "rev-list", "--parents", "-n", "1", outcome["commit"]).split()
    assert parents[1:] == [resolved.head, resolved.main]
    assert _git(resolved.clone, "log", "-1", "--format=%s").startswith("Merge ")
    # Nothing is pushed, and the log names outcomes and SHAs, never file contents.
    assert resolved.remote_tip() == resolved.head
    for text in (RESOLVED.strip(), "notes: main", HOW):
        assert text not in captured.err


def test_a_retry_after_a_fixed_marker_bundles(resolved, assert_exit_cause):
    resolved.resolve("<<<<<<< HEAD\nnotes: branch\n=======\nnotes: main\n>>>>>>> main\n")
    _, stderr = assert_exit_cause(resolved.submit(), cmp.EXIT_RETRY)
    assert CONFLICTED in stderr and "notes: branch" not in stderr
    resolved.resolve()
    assert resolved.submit() == cmp.EXIT_OK
    assert resolved.bundle() == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.READY


def edit_outside(checkout: Checkout) -> None:
    (checkout.clone / "other.txt").write_text("other: changed by the model\n", encoding="utf-8")


def _new_file(checkout: Checkout) -> None:
    (checkout.clone / "extra.txt").write_text("new\n", encoding="utf-8")


def _staged_outside(checkout: Checkout) -> None:
    edit_outside(checkout)
    _git(checkout.clone, "add", "other.txt")
    _git(checkout.clone, "checkout", "--theirs", "--", "other.txt")


def _leftover_marker(checkout: Checkout) -> None:
    checkout.resolve("notes: kept\n>>>>>>> main\n")


@pytest.mark.parametrize(
    ("break_it", "path"),
    [
        (edit_outside, "other.txt"),
        (_new_file, "extra.txt"),
        (_staged_outside, "other.txt"),
        (_leftover_marker, CONFLICTED),
    ],
)
def test_a_scope_or_marker_failure_names_the_path_and_bundles_nothing(
    resolved, assert_exit_cause, break_it, path
):
    break_it(resolved)
    stdout, stderr = assert_exit_cause(resolved.submit(), cmp.EXIT_RETRY)
    assert path in stderr
    assert json.loads(stdout) == {"outcome": None, "retry": 1, "paths": [path]}
    assert resolved.outcome() is None
    assert not (resolved.work_dir / cmp.RESOLUTION_FILE).exists()
    assert not (resolved.work_dir / cmp.BUNDLE_FILE).exists()


def test_the_third_scope_failure_is_final(resolved, assert_exit_cause):
    edit_outside(resolved)
    for _ in (1, 2):
        assert_exit_cause(resolved.submit(), cmp.EXIT_RETRY)
    assert resolved.submit() == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.OUT_OF_SCOPE
    assert resolved.outcome()["paths"] == ["other.txt"]
    # The run is decided: a fourth call records nothing more.
    assert_exit_cause(resolved.submit(), cmp.EXIT_USAGE)


def test_a_red_check_is_final_and_bundles_nothing(submitted):
    submitted.set_check("exit 1")
    assert submitted.bundle() == cmp.EXIT_OK
    assert submitted.outcome()["outcome"] == cmp.CHECKS_RED
    # The reason goes to the outcome file, which the run summary reads.
    assert submitted.outcome()["check"] == "the check script exited 1"
    assert (submitted.work_dir / cmp.CHECK_LOG).exists()
    assert not (submitted.work_dir / cmp.BUNDLE_FILE).exists()


def test_a_check_that_rewrites_a_conflicted_path_runs_once_more(submitted):
    submitted.set_check(f"printf 'notes: formatted\\n' > {CONFLICTED}\necho run >> runs.log")
    assert submitted.bundle() == cmp.EXIT_OK
    assert submitted.outcome()["outcome"] == cmp.READY
    assert (submitted.clone / "runs.log").read_text(encoding="utf-8") == "run\nrun\n"
    assert _git(submitted.clone, "show", f"HEAD:{CONFLICTED}") == "notes: formatted"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        # outside the conflicted paths
        ("printf 'other: rewritten\\n' > other.txt", "changed other.txt"),
        (
            "printf 'other: staged\\n' > other.txt\ngit add other.txt\ngit checkout -- other.txt",
            "changed other.txt",
        ),
        ("printf 'new\\n' > extra.txt", "changed extra.txt"),  # a new untracked file
        (f"date +%N >> {CONFLICTED}", f"rewrote {CONFLICTED}"),  # rewrites on every run
    ],
)
def test_a_check_that_keeps_rewriting_is_red(submitted, body, reason):
    submitted.set_check(body)
    assert submitted.bundle() == cmp.EXIT_OK
    assert submitted.outcome()["outcome"] == cmp.CHECKS_RED
    assert submitted.outcome()["check"] == f"the check script {reason}"


@pytest.mark.parametrize("step", [Checkout.submit, Checkout.bundle])
def test_an_aborted_merge_is_a_broken_state(resolved, assert_exit_cause, step):
    if step is Checkout.bundle:
        assert resolved.submit() == cmp.EXIT_OK
    _git(resolved.clone, "merge", "--abort")
    _, stderr = assert_exit_cause(step(resolved), cmp.EXIT_FAILED)
    assert f"no merge of {resolved.main} is in progress" in stderr
    assert resolved.outcome() is None


def test_a_main_commit_git_does_not_know_is_a_git_failure(conflicted, assert_exit_cause):
    conflicted.main = "e" * 40
    _, stderr = assert_exit_cause(conflicted.classify(), cmp.EXIT_FAILED)
    assert "git rev-parse exited" in stderr


@pytest.mark.parametrize("planted", ["hooks", "custom-hooks"])
def test_no_hook_of_the_checkout_runs_on_commit(submitted, planted):
    hooks = submitted.clone / ".git" / planted
    hooks.mkdir(exist_ok=True)
    ran = submitted.root / "hook-ran"
    for name in ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit"):
        hook = hooks / name
        hook.write_text(f"#!/bin/sh\necho {name} >> {ran}\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
    if planted == "custom-hooks":
        _git(submitted.clone, "config", "core.hooksPath", str(hooks))
    assert submitted.bundle() == cmp.EXIT_OK
    assert submitted.outcome()["outcome"] == cmp.READY
    assert not ran.exists()
