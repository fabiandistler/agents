"""Guardrails for the Consolidation task: factory-consolidation.yml and its caller.

The reusable factory-consolidation.yml holds the gate and the model job (spec #1201,
ADR-0018); this repository's consolidation.yml is its thin caller and the gate's
eligibility floor. Modelled on test_retro_workflow.py.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import consolidation_gate
import pytest
import yaml

ACTION = "anthropics/claude-code-action@"
SHA_PIN = re.compile(r"^anthropics/claude-code-action@[0-9a-f]{40}$")
EXPRESSION = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")
PROMPT_EXPRESSIONS = {"steps.file.outputs.path", "steps.file.outputs.date", "github.repository"}
UNUSABLE_PATHS = [
    "../etc/passwd",
    "docs/../.github/workflows/x.yml",
    "/etc/passwd",
    ".github/workflows/ci.yml",
    ".claude/settings.json",
    ".git/config",
    ".GitHub/workflows/ci.yml",
    "./.claude/x.md",
    "docs/./x.md",
    "docs//x.md",
    "docs/$(id)",
    "docs/a b.md",
]

REPO_ROOT = Path(__file__).resolve().parent.parent
CALLER = REPO_ROOT / ".github" / "workflows" / "consolidation.yml"
CONSOLIDATION = REPO_ROOT / ".github" / "workflows" / "factory-consolidation.yml"


def _workflow(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _jobs() -> dict:
    return _workflow(CONSOLIDATION)["jobs"]


def _caller_job() -> dict:
    (job,) = _workflow(CALLER)["jobs"].values()
    return job


def _step(job: dict, predicate) -> dict:
    steps = [step for step in job["steps"] if predicate(step)]
    assert len(steps) == 1
    return steps[0]


def _model_step() -> dict:
    return _step(_jobs()["consolidation"], lambda step: step.get("uses", "").startswith(ACTION))


def test_gate_names_this_workflow_file():
    assert CALLER.name == consolidation_gate.CONSOLIDATION_WORKFLOW


def test_caller_runs_weekly_and_by_hand():
    # #1207: the weekly cron was added after one manual run (docs/agents/consolidation.md).
    triggers = _workflow(CALLER)[True]
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert triggers["schedule"] == [{"cron": "41 5 * * 1", "timezone": "Europe/Berlin"}]


def test_runs_are_serialised_in_one_group_without_cancelling():
    assert _workflow(CALLER)["concurrency"] == {
        "group": "consolidation",
        "cancel-in-progress": False,
    }


def test_the_reusable_workflow_is_called_not_triggered():
    assert set(_workflow(CONSOLIDATION)[True]) == {"workflow_call"}


def test_caller_calls_the_reusable_workflow_with_the_secret_by_name():
    job = _caller_job()
    assert job["uses"] == f"./.github/workflows/{CONSOLIDATION.name}"
    assert job["secrets"] == {"CLAUDE_CODE_OAUTH_TOKEN": "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"}
    assert job["with"]["check_command"] == "scripts/check_all.sh"
    assert job["with"]["submodules"] is True
    # The spec's editable paths (#1201): a trailing / names every Markdown file below it.
    assert job["with"]["editable_paths"].split() == [
        "AGENTS.md",
        "CLAUDE.md",
        "scripts/pr_review_prompt.md",
        "scripts/issue_triage_prompt.md",
        "docs/agents/",
        "skills/",
    ]


def test_permissions_are_empty_by_default_and_narrow_per_job():
    assert _workflow(CONSOLIDATION)["permissions"] == {}
    jobs = _jobs()
    assert jobs["gate"]["permissions"] == {
        "contents": "read",
        "pull-requests": "write",
        "issues": "write",
        "actions": "read",
    }
    assert jobs["consolidation"]["permissions"] == {"contents": "read", "id-token": "write"}


def test_caller_caps_the_called_jobs_scopes():
    assert _workflow(CALLER)["permissions"] == {}
    called = _jobs()
    union = {**called["gate"]["permissions"], **called["consolidation"]["permissions"]}
    assert _caller_job()["permissions"] == union


def test_gate_is_model_free_and_labels_before_the_model_job():
    gate = _jobs()["gate"]
    assert not any(ACTION in step.get("uses", "") for step in gate["steps"])
    runs = [step.get("run", "") for step in gate["steps"]]
    select = next(i for i, run in enumerate(runs) if 'consolidation_gate.py" select' in run)
    context = next(i for i, run in enumerate(runs) if 'consolidation_gate.py" context' in run)
    assert select < context
    model = _jobs()["consolidation"]
    assert model["needs"] == "gate"
    assert model["if"] == "needs.gate.outputs.selected != ''"


def test_every_gate_run_writes_the_line_count_into_its_summary():
    """Story 39: the weekly run summaries are the line count's history."""
    select = _step(
        _jobs()["gate"], lambda step: 'consolidation_gate.py" select' in step.get("run", "")
    )
    summary = select["run"].split('consolidation_gate.py" select', 1)[1]
    assert ".instruction_lines" in summary
    assert ".instruction_files" in summary
    assert "GITHUB_STEP_SUMMARY" in summary
    assert "if" not in select


