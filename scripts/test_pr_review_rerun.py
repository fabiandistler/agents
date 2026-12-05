"""The `review:rerun` label (ADR-0027): a person's request for a fresh review of the same head.

Adding the label runs assess, review and publish as a push would; publish takes
it off when the run ends, through its verdict write or its last step.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

import factory_repo_setup
import pr_apply
import pr_plan
import pytest
from pr_context_testkit import make_context
from pr_labels import RERUN
from pr_publish_testkit import label_action, make_assessment, make_review
from pr_workflow_testkit import job_named, load_workflow_text, normalize, parse_workflow, steps_of


@pytest.fixture(scope="module")
def workflow() -> dict[Any, Any]:
    return parse_workflow(load_workflow_text())


def clear_step(workflow: dict[Any, Any]) -> dict[str, Any]:
    step = steps_of(job_named(workflow, "publish"))[-1]
    assert step.get("name") == "Take review:rerun off", "removing the label is publish's last step"
    return step


def test_the_label_starts_the_assessment_only_from_a_person(workflow):
    # Review and publish need the assessment, so this starts the whole review.
    assert normalize(job_named(workflow, "assess").get("if")) == (
        "github.event.action != 'labeled' || "
        f"(github.event.label.name == '{RERUN}' && github.event.sender.type != 'Bot')"
    )


def test_each_label_keeps_its_own_concurrency_group(workflow):
    # In the push group a rerun would cut a push's hold short.
    group = normalize(workflow["concurrency"]["group"])
    assert "format('-label-{0}', github.event.label.name)" in group
    assert RERUN not in group, "review:rerun must not get a group of its own making"


def test_publish_ends_a_rerun_even_after_a_failure_without_failing_the_run(workflow):
    step = clear_step(workflow)
    assert normalize(step.get("if")) == (
        f"!cancelled() && github.event.action == 'labeled' && github.event.label.name == '{RERUN}'"
    ), "it runs after a failed step too, and never on a manual run"
    # A red run would make the Rework gate ignore the review it published.
    assert step.get("continue-on-error") is True
    assert (
        step["run"]
        .rstrip()
        .endswith('python3 "$RUNNER_TEMP/factory/scripts/pr_apply.py" --plan rerun.json --write')
    )


@pytest.mark.skipif(shutil.which("jq") is None, reason="the step builds its plan with jq")
def test_the_step_plans_one_removal_that_tolerates_a_missing_label(workflow, tmp_path):
    build = clear_step(workflow)["run"].split("python3")[0]
    env = {"GITHUB_REPOSITORY": "fabiandistler/agents", "PR": "42", "PATH": "/usr/bin:/bin"}
    subprocess.run(  # noqa: S603 -- runs the workflow's own jq command, no outside input.
        ["bash", "-euc", build],  # noqa: S607 -- bash resolves from PATH.
        cwd=tmp_path,
        env=env,
        check=True,
    )
    plan = json.loads((tmp_path / "rerun.json").read_text(encoding="utf-8"))

    [operation] = pr_apply.resolve_operations(plan)

    assert (operation.method, operation.path, operation.tolerate) == (
        "DELETE",
        "/repos/fabiandistler/agents/issues/42/labels/review%3Arerun",
        "missing",
    )


@pytest.mark.parametrize(
    "review",
    [make_review(), make_review(status="skipped", verdict=None, risk=None)],
    ids=["verdict", "skipped review"],
)
def test_the_published_verdict_takes_the_label_off(review):
    context = make_context(labels=["review:concerns", RERUN])
    plan = pr_plan.plan_publish(context, make_assessment(), review)
    assert RERUN in label_action(plan)["remove"]


def test_a_push_takes_the_label_off_with_the_verdict():
    plan = pr_plan.plan_hold(make_context(labels=["review:pass", RERUN]), "synchronize")
    removed = [label for action in plan["actions"] for label in action.get("remove", [])]
    assert removed == ["review:pass", RERUN]


def test_the_setup_wizard_creates_the_label():
    assert factory_repo_setup.required_labels()[-1] == RERUN
