"""The repair models receive their coding criteria from the pinned factory.

The implementer's use of the same emitter is tested in test_implementer_criteria_workflow.py.
"""

import os
import subprocess
from pathlib import Path

import pytest
import yaml
from factory_prompt import CODING_CRITERIA_SOURCES, read_criteria

FACTORY_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("workflow", "job", "prepare"),
    [("rework", "rework", "prepare"), ("conflict-merge", "fix", "gate")],
)
def test_repair_prompt_receives_pinned_fragments(workflow, job, prepare, tmp_path):
    path = FACTORY_ROOT / ".github" / "workflows" / f"factory-{workflow}.yml"
    steps = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"][job]["steps"]
    model = next(step for step in steps if step.get("id") == "claude")
    prompt = model["with"]["prompt"]
    assert "instruction fragments 20–60" in prompt
    assert "takes precedence" in prompt
    assert "AGENTS.md/CLAUDE.md, then" in prompt
    assert f"${{{{ steps.{prepare}.outputs.criteria }}}}" in prompt

    preparation = next(step for step in steps[: steps.index(model)] if step.get("id") == prepare)
    assert preparation["env"]["FACTORY_DIR"] == "${{ steps.factory.outputs.dir }}"
    criteria_command = preparation["run"].splitlines()[-1]
    output = tmp_path / "github-output"
    (tmp_path / "factory_prompt.py").write_text("raise AssertionError('caller module imported')\n")
    subprocess.run(  # noqa: S603 - runs the checked-in workflow command
        ["bash", "-e", "-c", criteria_command],  # noqa: S607 - matches the runner shell
        cwd=tmp_path,
        env={
            **os.environ,
            "FACTORY_DIR": str(FACTORY_ROOT),
            "GITHUB_OUTPUT": str(output),
            "PYTHONPATH": str(tmp_path),
        },
        check=True,
    )
    header, *body, delimiter = output.read_text(encoding="utf-8").splitlines()
    assert header == f"criteria<<{delimiter}"
    assert "\n".join(body) + "\n" == read_criteria(*CODING_CRITERIA_SOURCES)


def test_coding_criteria_are_the_fragments_20_to_60_in_order():
    fragments = (FACTORY_ROOT / "instructions").glob("[2-6][0-9]-*.md")
    expected = sorted(str(path.relative_to(FACTORY_ROOT)) for path in fragments)
    assert list(CODING_CRITERIA_SOURCES) == expected
