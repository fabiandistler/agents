"""Fixture tests for release_publish.py: a checkout, its bare remote and the pushed range.

Run from the repo root with: uv run --with pytest pytest skills/release-pr/scripts/
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_release_state import BULLET, generic_files, git, make_repo, python_files, r_files

SCRIPT = Path(__file__).with_name("release_publish.py")
DYNAMIC = '[project]\nname = "demo"\ndynamic = ["version"]\n'
# A fake gh that logs each call (with the notes file's text). `gh api` for the release
# answers from a `release` file beside it; without one it fails as gh does on a 404, with
# the error body on stdout, or with the text of an `error` file. It logs GH_REPO too.
# `gh api` for the runs answers from `runs.json`, a list of polls: page 1 starts the next
# poll, each poll's runs are paged by the query and get its head_sha unless they name one.
FAKE_GH = """
import json, os, pathlib, sys, urllib.parse
here, args = pathlib.Path(__file__).parent, sys.argv[1:]
call = {"argv": args, "repo": os.environ.get("GH_REPO")}
if args[:2] == ["release", "create"]:
    call["notes"] = pathlib.Path(args[args.index("--notes-file") + 1]).read_text()
with open(here / "calls.jsonl", "a") as log:
    log.write(json.dumps(call) + "\\n")
if args[0] == "api" and "/actions/runs?" in args[1]:
    query = dict(urllib.parse.parse_qsl(args[1].partition("?")[2]))
    count, polls = here / "polls", json.loads((here / "runs.json").read_text())
    done = (int(count.read_text()) if count.exists() else 0) + (query["page"] == "1")
    count.write_text(str(done))
    if done > len(polls):
        sys.exit("gh: no more scripted polls")
    runs = [{"head_sha": query["head_sha"], **run} for run in polls[done - 1]]
    size, page = int(query["per_page"]), int(query["page"])
    print(json.dumps({"workflow_runs": runs[size * (page - 1) : size * page]}))
    sys.exit()
if args[0] == "api" and not (here / "release").exists():
    print('{"message": "Not Found", "status": "404"}')
    error = here / "error"
    sys.exit(error.read_text() if error.exists() else "gh: Not Found (HTTP 404)")
tag = args[1].rsplit("/", 1)[1] if args[0] == "api" else args[2]
print("https://github.com/o/demo/releases/tag/" + tag)
"""
URL = "https://github.com/o/demo.git"
API = ["api", "repos/{owner}/{repo}/releases/tags/v1.4.0", "--jq", ".html_url"]


def runs_api(sha, page):
    return f"repos/{{owner}}/{{repo}}/actions/runs?head_sha={sha}&per_page=100&page={page}"


def wf(run_id, event="push", status="completed", conclusion="success"):
    """A workflow run as the runs API lists it."""
    url = f"https://github.com/o/demo/actions/runs/{run_id}"
    done = status == "completed"
    return {
        "id": run_id,
        "name": f"wf{run_id}",
        "event": event,
        "status": status,
        "conclusion": conclusion if done else None,
        "html_url": url,
    }


def script(bin_dir, *polls):
    """Script the runs API: each poll is the list of runs on the pushed commit."""
    (bin_dir / "runs.json").write_text(json.dumps(polls), encoding="utf-8")
    (bin_dir / "polls").unlink(missing_ok=True)


def fake_gh(tmp_path, monkeypatch):
    """Put the fake gh first on PATH, with one green push run, as run 7 of Actions."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    fake = bin_dir / "gh"
    fake.write_text(f"#!{sys.executable}{FAKE_GH}", encoding="utf-8")
    fake.chmod(0o755)
    script(bin_dir, [wf(1)])
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    return bin_dir


@pytest.fixture(autouse=True)
def gh(tmp_path, monkeypatch):
    return fake_gh(tmp_path, monkeypatch)


def calls(tmp_path):
    log = tmp_path / "bin" / "calls.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return [json.loads(line) for line in lines]


def summary(tmp_path):
    return (tmp_path / "summary.md").read_text(encoding="utf-8")