def test_gate_checks_out_the_full_history_for_the_dead_reference_check():
    gate = _jobs()["gate"]
    checkout = _step(gate, lambda step: "actions/checkout@" in step.get("uses", ""))
    assert checkout["with"]["fetch-depth"] == 0


def test_action_is_sha_pinned_uses_the_app_token_and_the_model_variable():
    step = _model_step()
    assert SHA_PIN.match(step["uses"])
    assert "github_token" not in step["with"], "the App token's PR starts CI (ADR-0014)"
    assert "--model ${{ vars.CONSOLIDATION_MODEL || 'opus' }}" in step["with"]["claude_args"]
    assert step["with"]["settings"] == "${{ runner.temp }}/agent-run-settings.json", "guards"


def test_checkouts_keep_no_credentials():
    for job in _jobs().values():
        for step in job["steps"]:
            if "actions/checkout@" in step.get("uses", ""):
                assert step["with"]["persist-credentials"] is False


def test_jobs_keep_their_timeouts():
    assert {name: job["timeout-minutes"] for name, job in _jobs().items()} == {
        "gate": 10,
        "consolidation": 60,
    }


def _bash(step: dict, env: dict[str, str], tmp_path: Path) -> subprocess.CompletedProcess:
    output = tmp_path / "github-output"
    output.touch()
    return subprocess.run(  # noqa: S603
        [shutil.which("bash") or "bash", "-c", step["run"]],
        check=False,
        env={**os.environ, **env, "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
    )


def _inputs_step() -> dict:
    return _step(_jobs()["gate"], lambda step: step.get("name") == "Validate the caller's inputs")


def _validate_inputs(tmp_path: Path, paths: str, command: str = "scripts/check_all.sh"):
    return _bash(_inputs_step(), {"CHECK_COMMAND": command, "EDITABLE_PATHS": paths}, tmp_path)


def test_gate_validates_the_inputs_first_and_through_env_only():
    step = _inputs_step()
    assert _jobs()["gate"]["steps"][0]["name"] == step["name"]
    assert "${{" not in step["run"]
    assert set(step["env"]) == {"CHECK_COMMAND", "EDITABLE_PATHS"}


def _path_loop(run: str) -> str:
    """The validation loop over the editable paths, without the file it writes to."""
    loop = run[run.index("while IFS= read -r path") : run.index('done <<< "$EDITABLE_PATHS"')]
    return re.sub(r'"\$RUNNER_TEMP/[a-z-]+\.txt"', "OUT", loop)


def test_the_path_check_is_the_same_as_retros():
    """Both gates repeat one inline check: it runs before any factory script is fetched."""
    retro = _workflow(CONSOLIDATION.with_name("factory-retro.yml"))["jobs"]
    (step,) = (
        step
        for job in retro.values()
        for step in job["steps"]
        if step.get("name") == "Validate the caller's inputs"
    )
    assert _path_loop(_inputs_step()["run"]) == _path_loop(step["run"])


def test_candidates_are_written_one_per_line(tmp_path):
    done = _validate_inputs(tmp_path, "AGENTS.md\n\ndocs/agents/\nskills/\n")
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "candidates.txt").read_text().splitlines() == [
        "AGENTS.md",
        "docs/agents/",
        "skills/",
    ]


