"""Guardrails for the release workflow: factory-release.yml and its caller release.yml.

After a push to the default branch, the reusable workflow runs the release-pr skill's
release_publish.py, which tags and releases a release PR's merge (ADR-0034, spec
#1258). It holds only the job's GITHUB_TOKEN, so these tests pin its two scopes, the
trigger, the queue, the timeout, the script's commit and how event values and the
token reach the shell.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "factory-release.yml"
CALLER = WORKFLOWS / "release.yml"
SCRIPT = "skills/release-pr/scripts/release_publish.py"
SCOPES = {"contents": "write", "actions": "read"}


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _job() -> dict:
    (job,) = _load(WORKFLOW)["jobs"].values()
    return job


def _step(name: str) -> dict:
    (step,) = [s for s in _job()["steps"] if s.get("name") == name]
    return step


def test_empty_top_level_permissions_and_exactly_two_job_scopes():
    # PyYAML reads the bare `on` key as boolean True.
    assert _load(WORKFLOW)[True] == {"workflow_call": None}, "no inputs, no secrets"
    for path in (WORKFLOW, CALLER):
        assert _load(path)["permissions"] == {}, path.name
        assert "secrets" not in path.read_text(encoding="utf-8"), path.name
    assert _job()["permissions"] == SCOPES


def test_caller_runs_only_on_push_to_main_and_grants_the_two_scopes():
    caller = _load(CALLER)
    assert caller[True] == {"push": {"branches": ["main"]}}
    (job,) = caller["jobs"].values()
    assert job == {"permissions": SCOPES, "uses": f"./.github/workflows/{WORKFLOW.name}"}


def test_the_job_runs_only_for_a_push_to_the_default_branch():
    guard = " ".join(_job()["if"].split())
    assert guard == (
        "github.event_name == 'push' && "
        "github.ref == format('refs/heads/{0}', github.event.repository.default_branch)"
    )


def test_runs_queue_per_repository_and_outlast_the_wait_for_checks():
    assert _job()["concurrency"] == {
        "group": "factory-release-${{ github.repository }}",
        "cancel-in-progress": False,
        "queue": "max",
    }
    script = (REPO_ROOT / SCRIPT).read_text(encoding="utf-8")
    default = re.search(r'"--wait-minutes",[^)]*default=(\d+)', script)
    assert default, "the script's default wait"
    cap = int(default.group(1))
    assert cap == 60
    assert "--wait-minutes" not in _step("Tag and release a release merge")["run"]
    assert _job()["timeout-minutes"] >= cap + 10, "the cap plus checkout and release"


def test_the_script_is_fetched_at_the_workflow_commit_and_the_caller_in_full():
    fetch = _step("Fetch the factory scripts")
    assert fetch["env"]["FACTORY_REPOSITORY"] == "${{ job.workflow_repository }}"
    assert fetch["env"]["FACTORY_SHA"] == "${{ job.workflow_sha }}"
    assert '"$SERVER_URL/$FACTORY_REPOSITORY" "$FACTORY_SHA"' in fetch["run"]
    assert 'dir="$RUNNER_TEMP/factory"' in fetch["run"]
    release = _step("Tag and release a release merge")
    assert release["env"]["FACTORY_DIR"] == "${{ steps.factory.outputs.dir }}"
    assert f'"$FACTORY_DIR/{SCRIPT}"' in release["run"]
    (checkout,) = [s for s in _job()["steps"] if "actions/checkout@" in s.get("uses", "")]
    assert checkout["with"] == {"fetch-depth": 0, "persist-credentials": False}


def test_never_forces_or_deletes_and_event_values_reach_the_shell_through_env_only():
    for path in (WORKFLOW, CALLER):
        text = path.read_text(encoding="utf-8")
        for word in (r"--force", r"(?<![\w-])-f\b", r"--delete", r"release delete"):
            assert not re.search(word, text), f"{path.name}: {word}"
    for step in _job()["steps"]:
        outside_env = {key: value for key, value in step.items() if key != "env"}
        assert "${{" not in yaml.safe_dump(outside_env), step.get("name") or step["uses"]
    env = _step("Tag and release a release merge")["env"]
    assert env["BEFORE"] == "${{ github.event.before }}"
    assert env["SHA"] == "${{ github.sha }}"
    assert env["RUN_ID"] == "${{ github.run_id }}"
    assert env["GH_TOKEN"] == "${{ github.token }}"  # noqa: S105 -- an expression.


def test_the_skills_opt_in_check_lists_the_caller_but_not_a_comment(tmp_path):
    skill = (REPO_ROOT / "skills" / "release-pr" / "SKILL.md").read_text(encoding="utf-8")
    (command,) = re.findall(r"^grep -lsE .*factory-release.*$", skill, re.MULTILINE)
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    shutil.copy(CALLER, workflows)
    (workflows / "off.yaml").write_text(f"jobs:\n  release:\n    # uses: ./{WORKFLOW.name}\n")
    done = subprocess.run(  # noqa: S603
        [shutil.which("bash") or "bash", "-c", command],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.stdout.split() == [f".github/workflows/{CALLER.name}"]


FAKE_GH = """
import json, os, pathlib, sys
with open(pathlib.Path(__file__).with_name("gh.jsonl"), "a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "token": os.environ.get("GH_TOKEN")}) + "\\n")
"""


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(  # noqa: S603
        [shutil.which("git") or "git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        + ["-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def test_an_ordinary_merge_is_idle_and_the_log_names_outcome_and_reason(tmp_path):
    """The release step, run as the runner would: the first run after this file's merge."""
    repo, bin_dir = tmp_path / "agents", tmp_path / "bin"
    for directory in (repo, bin_dir):
        directory.mkdir()
    (repo / "VERSION").write_text("0.1.0\n")
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n- x\n\n## [0.1.0]\n\n- y\n"
    )
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    before = _git(repo, "rev-parse", "HEAD")
    (repo / "README.md").write_text("an ordinary merge\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "merge")
    (bin_dir / "gh").write_text(f"#!{sys.executable}{FAKE_GH}")
    (bin_dir / "gh").chmod(0o755)
    step = _step("Tag and release a release merge")
    env = {
        **os.environ,
        **step["env"],
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        "GH_TOKEN": "token-value",
        "FACTORY_DIR": str(REPO_ROOT),
        "BEFORE": before,
        "SHA": _git(repo, "rev-parse", "HEAD"),
        "RUN_ID": "7",
    }
    done = subprocess.run(  # noqa: S603
        [shutil.which("bash") or "bash", "-c", step["run"]],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["outcome"] == "idle"
    assert "idle: VERSION did not change in before..sha" in done.stderr
    assert "## Release: idle" in (tmp_path / "summary.md").read_text()
    calls = [json.loads(line) for line in (bin_dir / "gh.jsonl").read_text().splitlines()]
    assert calls == [{"argv": ["auth", "setup-git"], "token": "token-value"}]
