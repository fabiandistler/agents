"""Guardrails for the Conflict merge task: its caller and the gate of factory-conflict-merge.yml.

The reusable workflow's model-free gate (spec #1461, ADR-0040) lists its
decisions in the run summary and, outside a dry run, posts the try markers
and hands the fix list to the fix and push jobs
(test_conflict_merge_fix_workflow.py). A push run only plans: the pinned
claude-code-action rejects the push event.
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
    assert list(jobs) == ["gate", "fix", "push", "handoff"]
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
    assert set(job) == {"permissions", "uses", "with", "secrets"}, "no if, concurrency or steps"
    assert job["uses"] == "./.github/workflows/factory-conflict-merge.yml"
    scopes = {"contents": "read", "pull-requests": "write", "issues": "write", "id-token": "write"}
    assert job["permissions"] == scopes
    # The implementer's and Rework's check and setup, so a resolution gets CI's answer.
    assert job["with"] == {
        "pr": "${{ inputs.pr }}",
        "dry_run": "${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}",
        "check_command": "scripts/check_all.sh",
        "setup_command": "pip install -r scripts/check_all.requirements.txt && prek install",
        "submodules": True,
        "model": "${{ vars.CONFLICT_MERGE_MODEL || 'opus' }}",
    }
    assert job["secrets"] == {"CLAUDE_CODE_OAUTH_TOKEN": "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"}
    call = _workflow(FACTORY)[True]["workflow_call"]
    assert {name: spec.get("default") for name, spec in call["inputs"].items()} == {
        "pr": "",
        "dry_run": True,
        "check_command": None,
        "setup_command": "",
        "submodules": False,
        "python_version": "3.12",
        "model": "opus",
    }
    assert call["inputs"]["check_command"]["required"] is True
    assert call["secrets"] == {"CLAUDE_CODE_OAUTH_TOKEN": {"required": True}}


# A push run writes nothing, like a dry run: the pinned claude-code-action
# throws "Unsupported event type: push" (src/github/context.ts at 55f40d5).
PLANS_ONLY = "inputs.dry_run || github.event_name == 'push'"


def test_one_gate_per_repository_never_cancelled_that_writes_only_try_markers():
    gate = _gate()
    assert gate["permissions"] == {"contents": "read", "pull-requests": "write"}
    assert gate["timeout-minutes"] == 10
    assert gate["concurrency"] == {
        "group": f"conflict-merge-gate${{{{ ({PLANS_ONLY}) && '-dry-run' || '' }}}}",
        "cancel-in-progress": False,
    }
    assert gate["outputs"] == {
        "main": "${{ steps.plan.outputs.main }}",
        "fixes": "${{ steps.plan.outputs.fixes }}",
    }


def test_a_push_run_only_plans_and_a_scheduled_run_writes_like_a_manual_one():
    # Only a manual run and a push run are told apart; no expression names the schedule.
    named = set()
    for path in (CALLER, FACTORY):
        for expression in re.findall(r"\$\{\{(.*?)\}\}", path.read_text(encoding="utf-8")):
            named |= set(re.findall(r"github\.event_name\s*[!=]=\s*'(\w+)'", expression))
            assert "schedule" not in expression
            assert "'push'" not in expression or PLANS_ONLY in expression, expression
    assert named == {"workflow_dispatch", "push"}
    assert _plan_step()["env"]["DRY_RUN"] == f"${{{{ {PLANS_ONLY} }}}}"


def _run_plan(
    tmp_path: Path, main_sha: str, pr: str, dry_run: str = "true"
) -> tuple[list[str], str, list[str]]:
    """The plan step's run over a stub gate: its arguments, the summary, the step outputs."""
    (tmp_path / "scripts").mkdir()
    arguments, summary = tmp_path / "arguments.json", tmp_path / "summary.md"
    outputs = tmp_path / "outputs"
    (tmp_path / "scripts" / "conflict_merge_gate.py").write_text(
        f"import json, sys\njson.dump(sys.argv[1:], open({str(arguments)!r}, 'w'))\n"
        f"print({json.dumps(json.dumps(PLAN))})\n",
        encoding="utf-8",
    )
    env = {"FACTORY_DIR": str(tmp_path), "MAIN_SHA": main_sha, "PR": pr, "PATH": step_path()}
    env |= {"GITHUB_REPOSITORY": "o/r", "GITHUB_STEP_SUMMARY": str(summary)}
    env |= {"DRY_RUN": dry_run, "GITHUB_OUTPUT": str(outputs)}
    subprocess.run(  # noqa: S603 -- runs the workflow's own plan step.
        ["bash", "-c", _plan_step()["run"]],  # noqa: S607 -- bash resolves from PATH.
        env={**env, "RUNNER_TEMP": str(tmp_path)},
        check=True,
        capture_output=True,
    )
    return (
        json.loads(arguments.read_text(encoding="utf-8")),
        summary.read_text(encoding="utf-8"),
        outputs.read_text(encoding="utf-8").splitlines(),
    )


def test_a_dry_run_plans_its_main_commit_writes_nothing_and_lists_no_fix(tmp_path):
    step = _plan_step()
    assert step["id"] == "plan"
    assert step["env"] == {
        "GITHUB_TOKEN": "${{ github.token }}",
        "FACTORY_DIR": "${{ steps.factory.outputs.dir }}",
        "MAIN_SHA": "${{ github.event_name != 'workflow_dispatch' && github.sha || '' }}",
        "PR": "${{ inputs.pr }}",
        "DRY_RUN": f"${{{{ {PLANS_ONLY} }}}}",
    }
    assert "${{" not in step["run"], "event values reach the shell through env only"
    arguments, summary, outputs = _run_plan(tmp_path, MAIN, "")
    assert arguments == ["plan", "--repo", "o/r", "--main", MAIN]
    assert outputs == [f"main={MAIN}", "fixes=[]"]
    assert summary.splitlines() == [
        f"Main commit `{MAIN}`: 1 pull request(s) to fix; this run writes nothing.",
        "",
        "| Pull request | Decision | Reason |",
        "| --- | --- | --- |",
        "| #7 | skip | the pull request is a draft |",
        "| #8 | fix | GitHub reports a merge conflict |",
    ]


def test_a_manual_run_plans_its_pull_request_at_mains_tip(tmp_path):
    arguments, _, _ = _run_plan(tmp_path, "", "8")
    assert arguments == ["plan", "--repo", "o/r", "--pr", "8"]


def test_a_writing_run_posts_the_try_markers_and_hands_over_the_fix_list(tmp_path):
    arguments, summary, outputs = _run_plan(tmp_path, MAIN, "", dry_run="false")
    assert arguments == ["decide", "--write", "--repo", "o/r", "--main", MAIN]
    assert outputs == [f"main={MAIN}", f"fixes={json.dumps(PLAN['fixes'], separators=(',', ':'))}"]
    assert summary.splitlines()[0] == (
        f"Main commit `{MAIN}`: 1 pull request(s) to fix; each has its try marker."
    )
