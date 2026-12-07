"""Tests for scripts/pr_publish_step.py, the publish step of factory-pr-review.yml.

The step's switches reaching the publisher (quiet_logs, fail_on_unavailable)
are tested from the workflow side in test_pr_workflow_caller_inputs.py; these
tests pin the write guard, the printed plan and the exit status.
"""

from __future__ import annotations

import json
import sys

import pr_cli
import pr_publish
import pr_publish_step
import pytest
from pr_publish_testkit import (
    NUMBER,
    REPO,
    FakeGitHub,
    make_assessment,
    make_review,
    write_calls,
    write_json,
)

RUN_URL = f"https://github.com/{REPO}/actions/runs/1"


def step_env(tmp_path, **overrides: str) -> dict[str, str]:
    env = {
        "GITHUB_REPOSITORY": REPO,
        "PR": str(NUMBER),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        "RUN_URL": RUN_URL,
        "WRITE": "false",
        "QUIET_LOGS": "false",
        "FAIL_ON_UNAVAILABLE": "false",
    }
    return {**env, **overrides}


@pytest.mark.parametrize(("write", "flag"), [("true", ["--write"]), ("false", [])])
def test_both_paths_plan_from_a_fresh_fetch_and_only_write_true_writes(tmp_path, write, flag):
    arguments = pr_publish_step.publish_arguments(step_env(tmp_path, WRITE=write))

    # The dry run re-fetches as the write path does: it re-checks the head SHA
    # and runs the current policy, never the assess-time context.
    assert arguments == [
        "--live",
        *("--repo", REPO, "--pr", str(NUMBER)),
        *("--assessment", "assessment.json", "--review", "review.json"),
        *("--summary", str(tmp_path / "summary.md"), "--status-url", RUN_URL),
        *flag,
    ]


@pytest.mark.parametrize("value", ["True", "1", "yes", ""])
def test_only_the_exact_value_true_sets_a_switch(tmp_path, value):
    env = step_env(tmp_path, WRITE=value, QUIET_LOGS=value, FAIL_ON_UNAVAILABLE=value)

    assert pr_publish_step.publish_arguments(env)[-1] == RUN_URL


def test_the_plan_is_printed_after_a_failed_publish_and_its_status_kept(tmp_path, capsys):
    def failing(arguments: list[str]) -> int:
        print('{"plan": "printed"}')
        print("pr_publish.py: a write failed", file=sys.stderr)
        return pr_cli.EXIT_ACTION_FAILED

    code = pr_publish_step.main([], env=step_env(tmp_path), publish=failing)

    stdout, stderr = capsys.readouterr()
    assert code == pr_cli.EXIT_ACTION_FAILED
    assert stdout == '{"plan": "printed"}\n'
    assert "a write failed" in stderr


def test_a_crashed_publisher_still_prints_what_it_planned(tmp_path, capsys):
    def crashing(arguments: list[str]) -> int:
        print("partial plan")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        pr_publish_step.main([], env=step_env(tmp_path), publish=crashing)

    assert capsys.readouterr().out == "partial plan\n"


def test_a_dry_run_with_the_real_publisher_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path, "assessment.json", make_assessment())
    write_json(tmp_path, "review.json", make_review())
    fake = FakeGitHub(["abc1234"])

    code = pr_publish_step.main(
        [], env=step_env(tmp_path), publish=lambda arguments: pr_publish.main(arguments, fake)
    )

    assert code == pr_cli.EXIT_OK
    assert json.loads(capsys.readouterr().out)["status"] == "planned"
    assert write_calls(fake) == []
    assert "PR review decision" in (tmp_path / "summary.md").read_text(encoding="utf-8")


def test_help_prints_the_usage():
    assert pr_publish_step.main(["--help"], env={}, publish=_never) == pr_cli.EXIT_OK


def test_an_argument_is_a_usage_error(tmp_path, assert_exit_cause):
    code = pr_publish_step.main(["--write"], env=step_env(tmp_path), publish=_never)

    _, stderr = assert_exit_cause(code, pr_cli.EXIT_USAGE)
    assert "unknown argument: --write" in stderr


def _never(arguments: list[str]) -> int:
    raise AssertionError("the publisher must not run")