def out(repo, *args):
    return subprocess.run(  # noqa: S603 -- fixture Git commands use argv; no shell.
        ["git", "-C", str(repo), *args],  # noqa: S607 -- Git intentionally resolves from PATH.
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def bare(remote, *args):
    """Git in the bare remote, named by --git-dir: safe.bareRepository=explicit refuses -C."""
    return subprocess.run(  # noqa: S603 -- fixture Git commands use argv; no shell.
        ["git", f"--git-dir={remote}", *args],  # noqa: S607 -- Git resolves from PATH.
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
    # origin is configured as GitHub's URL; insteadOf sends git to the bare remote.
    git(repo, "remote", "add", "origin", URL)
    git(repo, "config", f"url.{remote}.insteadOf", URL)
    push(repo, "HEAD:refs/heads/main", "--tags")
    return repo, remote, before, out(repo, "rev-parse", "HEAD").strip()


def bump(tmp_path, files=python_files, version="1.4.0", body=BULLET, heading=None):
    new = files(version, heading or version, body)
    return pushed_range(tmp_path, files("1.3.0", "1.3.0", BULLET), new)


def snapshot(repo, remote):
    """The refs of both repositories and the checkout's status, to show nothing was written."""
    return out(repo, "for-each-ref"), out(repo, "status", "--porcelain"), bare(remote, "show-ref")


def run(repo, before, sha, *args):
    return subprocess.run(  # noqa: S603 -- test invokes release_publish.py with argv, no shell.
        [sys.executable, str(SCRIPT), "--repo", str(repo), "--before", before, "--sha", sha, *args],
        capture_output=True,
        text=True,
        check=False,
    )


def plan(repo, before, sha):
    proc = run(repo, before, sha, "--dry-run")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


RELEASES = pytest.mark.parametrize(
    ("files", "version", "title", "prerelease"),
    [
        (r_files, "1.4.0", "demo 1.4.0", False),
        (python_files, "1.4.0", "demo 1.4.0", False),
        (python_files, "1.4.0rc1", "demo 1.4.0rc1", True),
        (generic_files, "1.4.0", "remote 1.4.0", False),
    ],
)


@RELEASES
def test_dry_run_plans_a_release_and_writes_nothing(tmp_path, files, version, title, prerelease):
    repo, remote, before, sha = bump(tmp_path, files, version)
    untouched = snapshot(repo, remote)
    data = plan(repo, before, sha)
    assert (data["outcome"], data["tag"], data["title"]) == ("release", f"v{version}", title)
    assert (data["prerelease"], data["tag_on_remote"]) == (prerelease, False)
    assert data["notes"].startswith(BULLET)
    assert snapshot(repo, remote) == untouched
    assert calls(tmp_path) == []
    assert not (tmp_path / "summary.md").exists()


@RELEASES
def test_release_pushes_the_tag_and_creates_one_release(
    tmp_path, files, version, title, prerelease
):
    repo, remote, before, sha = bump(tmp_path, files, version)
    proc = run(repo, before, sha)
    assert proc.returncode == 0, proc.stderr
    data, ref = json.loads(proc.stdout), f"refs/tags/v{version}"
    assert bare(remote, "cat-file", "-t", ref) == "tag\n"
    assert bare(remote, "rev-parse", f"{ref}^{{commit}}").strip() == sha
    tag = bare(remote, "cat-file", "-p", ref)
    assert "\ntagger github-actions[bot] <" in tag
    assert tag.endswith(f"\n\n{title}\n")
    poll, create = calls(tmp_path)
    assert poll["argv"] == ["api", runs_api(sha, 1)]
    argv = ["release", "create", f"v{version}", "--verify-tag", "--title", title, "--notes-file"]
    assert create["argv"][:7] == argv
    assert create["argv"][8:] == (["--prerelease"] if prerelease else [])
    assert create["notes"].startswith(BULLET)
    text = summary(tmp_path)
    for part in ("## Release: release", f"v{version}", sha, data["url"], "no other workflow"):
        assert part in text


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
        bare(remote, "tag", "-d", "v1.4.0")
    untouched = snapshot(repo, remote)
    proc = run(repo, before, sha)
    data = json.loads(proc.stdout)
    assert (proc.returncode, data["outcome"]) == (0, "idle")
    assert reason in data["reason"]
    assert "## Release: idle" in summary(tmp_path)
    assert reason in summary(tmp_path)
    assert (snapshot(repo, remote), calls(tmp_path)) == (untouched, [])


def make_tag(repo, at, pushed=True, keep_local=False):
    """An annotated v1.4.0 at `at`, as an earlier run or a person would have made it."""
    git(repo, "tag", "-a", "v1.4.0", "-m", "demo 1.4.0", at)
    oid = out(repo, "rev-parse", "v1.4.0")
    if pushed:
        push(repo, "v1.4.0")
    if not keep_local:
        git(repo, "tag", "-d", "v1.4.0")
    return oid


@pytest.mark.parametrize(("pushed", "keep_local"), [(True, False), (True, True), (False, True)])
def test_tag_at_sha_without_release_creates_only_the_release(tmp_path, pushed, keep_local):
    repo, remote, before, sha = bump(tmp_path)
    oid = make_tag(repo, sha, pushed=pushed, keep_local=keep_local)
    untouched = snapshot(repo, remote)
    data = plan(repo, before, sha)
    assert (data["outcome"], data["tag"], data["tag_on_remote"]) == ("tagged", "v1.4.0", pushed)
    assert data["notes"].startswith(BULLET)
    assert snapshot(repo, remote) == untouched
    proc = run(repo, before, sha)
    assert (proc.returncode, json.loads(proc.stdout)["outcome"]) == (0, "tagged"), proc.stderr
    assert bare(remote, "rev-parse", "refs/tags/v1.4.0") == oid
    creates = [call for call in calls(tmp_path) if call["argv"][:2] == ["release", "create"]]
    assert len(creates) == 1
    assert "start no other workflow" in summary(tmp_path)


def test_tag_at_sha_with_release_is_done_and_writes_nothing(tmp_path, gh):
    repo, remote, before, sha = bump(tmp_path)
    make_tag(repo, sha)
    (gh / "release").touch()
    untouched = snapshot(repo, remote)
    proc = run(repo, before, sha)
    data = json.loads(proc.stdout)
    assert (proc.returncode, data["outcome"]) == (0, "done")
    assert data["url"] == "https://github.com/o/demo/releases/tag/v1.4.0"
    assert [call["argv"] for call in calls(tmp_path)] == [API]
    assert snapshot(repo, remote) == untouched


@pytest.mark.parametrize(
    ("url", "gh_repo"),
    [
        (URL, "github.com/o/demo"),
        ("git@github.com:o/demo.git", "github.com/o/demo"),
        ("ssh://git@ghe.example.com:2222/o/demo", "ghe.example.com/o/demo"),
    ],
)
def test_gh_targets_the_repository_of_the_remote(tmp_path, url, gh_repo):
    repo, remote, before, sha = bump(tmp_path)
    # gh alone would prefer upstream; the tag goes to origin, so must the release.
    git(repo, "remote", "add", "upstream", "https://github.com/up/demo.git")
    git(repo, "remote", "set-url", "origin", url)
    git(repo, "config", f"url.{remote}.insteadOf", url)
    make_tag(repo, sha)
    proc = run(repo, before, sha)
    assert (proc.returncode, json.loads(proc.stdout)["outcome"]) == (0, "tagged"), proc.stderr
    assert [call["repo"] for call in calls(tmp_path)] == [gh_repo, gh_repo]


def test_remote_without_a_github_url_is_an_error(tmp_path, assert_exit_cause):
    repo, remote, before, sha = bump(tmp_path)
    git(repo, "remote", "set-url", "origin", str(remote))
    make_tag(repo, sha)
    assert (
        "remote origin names no host/owner/repo" in assert_exit_cause(run(repo, before, sha), 6)[1]
    )
    assert calls(tmp_path) == []


def test_gh_error_is_not_a_missing_release(tmp_path, gh, assert_exit_cause):
    repo, _, before, sha = bump(tmp_path)
    make_tag(repo, sha)
    (gh / "error").write_text("gh: Bad credentials (HTTP 401)", encoding="utf-8")
    assert "Bad credentials" in assert_exit_cause(run(repo, before, sha), 6)[1]
    assert [call["argv"] for call in calls(tmp_path)] == [API]


def test_tag_pushed_after_the_plan_fails_without_a_release(tmp_path, assert_exit_cause):
    repo, remote, before, sha = bump(tmp_path)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-push"
    hook.write_text(
        f"#!/bin/sh\nexec git --git-dir='{remote}' update-ref refs/tags/v1.4.0 {before}\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    git(repo, "config", "core.hooksPath", str(hooks))
    stdout, stderr = assert_exit_cause(run(repo, before, sha), 5)
    assert json.loads(stdout)["outcome"] == "fail"
    assert "v1.4.0 appeared on origin meanwhile" in stderr
    assert bare(remote, "rev-parse", "refs/tags/v1.4.0").strip() == before
    assert [call["argv"] for call in calls(tmp_path)] == [["api", runs_api(sha, 1)]]
    assert "## Release: fail" in summary(tmp_path)
    assert "appeared on origin" in summary(tmp_path)


def test_other_push_failure_is_an_error(tmp_path, assert_exit_cause):
    repo, remote, before, sha = bump(tmp_path)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-push"
    hook.write_text("#!/bin/sh\necho 'pre-push hook refused' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    git(repo, "config", "core.hooksPath", str(hooks))
    stdout, stderr = assert_exit_cause(run(repo, before, sha), 6)
    assert json.loads(stdout)["outcome"] == "fail"
    assert "git push exited 1" in stderr
    assert "pre-push hook refused" in stderr
    assert not bare(remote, "tag", "-l", "v1.4.0").strip()
    assert [call["argv"] for call in calls(tmp_path)] == [["api", runs_api(sha, 1)]]


def test_tag_on_remote_at_another_commit_fails(tmp_path, assert_exit_cause):
    repo, remote, before, sha = bump(tmp_path)
    make_tag(repo, before)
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
    [
        (("--before", "HEAD~1"), "full commit SHA"),
        (("--remote=--upload-pack=x",), "remote"),
        (("--wait-minutes", "-1"), "must be 0 or more"),
        (("--wait-minutes", "nan"), "must be 0 or more and finite"),
        (("--poll-seconds", "inf"), "must be 0 or more and finite"),
    ],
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
    assert "exit: 0 idle, release, tagged or done" in proc.stdout
    assert "7 checks red, missing or still running" in proc.stdout


def test_script_never_forces_or_deletes():
    text = SCRIPT.read_text(encoding="utf-8")
    for word in ("--force", "tag -f", "--delete", "release delete", '"-f"', '"-d"'):
        assert word not in text, word