@pytest.mark.parametrize("paths", ["", "   \n", *UNUSABLE_PATHS])
def test_an_unusable_editable_path_fails_the_gate(tmp_path, paths):
    done = _validate_inputs(tmp_path, paths)
    assert done.returncode != 0
    assert "::error::editable_paths" in done.stdout


def test_an_empty_check_command_fails_the_gate(tmp_path):
    done = _validate_inputs(tmp_path, "AGENTS.md", command="  ")
    assert done.returncode != 0
    assert "::error::check_command" in done.stdout


def _selection_step() -> dict:
    return _jobs()["consolidation"]["steps"][0]


def test_model_job_validates_the_selection_first_and_through_env_only():
    step = _selection_step()
    assert step["id"] == "file"
    assert "${{" not in step["run"]
    assert set(step["env"]) == {"SELECTED", "CHECK_COMMAND"}


def test_the_selection_becomes_the_only_editable_path(tmp_path):
    env = {"SELECTED": "skills/tdd/SKILL.md", "CHECK_COMMAND": "scripts/check_all.sh"}
    done = _bash(_selection_step(), env, tmp_path)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "editable-paths.txt").read_text() == "skills/tdd/SKILL.md\n"
    assert (tmp_path / "check-command.sh").read_text() == "scripts/check_all.sh\n"
    assert "path=skills/tdd/SKILL.md" in (tmp_path / "github-output").read_text()


@pytest.mark.parametrize("selected", ["", *UNUSABLE_PATHS])
def test_an_unusable_selection_fails_the_model_job(tmp_path, selected):
    env = {"SELECTED": selected, "CHECK_COMMAND": "scripts/check_all.sh"}
    done = _bash(_selection_step(), env, tmp_path)
    assert done.returncode != 0
    assert "::error::" in done.stdout


def _prompt() -> str:
    return _model_step()["with"]["prompt"]


def test_prompt_interpolates_no_event_text():
    used = set(EXPRESSION.findall(_prompt()))
    assert used <= PROMPT_EXPRESSIONS, f"unexpected expressions in the prompt: {used}"


def test_prompt_names_the_runbook_the_selected_file_and_the_branch():
    prompt = _prompt()
    assert "factory/docs/agents/consolidation.md" in prompt
    assert '"$RUNNER_TEMP/editable-paths.txt"' in prompt
    assert "linguist-vendored" in prompt
    assert "agent/consolidation-${{ steps.file.outputs.date }}" in prompt
    assert '"$RUNNER_TEMP/consolidation-context/context.md"' in prompt


def test_prompt_keeps_the_hard_limits():
    prompt = _prompt()
    for limit in (
        "never push to main",
        "never merge",
        "never force-push",
        "never enable auto-merge",
        "never delete branches",
        "never edit files under .github/",
        "never write to issues or PRs other than your own Consolidation PR",
        "Never remove or change a rule because it seems unnecessary.",
        "RUN FAILED",
        "$RUNNER_TEMP/run-summary.md",
        "Every ending writes the summary last, also where the runbook does not name it.",
    ):
        assert limit in prompt, f"prompt lost {limit!r}"


def test_report_step_runs_always():
    job = _jobs()["consolidation"]
    report = _step(job, lambda step: step.get("name") == "Report the run")
    assert report["if"] == "always()"
    assert "agent_run_report.py" in report["run"]
