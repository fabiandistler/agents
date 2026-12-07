"""release_publish.py waits for the push runs on the merge commit before it tags.

Run from the repo root with: uv run --with pytest pytest skills/release-pr/scripts/
"""

import json

import pytest
from test_release_publish import (
    bare,
    bump,
    calls,
    fake_gh,
    pushed_range,
    run,
    runs_api,
    script,
    snapshot,
    summary,
    wf,
)
from test_release_state import BULLET, python_files

# Runs that never count: other events on the same commit, a push run on another commit,
# and the release run itself (run 7, from GITHUB_RUN_ID), still in progress.
OTHERS = [
    wf(8, "workflow_run", conclusion="failure"),
    wf(9, "dynamic", conclusion="failure"),
    {**wf(10, conclusion="failure"), "head_sha": "0" * 40},
    wf(7, status="in_progress"),
]


@pytest.fixture(autouse=True)
def gh(tmp_path, monkeypatch):
    return fake_gh(tmp_path, monkeypatch)


def creates(tmp_path):
    return [call for call in calls(tmp_path) if call["argv"][:2] == ["release", "create"]]


def remote_tag(remote):
    return bare(remote, "tag", "-l", "--format=%(*objectname)", "v1.4.0").strip()


def test_green_push_runs_are_awaited_then_tagged(tmp_path, gh, monkeypatch):
    repo, remote, before, sha = bump(tmp_path)
    filler = [wf(100 + n, "workflow_run", conclusion="failure") for n in range(100)]
    green = [wf(1), wf(2, conclusion="skipped"), wf(3, conclusion="neutral")]
    script(gh, [wf(1, status="queued"), *green[1:], *OTHERS], filler + green + OTHERS)
    monkeypatch.delenv("GITHUB_RUN_ID")
    proc = run(repo, before, sha, "--run-id", "7", "--poll-seconds", "0")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["outcome"] == "release"
    assert remote_tag(remote) == sha
    polled = [call["argv"] for call in calls(tmp_path) if call["argv"][0] == "api"]
    assert polled == [["api", runs_api(sha, page)] for page in (1, 1, 2)]
    assert len(creates(tmp_path)) == 1
    assert proc.stderr == "release: pyproject.toml changed and v1.4.0 is untagged\n"
    text = summary(tmp_path)
    assert all(f"[{check['name']}]({check['html_url']})" in text for check in green)
    assert "wf8" not in text


@pytest.mark.parametrize(
    ("runs", "args", "cause"),
    [
        ([wf(1), wf(2, conclusion="failure")], [], "red checks: wf2 (failure)"),
        ([wf(1), wf(2, status="in_progress")], ["--wait-minutes", "0"], "still running"),
        ([], ["--poll-seconds", "0"], "missing checks"),
    ],
)
def test_red_unfinished_or_missing_checks_fail_until_rerun_green(
    tmp_path, assert_exit_cause, runs, args, cause
):
    repo, remote, before, sha = bump(tmp_path)
    script(tmp_path / "bin", runs + OTHERS, runs + OTHERS)
    untouched = snapshot(repo, remote)
    stdout, stderr = assert_exit_cause(run(repo, before, sha, *args), 7)
    assert json.loads(stdout)["outcome"] == "fail"
    assert cause in stderr
    assert snapshot(repo, remote) == untouched
    assert creates(tmp_path) == []
    text = summary(tmp_path)
    for check in runs:
        state = check["conclusion"] or check["status"]
        assert f"- [{check['name']}]({check['html_url']}): {state}" in text
    assert "wf7" not in text
    # The red checks re-ran green; a re-run of the release run tags and releases.
    script(tmp_path / "bin", [wf(1), wf(2), *OTHERS])
    proc = run(repo, before, sha)
    assert (proc.returncode, json.loads(proc.stdout)["outcome"]) == (0, "release"), proc.stderr
    assert remote_tag(remote) == sha
    assert len(creates(tmp_path)) == 1


@pytest.mark.parametrize("path", ["idle", "resume", "dry-run"])
def test_idle_resume_and_dry_run_read_no_runs(tmp_path, gh, path):
    if path == "idle":
        old = python_files("1.3.0", "1.3.0", BULLET)
        repo, _, before, sha = pushed_range(tmp_path, old, {"README.md": "# demo\n"})
    else:
        repo, _, before, sha = bump(tmp_path)
    if path == "resume":
        bare(tmp_path / "remote.git", "tag", "v1.4.0", sha)
    script(gh, [wf(1, conclusion="failure")])
    outcome = {"idle": "idle", "resume": "tagged", "dry-run": "release"}[path]
    proc = run(repo, before, sha, *(["--dry-run"] if path == "dry-run" else []))
    assert (proc.returncode, json.loads(proc.stdout)["outcome"]) == (0, outcome), proc.stderr
    assert not [call for call in calls(tmp_path) if "/actions/runs" in call["argv"][1]]


def test_no_push_run_on_the_first_read_is_read_again_once(tmp_path, gh):
    # GitHub may list the push runs a moment after the release run starts.
    repo, remote, before, sha = bump(tmp_path)
    script(gh, OTHERS, [wf(1), *OTHERS])
    proc = run(repo, before, sha, "--poll-seconds", "0")
    assert (proc.returncode, json.loads(proc.stdout)["outcome"]) == (0, "release"), proc.stderr
    assert remote_tag(remote) == sha
    polled = [call["argv"] for call in calls(tmp_path) if call["argv"][0] == "api"]
    assert polled[:2] == [["api", runs_api(sha, 1)]] * 2
