"""The implementer's pre-check step (#1475); split from test_agent_run_workflows.py for size."""

import subprocess
from pathlib import Path

import implementer_precheck
from agent_run_workflow_testkit import (
    FACTORY_IMPLEMENTER,
    REPO_ROOT,
    agent_job,
    model_step,
    named_step,
    step_path,
    step_with_id,
)
from test_agent_run_workflows import _run_report

PRECHECK_COMMAND = (
    'python3 "$FACTORY_DIR/scripts/implementer_precheck.py" --repo "$REPO" \\\n'
    '  --issue "$ISSUE" --summary "$RUNNER_TEMP/run-summary.md" --job-name implement \\\n'
    '  --branch-prefix "$BRANCH_PREFIX" --queue-workflow "$QUEUE_WORKFLOW" >> "$GITHUB_OUTPUT"'
)


def test_implementer_decides_write_free_stops_before_the_model_step():
    """A pre-check stop skips the model step; the claim stays the model's first write."""
    job = agent_job(FACTORY_IMPLEMENTER)
    steps = job["steps"]
    precheck = step_with_id(job, "precheck")
    model = model_step(job)
    prepare = named_step(job, "Prepare the check command and the guards")
    criteria = step_with_id(job, "criteria")
    assert steps.index(prepare) < steps.index(precheck)
    # Only the read-only criteria step sits between the pre-check and the model.
    assert steps[steps.index(precheck) + 1 : steps.index(model)] == [criteria]
    assert criteria["if"] == "steps.precheck.outputs.stop == ''"
    assert "if" not in precheck and "continue-on-error" not in precheck, "a failure stops the job"
    assert model["if"] == "steps.precheck.outputs.stop == ''"
    assert precheck["env"] == {
        "GITHUB_TOKEN": "${{ github.token }}",
        "FACTORY_DIR": "${{ steps.factory.outputs.dir }}",
        "REPO": "${{ github.repository }}",
        "ISSUE": "${{ steps.issue.outputs.number }}",
        "BRANCH_PREFIX": "${{ steps.setup.outputs.branch_prefix }}",
        "QUEUE_WORKFLOW": "${{ steps.setup.outputs.queue_workflow }}",
    }
    assert " ".join(precheck["run"].split()) == " ".join(PRECHECK_COMMAND.split())
    summary = '--summary "$RUNNER_TEMP/run-summary.md"'
    assert summary in model["with"]["prompt"], "the claim and the pre-check share the summary"


def _run_precheck(tmp_path: Path) -> tuple[subprocess.CompletedProcess, Path, Path]:
    """Run the pre-check step against this checkout without a token: no API call."""
    runner_temp = tmp_path / "precheck-runner"
    runner_temp.mkdir()
    output = tmp_path / "output"
    result = subprocess.run(  # noqa: S603 -- runs the workflow's own pre-check step.
        ["bash", "-e", "-c", step_with_id(agent_job(FACTORY_IMPLEMENTER), "precheck")["run"]],  # noqa: S607
        env={
            "GITHUB_TOKEN": "",
            "FACTORY_DIR": str(REPO_ROOT),
            "REPO": "owner/repo",
            "ISSUE": "12",
            "BRANCH_PREFIX": "agent/issue-",
            "QUEUE_WORKFLOW": "implementer-queue.yml",
            "GITHUB_WORKFLOW_REF": "owner/repo/.github/workflows/implementer.yml@refs/heads/main",
            "GITHUB_RUN_ID": "4242",
            "RUNNER_TEMP": str(runner_temp),
            "GITHUB_OUTPUT": str(output),
            "PATH": step_path(),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return result, runner_temp / "run-summary.md", output


def test_a_failed_precheck_fails_the_step_and_the_report(tmp_path):
    result, summary, output = _run_precheck(tmp_path)
    assert result.returncode == implementer_precheck.EXIT_FAILED, result.stderr
    assert output.read_text(encoding="utf-8") == "", "no stop: the model step is skipped anyway"
    code, text = _run_report(
        agent_job(FACTORY_IMPLEMENTER), tmp_path, summary.read_text(encoding="utf-8")
    )
    assert code != 0
    assert "RUN FAILED: claim pre-check (GITHUB_TOKEN is not set)" in text
