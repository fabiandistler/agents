"""Fixture tests for release_publish.py: a checkout, its bare remote and the pushed range.

Run from the repo root with: uv run --with pytest pytest skills/release-pr/scripts/
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_release_state import BULLET, generic_files, git, make_repo, python_files, r_files

SCRIPT = Path(__file__).with_name("release_publish.py")
DYNAMIC = '[project]\nname = "demo"\ndynamic = ["version"]\n'


def out(repo, *args):
    return subprocess.run(  # noqa: S603 -- fixture Git commands use argv; no shell.
        ["git", "-C", str(repo), *args],  # noqa: S607 -- Git intentionally resolves from PATH.
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def push(repo, *refs):
    git(repo, "-c", "push.negotiate=false", "push", "-q", "origin", *refs)


def pushed_range(tmp_path, old, new, tag="v1.3.0"):
    """A checkout whose HEAD commit turns `old` files into `new`, pushed to a bare remote."""
    remote = tmp_path / "remote.git"
    tmp_path.mkdir(exist_ok=True)
    git(tmp_path, "init", "-q", "--bare", str(remote))
    repo = make_repo(tmp_path / "repo", old, tag=tag)
    before = out(repo, "rev-parse", "HEAD").strip()
    for name, content in new.items():
        (repo / name).write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-qm", "merge")
    git(repo, "remote", "add", "origin", str(remote))
    push(repo, "HEAD:refs/heads/main", "--tags")
    return repo, remote, before, out(repo, "rev-parse", "HEAD").strip()


def bump(tmp_path, files=python_files, version="1.4.0", body=BULLET, heading=None):
    new = files(version, heading or version, body)
    return pushed_range(tmp_path, files("1.3.0", "1.3.0", BULLET), new)


def snapshot(repo, remote):
    """The refs of both repositories and the checkout's status, to show nothing was written."""
    return out(repo, "for-each-ref"), out(repo, "status", "--porcelain"), out(remote, "show-ref")


def run(repo, before, sha, *args):
    return subprocess.run(  # noqa: S603 -- test invokes release_publish.py with argv, no shell.
        [sys.executable, str(SCRIPT), "--repo", str(repo), "--before", before, "--sha", sha, *args],
        capture_output=True,
        text=True,
        check=False,
    )


def plan(repo, before, sha):
    proc = run(repo, before, sha)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.parametrize(
    ("files", "version", "title", "prerelease"),
    [
        (r_files, "1.4.0", "demo 1.4.0", False),
        (python_files, "1.4.0", "demo 1.4.0", False),
        (python_files, "1.4.0rc1", "demo 1.4.0rc1", True),
        (generic_files, "1.4.0", "remote 1.4.0", False),
    ],
)
def test_version_bump_is_a_release_and_writes_nothing(tmp_path, files, version, title, prerelease):
    repo, remote, before, sha = bump(tmp_path, files, version)
    untouched = snapshot(repo, remote)
    data = plan(repo, before, sha)
    assert (data["outcome"], data["tag"], data["title"]) == ("release", f"v{version}", title)
    assert data["prerelease"] is prerelease
    assert data["notes"].startswith(BULLET)
    assert snapshot(repo, remote) == untouched


@pytest.mark.parametrize(
    ("files", "heading", "state"),
    [
        (r_files, "1.3.0", "released"),
        (python_files, "1.3.0", "released"),
        (generic_files, "1.3.0", "released"),
        (generic_files, "Unreleased", "development"),
    ],
)
def test_untouched_version_source_is_idle(tmp_path, files, heading, state):
    old = files("1.3.0", heading, BULLET)
    repo, _, before, sha = pushed_range(tmp_path, old, {"README.md": "# demo\n"})
    data = plan(repo, before, sha)
    assert (data["outcome"], data["state"]) == ("idle", state)
    assert "did not change" in data["reason"]


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ({"README.md": "a\n"}, {"README.md": "b\n"}, "no version source"),
        ({"pyproject.toml": DYNAMIC}, {"pyproject.toml": DYNAMIC + "# dep\n"}, "dynamic"),
        (
            python_files("1.4.0", "1.4.0", BULLET),
            {"pyproject.toml": '[project]\nname = "demo"\nversion = "1.4.0"\n# dep\n'},
            "already tagged",
        ),
    ],
)
@pytest.mark.parametrize("on_remote", [True, False])
def test_nothing_to_release_is_idle(tmp_path, old, new, reason, on_remote):
    repo, remote, before, sha = pushed_range(tmp_path, old, new, tag="v1.4.0")
    if not on_remote:
        git(remote, "tag", "-d", "v1.4.0")
    data = plan(repo, before, sha)
    assert data["outcome"] == "idle"
    assert reason in data["reason"]


