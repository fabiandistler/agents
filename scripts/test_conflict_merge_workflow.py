"""Guardrails for the Conflict merge task: factory-conflict-merge.yml and its caller.

The reusable workflow holds the model-free gate (spec #1461, ADR-0040); until
the fix job exists, every run only plans and lists the decisions in its summary.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import yaml
from agent_run_workflow_testkit import step_path
from factory_handoff import CONFLICT_MERGE_WORKFLOW

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
CALLER = WORKFLOWS / CONFLICT_MERGE_WORKFLOW
FACTORY = WORKFLOWS / "factory-conflict-merge.yml"
MAIN = "c" * 40
PLAN = {
    "main_sha": MAIN,
    "pull_requests": [
        {"number": 7, "decision": "skip", "reason": "the pull request is a draft"},
        {"number": 8, "decision": "fix", "reason": "GitHub reports a merge conflict"},
    ],
    "fixes": [{"number": 8, "branch": "agent/issue-8", "head_sha": "a" * 40}],
}


def _workflow(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _gate() -> dict:
    jobs = _workflow(FACTORY)["jobs"]
    assert list(jobs) == ["gate"], "the gate alone, until the fix job (#1469)"
    return jobs["gate"]


def _plan_step() -> dict:
    (step,) = [s for s in _gate()["steps"] if "conflict_merge_gate.py" in s.get("run", "")]
    return step


def test_caller_runs_on_a_push_to_main_daily_and_by_hand():
    triggers = _workflow(CALLER)[True]  # YAML 1.1 reads the `on` key as True
    assert _workflow(CALLER)["name"] == "conflict-merge"
    assert set(triggers) == {"push", "schedule", "workflow_dispatch"}
    assert triggers["push"] == {"branches": ["main"]}
    # Daily, agents only (spec #1461, Q2 revised 2026-12-14).
    assert triggers["schedule"] == [{"cron": "37 4 * * *", "timezone": "Europe/Berlin"}]
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert {name: (spec["type"], spec.get("default")) for name, spec in inputs.items()} == {
        "pr": ("string", None),
        "dry_run": ("boolean", True),
    }
    assert not any(spec.get("required") for spec in inputs.values())


def test_caller_grants_the_specs_scopes_and_stays_thin():
    assert _workflow(CALLER)["permissions"] == {} == _workflow(FACTORY)["permissions"]
    (job,) = _workflow(CALLER)["jobs"].values()
    assert set(job) == {"permissions", "uses", "with"}, "no if, concurrency or steps of its own"
    assert job["uses"] == "./.github/workflows/factory-conflict-merge.yml"
    scopes = {"contents": "read", "pull-requests": "write", "issues": "write", "id-token": "write"}
    assert job["permissions"] == scopes
    assert job["with"] == {
        "pr": "${{ inputs.pr }}",
        "dry_run": "${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}",
    }
    call = _workflow(FACTORY)[True]["workflow_call"]
    assert {name: spec["default"] for name, spec in call["inputs"].items()} == {
        "pr": "",
        "dry_run": True,
    }
    assert "secrets" not in call


def test_one_gate_per_repository_never_cancelled_with_read_scopes_only():
    gate = _gate()
    assert gate["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert gate["timeout-minutes"] == 10
    assert gate["concurrency"] == {
        "group": "conflict-merge-gate${{ inputs.dry_run && '-dry-run' || '' }}",
        "cancel-in-progress": False,
    }


def test_a_scheduled_run_plans_exactly_like_a_push_run():
    # Only a manual run is told apart; no expression names another event.
    for path in (CALLER, FACTORY):
        for expression in re.findall(r"\$\{\{(.*?)\}\}", path.read_text(encoding="utf-8")):
            events = re.findall(r"github\.event_name\s*[!=]=\s*'(\w+)'", expression)
            assert set(events) <= {"workflow_dispatch"}, expression
            assert "schedule" not in expression and "'push'" not in expression


def _run_plan(tmp_path: Path, main_sha: str, pr: str) -> tuple[list[str], str]:
    """The plan step's run over a stub gate: the gate's arguments and the summary."""
    (tmp_path / "scripts").mkdir()
    arguments, summary = tmp_path / "arguments.json", tmp_path / "summary.md"
    (tmp_path / "scripts" / "conflict_merge_gate.py").write_text(
        f"import json, sys\njson.dump(sys.argv[1:], open({str(arguments)!r}, 'w'))\n"
        f"print({json.dumps(json.dumps(PLAN))})\n",
        encoding="utf-8",
    )
    env = {"FACTORY_DIR": str(tmp_path), "MAIN_SHA": main_sha, "PR": pr, "PATH": step_path()}
    env |= {"GITHUB_REPOSITORY": "o/r", "GITHUB_STEP_SUMMARY": str(summary)}
    subprocess.run(  # noqa: S603 -- runs the workflow's own plan step.
        ["bash", "-c", _plan_step()["run"]],  # noqa: S607 -- bash resolves from PATH.
        env={**env, "RUNNER_TEMP": str(tmp_path)},
        check=True,
        capture_output=True,
    )
    return json.loads(arguments.read_text(encoding="utf-8")), summary.read_text(encoding="utf-8")


def test_a_push_run_plans_its_main_commit_and_writes_nothing(tmp_path):
    step = _plan_step()
    assert step["env"] == {
        "GITHUB_TOKEN": "${{ github.token }}",
        "FACTORY_DIR": "${{ steps.factory.outputs.dir }}",
        "MAIN_SHA": "${{ github.event_name != 'workflow_dispatch' && github.sha || '' }}",
        "PR": "${{ inputs.pr }}",
    }
    assert "${{" not in step["run"], "event values reach the shell through env only"
    arguments, summary = _run_plan(tmp_path, MAIN, "")
    assert arguments == ["plan", "--repo", "o/r", "--main", MAIN]
    assert summary.splitlines() == [
        f"Main commit `{MAIN}`: 1 pull request(s) to fix; this run writes nothing.",
        "",
        "| Pull request | Decision | Reason |",
        "| --- | --- | --- |",
        "| #7 | skip | the pull request is a draft |",
        "| #8 | fix | GitHub reports a merge conflict |",
    ]


def test_a_manual_run_plans_its_pull_request_at_mains_tip(tmp_path):
    arguments, _ = _run_plan(tmp_path, "", "8")
    assert arguments == ["plan", "--repo", "o/r", "--pr", "8"]
