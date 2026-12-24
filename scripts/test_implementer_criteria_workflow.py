"""The implementer's pinned criteria step (ADR-0042, #1537); split from
test_factory_implementer_workflow.py for size."""

import subprocess

from agent_run_workflow_testkit import (
    FACTORY_IMPLEMENTER,
    REPO_ROOT,
    agent_job,
    model_step,
    step_path,
    step_with_id,
)


def test_the_model_prompt_includes_the_factory_criteria_in_a_foreign_repo(tmp_path):
    job = agent_job(FACTORY_IMPLEMENTER)
    step = step_with_id(job, "criteria")
    model = model_step(job)
    assert job["steps"].index(step) < job["steps"].index(model)
    assert step["env"]["FACTORY_DIR"] == "${{ steps.factory.outputs.dir }}"
    prompt = model["with"]["prompt"]
    assert "instruction fragments 20–60" in prompt
    assert ".claude/skills/tdd/SKILL.md" in prompt
    assert "This harness takes precedence" in prompt
    assert "AGENTS.md/CLAUDE.md, then the criteria" in prompt
    assert "Do not run a separate code review" in prompt
    assert "${{ steps.criteria.outputs.criteria }}" in prompt

    # A caller repository can carry its own files with the same names.
    (tmp_path / "factory_prompt.py").write_text(
        "raise RuntimeError('caller module')", encoding="utf-8"
    )
    output = tmp_path / "output"
    run = subprocess.run(  # noqa: S603 -- runs the workflow's pinned criteria step.
        ["bash", "-e", "-c", step["run"]],  # noqa: S607 -- bash from PATH.
        cwd=tmp_path,
        env={
            "FACTORY_DIR": str(REPO_ROOT),
            "GITHUB_OUTPUT": str(output),
            "PATH": step_path(),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    header, *criteria, delimiter = output.read_text(encoding="utf-8").splitlines()
    assert header == f"criteria<<{delimiter}"
    for heading in (
        "## Coding standards",
        "## Module design",
        "## Python",
        "## R",
        "## Shell scripts",
        "## Development best practices",
        "## Code comments",
        "# Test-Driven Development",
    ):
        assert heading in criteria
    assert "## Bug fixing" not in criteria