def tag_on_remote(repo, at, keep_local=False):
    """Push an annotated v1.4.0 at `at`, as an earlier run or a person would have."""
    git(repo, "tag", "-a", "v1.4.0", "-m", "demo 1.4.0", at)
    push(repo, "v1.4.0")
    if not keep_local:
        git(repo, "tag", "-d", "v1.4.0")


@pytest.mark.parametrize("keep_local", [False, True])
def test_tag_at_sha_is_tagged(tmp_path, keep_local):
    repo, remote, before, sha = bump(tmp_path)
    tag_on_remote(repo, sha, keep_local=keep_local)
    untouched = snapshot(repo, remote)
    data = plan(repo, before, sha)
    assert (data["outcome"], data["tag"]) == ("tagged", "v1.4.0")
    assert data["notes"].startswith(BULLET)
    assert snapshot(repo, remote) == untouched


def test_tag_on_remote_at_another_commit_fails(tmp_path, assert_exit_cause):
    repo, remote, before, sha = bump(tmp_path)
    tag_on_remote(repo, before)
    untouched = snapshot(repo, remote)
    stdout, stderr = assert_exit_cause(run(repo, before, sha), 5)
    assert json.loads(stdout)["outcome"] == "fail"
    assert "v1.4.0 already exists on origin" in stderr
    assert snapshot(repo, remote) == untouched


@pytest.mark.parametrize(
    ("heading", "body", "cause"),
    [
        ("1.4.0", "", "top CHANGELOG.md heading 1.4.0 has no entries"),
        ("Unreleased", BULLET, "the state is development"),
        ("1.3.5", BULLET, "pyproject.toml says 1.4.0 but the top CHANGELOG.md heading says 1.3.5"),
        ("v1.4.0", BULLET, "the CHANGELOG.md section for 1.4.0 is empty"),
    ],
)
def test_unreleasable_bump_fails(tmp_path, assert_exit_cause, heading, body, cause):
    repo, _, before, sha = bump(tmp_path, heading=heading, body=body)
    stdout, stderr = assert_exit_cause(run(repo, before, sha), 3)
    assert json.loads(stdout)["outcome"] == "fail"
    assert cause in stderr


@pytest.mark.parametrize(
    ("args", "head", "cause"),
    [
        (("before", "before"), "sha", "HEAD is"),
        (("zeros", "sha"), "sha", "all zeros"),
        (("missing", "sha"), "sha", "not in the checkout's history"),
        (("sha", "before"), "before", "not an ancestor"),
    ],
)
def test_unreadable_range_fails(tmp_path, assert_exit_cause, args, head, cause):
    repo, _, before, sha = bump(tmp_path)
    commits = {"before": before, "sha": sha, "zeros": "0" * 40, "missing": "1" * 40}
    git(repo, "checkout", "-q", "--detach", commits[head])
    stdout, stderr = assert_exit_cause(run(repo, *(commits[name] for name in args)), 4)
    assert json.loads(stdout)["outcome"] == "fail"
    assert cause in stderr


@pytest.mark.parametrize(
    ("args", "cause"),
    [(("--before", "HEAD~1"), "full commit SHA"), (("--remote=--upload-pack=x",), "remote")],
)
def test_bad_input_is_a_usage_error(tmp_path, assert_exit_cause, args, cause):
    repo, _, before, sha = bump(tmp_path)
    stdout, stderr = assert_exit_cause(run(repo, before, sha, *args), 2)
    assert stdout == ""
    assert cause in stderr


def test_unreachable_remote_or_bad_marker_is_an_error(tmp_path, assert_exit_cause):
    repo, _, before, sha = bump(tmp_path)
    git(repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    assert "git ls-remote" in assert_exit_cause(run(repo, before, sha), 6)[1]
    bad = pushed_range(tmp_path / "bad", {"VERSION": "1.3.0\n"}, {"VERSION": "1.4\n"})
    assert "VERSION must hold exactly" in assert_exit_cause(run(bad[0], *bad[2:]), 6)[1]


def test_help_names_outcomes_and_exit_codes():
    proc = subprocess.run(  # noqa: S603 -- test invokes release_publish.py with argv, no shell.
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0
    assert "exit: 0 idle, release or tagged" in proc.stdout
