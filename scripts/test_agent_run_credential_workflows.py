"""The credential of every agent run's model step (ADR-0041).

Each claude-code-action step follows a model-free probe step,
scripts/agent_run_credential.py, which decides before the run starts: API
credit through workload identity federation while a one-token call on it
succeeds, else the subscription token. The probe prints the federation
settings as step outputs only on success, and the model step passes the
token only while the federation rule output is empty, so no model step gets
both credentials. test_agent_run_credential.py covers the probe's choices.
"""

from __future__ import annotations

import re
import subprocess

import pytest
from agent_run_workflow_testkit import (
    ACTION,
    CONSOLIDATION,
    FACTORY_IMPLEMENTER,
    MODEL_AUTH_INPUTS,
    PROBE_ENV,
    PROBE_STEP_ID,
    REPO_ROOT,
    RETRO,
    REWORK,
    SKILL_AUDIT,
    WORKFLOWS,
    agent_job,
    model_step,
    step_path,
    step_with_id,
    workflow,
)

MODEL_WORKFLOWS = pytest.mark.parametrize(
    "path", [FACTORY_IMPLEMENTER, SKILL_AUDIT, REWORK, RETRO, CONSOLIDATION], ids=lambda p: p.name
)
TOKEN_GATE = re.compile(
    r"\$\{\{ !(?P<rule>[\w.]+) && secrets\.CLAUDE_CODE_OAUTH_TOKEN \|\| '' \}\}"
)
PROBE_RUN = re.compile(
    r'python3 "?(\$FACTORY_DIR/)?scripts/agent_run_credential\.py"? >> "\$GITHUB_OUTPUT"'
)


@MODEL_WORKFLOWS
def test_the_model_runs_on_the_credential_the_probe_chose(path):
    job = agent_job(path)
    inputs = model_step(job)["with"]
    assert {name: inputs.get(name) for name in MODEL_AUTH_INPUTS} == MODEL_AUTH_INPUTS
    assert "anthropic_api_key" not in inputs, "a key would win over federation"
    assert job["permissions"]["id-token"] == "write", "federation exchanges the OIDC token"


@MODEL_WORKFLOWS
def test_the_probe_runs_right_before_the_model_step_and_only_when_it_does(path):
    job = agent_job(path)
    probe, model = step_with_id(job, PROBE_STEP_ID), model_step(job)
    assert job["steps"].index(probe) == job["steps"].index(model) - 1
    assert probe.get("if") == model.get("if"), "no probe call for a model step that skips"
    assert {name: probe["env"].get(name) for name in PROBE_ENV} == PROBE_ENV
    assert "secrets." not in str(probe), "the probe never sees the subscription token"
    assert PROBE_RUN.fullmatch(probe["run"]), probe["run"]


def test_no_model_step_can_get_both_credentials():
    """In every workflow, the token passes only while the action's federation switch is empty."""
    steps = [
        step
        for path in sorted(WORKFLOWS.glob("*.yml"))
        for job in workflow(path)["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith(ACTION)
    ]
    assert len(steps) >= 5, "the glob must find the model steps"
    for step in steps:
        inputs = step["with"]
        gate = TOKEN_GATE.fullmatch(inputs["claude_code_oauth_token"])
        assert gate, inputs["claude_code_oauth_token"]
        # The action uses federation only with the rule input set (workload-identity.ts).
        assert inputs["anthropic_federation_rule_id"] == f"${{{{ {gate['rule']} }}}}"
        assert gate["rule"] == f"steps.{PROBE_STEP_ID}.outputs.federation_rule_id"
        for name in ("anthropic_organization_id", "anthropic_service_account_id"):
            assert inputs[name].startswith(f"${{{{ steps.{PROBE_STEP_ID}.outputs."), name
        assert "anthropic_api_key" not in inputs


@MODEL_WORKFLOWS
def test_without_the_switch_the_probe_step_writes_no_output(path, tmp_path):
    probe = step_with_id(agent_job(path), PROBE_STEP_ID)
    output = tmp_path / "output"
    output.write_text("", encoding="utf-8")
    env = {name: "" for name in PROBE_ENV}
    env.update(FACTORY_DIR=str(REPO_ROOT), GITHUB_OUTPUT=str(output), PATH=step_path())
    run = subprocess.run(  # noqa: S603 -- runs the workflow's own probe step.
        ["bash", "-e", "-c", probe["run"]],  # noqa: S607 -- bash intentionally resolves from PATH.
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert output.read_text(encoding="utf-8") == ""
    assert "ANTHROPIC_FEDERATION_RULE_ID is empty" in run.stderr
