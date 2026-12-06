"""Guardrails for the allowlist check: factory-task-allowlist.yml and task-allowlist.yml.

The reusable workflow runs scripts/check_task_allowlist.py on every pull request
(spec #1201, "Allowlist check"); the script passes any branch that is not
agent/retro-* or agent/consolidation-*. The caller in this repository passes the
editable paths of its Retro and Consolidation callers, so the check enforces what
the prompts state.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
CALLER = WORKFLOWS / "task-allowlist.yml"
ALLOWLIST = WORKFLOWS / "factory-task-allowlist.yml"
RETRO_CALLER = WORKFLOWS / "retro.yml"
CONSOLIDATION_CALLER = WORKFLOWS / "consolidation.yml"


def _workflow(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _caller_job() -> dict:
    (job,) = _workflow(CALLER)["jobs"].values()
    return job


def _called_job() -> dict:
    (job,) = _workflow(ALLOWLIST)["jobs"].values()
    return job


def _editable(path: Path) -> list[str]:
    (job,) = _workflow(path)["jobs"].values()
    return job["with"]["editable_paths"].split()


def _check_step() -> dict:
    (step,) = [s for s in _called_job()["steps"] if "check_task_allowlist.py" in s.get("run", "")]
    return step


def test_caller_runs_on_every_pull_request_so_the_check_can_be_required():
    assert set(_workflow(CALLER)[True]) == {"pull_request"}
    assert set(_workflow(ALLOWLIST)[True]) == {"workflow_call"}


def test_permissions_are_empty_by_default_and_read_only_in_the_job():
    for path in (CALLER, ALLOWLIST):
        assert _workflow(path)["permissions"] == {}
    assert _called_job()["permissions"] == {"contents": "read"}
    assert _caller_job()["permissions"] == {"contents": "read"}
    assert _caller_job()["uses"] == f"./.github/workflows/{ALLOWLIST.name}"
    assert "secrets" not in _caller_job()


def test_checkout_is_the_pull_requests_head_with_history_and_no_credentials():
    (checkout,) = [s for s in _called_job()["steps"] if "actions/checkout@" in s.get("uses", "")]
    assert checkout["with"] == {
        "ref": "${{ github.event.pull_request.head.sha }}",
        "fetch-depth": 0,
        "persist-credentials": False,
    }


def test_the_script_runs_from_the_factory_not_from_the_pull_request():
    run = _check_step()["run"]
    assert '"$FACTORY_DIR/scripts/check_task_allowlist.py"' in run
    assert "${{" not in run, "event text reaches the step through env only"


def test_the_retro_list_is_the_retro_callers():
    assert _caller_job()["with"]["retro_editable_paths"].split() == _editable(RETRO_CALLER)


def test_the_consolidation_list_is_the_consolidation_callers_with_skills_markdown_only():
    # The gate reads `skills/` as every Markdown file below it; the check's `*` crosses `/`.
    expected = ["skills/*.md" if p == "skills/" else p for p in _editable(CONSOLIDATION_CALLER)]
    assert _caller_job()["with"]["consolidation_editable_paths"].split() == expected


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(  # noqa: S603
        [shutil.which("git") or "git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _pull_request(tmp_path: Path, changed: str) -> tuple[Path, str]:
    root = tmp_path / "checkout"
    (root / "skills" / "tdd").mkdir(parents=True)
    (root / "AGENTS.md").write_text("base\n")
    # An unreadable list protects every skill.
    (root / ".github").mkdir()
    (root / ".github" / "protected-skills.txt").write_text("documentation\n")
    _git(root, "init", "--quiet")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "base")
    base = _git(root, "rev-parse", "HEAD")
    (root / changed).parent.mkdir(parents=True, exist_ok=True)
    (root / changed).write_text("change\n")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "head")
    return root, base


@pytest.mark.parametrize(
    ("branch", "changed", "passes"),
    [
        ("agent/consolidation-2026-12-07", "skills/tdd/SKILL.md", True),
        ("agent/consolidation-2026-12-07", "skills/tdd/check.py", False),
        ("agent/consolidation-2026-12-07", ".github/workflows/ci.yml", False),
        ("agent/consolidation-2026-12-07", "skills/documentation/SKILL.md", False),
        ("agent/retro-12", "docs/agents/retro.md", True),
        ("agent/retro-12", "skills/tdd/SKILL.md", False),
        ("agent/issue-12", "scripts/anything.py", True),
    ],
)
def test_the_step_checks_each_task_against_its_own_list(tmp_path, branch, changed, passes):
    root, base = _pull_request(tmp_path, changed)
    step = _check_step()
    with_ = _caller_job()["with"]
    env = {
        **os.environ,
        "RUNNER_TEMP": str(tmp_path),
        "FACTORY_DIR": str(REPO_ROOT),
        "HEAD_REF": branch,
        "BASE_SHA": base,
        "RETRO_PATHS": with_["retro_editable_paths"],
        "CONSOLIDATION_PATHS": with_["consolidation_editable_paths"],
    }
    assert set(step["env"]) == {
        "FACTORY_DIR",
        "HEAD_REF",
        "BASE_SHA",
        "RETRO_PATHS",
        "CONSOLIDATION_PATHS",
    }
    done = subprocess.run(  # noqa: S603
        [shutil.which("bash") or "bash", "-c", step["run"]],
        cwd=root,
        check=False,
        env=env,
        capture_output=True,
        text=True,
    )
    assert (done.returncode == 0) is passes, done.stdout + done.stderr
