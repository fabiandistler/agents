"""Guardrails for the fix and push jobs of factory-conflict-merge.yml (spec #1461, ADR-0040).

Spec revision 2026-12-15: the fix job resolves and bundles the merge without
a token that can push, and the push job pushes the bundle with the Claude
GitHub App token through one allowed command. In the fix job the model only
resolves and submits; a plain step after it runs the check command, commits
and bundles (run 49603865875). Each leg checks the gate's values with
``conflict_merge_gate.py receive`` before any step uses them; the model-free
steps run here through bash, over the throwaway repository of
test_conflict_merge_push.py.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import conflict_merge_push as cmp
import pytest
from agent_run_workflow_testkit import (
    ACTION,
    EXPRESSION,
    REPO_ROOT,
    WORKFLOWS,
    checkouts,
    model_step,
    named_step,
    report_step,
    step_path,
    step_with_id,
    workflow,
)
from conflict_merge_checks import CHECK_LOG
from test_conflict_merge_push import BRANCH, CONFLICTED, PR, REPO, conflicted_checkout

FACTORY = WORKFLOWS / "factory-conflict-merge.yml"
PROMPT_FILE = REPO_ROOT / "scripts" / "conflict_merge_prompt.md"
MAIN, HEAD = "c" * 40, "a" * 40
LEG_ENV = {
    "PR": "${{ matrix.fix.number }}",
    "BRANCH": "${{ matrix.fix.branch }}",
    "HEAD_SHA": "${{ matrix.fix.head_sha }}",
    "MAIN_SHA": "${{ needs.gate.outputs.main }}",
}
ARTIFACT = "conflict-merge-${{ matrix.fix.number }}"
SETTINGS = "${{ runner.temp }}/agent-run-settings.json"
PUSH_TOOL = "${{ steps.gate.outputs.push }}"
SUBSCRIPTION_TOKEN = "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"  # noqa: S105 -- a reference
BUNDLE_STEP = "Check, commit and bundle the resolution"


def _jobs() -> dict:
    return workflow(FACTORY)["jobs"]


def _uses(job: dict, action: str) -> list[dict]:
    return [step for step in job["steps"] if step.get("uses", "").startswith(action)]


def _run_step(step: dict, env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603 -- runs the workflow's own step.
        ["bash", "-e", "-c", step["run"]],  # noqa: S607 -- bash intentionally resolves from PATH.
        cwd=cwd,
        env={"PATH": step_path(), "GITHUB_REPOSITORY": REPO, **env},
        capture_output=True,
        text=True,
        check=False,
    )


def _outputs(path: Path) -> dict[str, str]:
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines())


def _leg_env(tmp_path: Path, **values: str) -> dict[str, str]:
    output = tmp_path / "github-output"
    output.write_text("", encoding="utf-8")
    env = {"PR": str(PR), "BRANCH": BRANCH, "HEAD_SHA": HEAD, "MAIN_SHA": MAIN}
    env.update(values)
    env.update(
        FACTORY_DIR=str(REPO_ROOT),
        RUNNER_TEMP=str(tmp_path),
        GITHUB_OUTPUT=str(output),
        DEFAULT_BRANCH="main",
    )
    return env


@pytest.mark.parametrize(
    ("name", "needs", "condition", "timeout", "permissions"),
    [
        ("fix", "gate", "needs.gate.outputs.fixes != '[]'", 60, {"contents": "read"}),
        (
            "push",
            ["gate", "fix"],
            (
                "${{ !cancelled() && needs.gate.result == 'success'"
                " && needs.gate.outputs.fixes != '[]' }}"
            ),
            10,
            {"id-token": "write"},
        ),
    ],
)
def test_each_leg_runs_one_pull_request_at_a_time_with_its_own_scopes(
    name, needs, condition, timeout, permissions
):
    job = _jobs()[name]
    assert (job["needs"], job["if"], job["timeout-minutes"]) == (needs, condition, timeout)
    # The fix job runs code the model edited: without id-token: write it cannot
    # exchange an OIDC token for the App token. The push job runs no repository code.
    assert job["permissions"] == permissions
    assert job["strategy"] == {
        "matrix": {"fix": "${{ fromJSON(needs.gate.outputs.fixes) }}"},
        "max-parallel": 1,
        "fail-fast": False,
    }
    assert job["env"] == LEG_ENV


def test_one_fix_per_pull_request_at_a_time():
    concurrency = _jobs()["fix"]["concurrency"]
    assert concurrency == {
        "group": "conflict-merge-fix-${{ matrix.fix.number }}",
        "cancel-in-progress": False,
    }


@pytest.mark.parametrize("name", ["fix", "push"])
def test_receive_checks_the_gates_values_before_any_step_uses_them(name):
    job = _jobs()[name]
    steps = job["steps"]
    receive = step_with_id(job, "gate")
    assert "conflict_merge_gate.py" in receive["run"] and '" receive --repo' in receive["run"]
    assert "agent_run_settings.py" in receive["run"], "the guards"
    first_use = next(i for i, step in enumerate(steps) if "steps.gate.outputs" in str(step))
    assert steps.index(receive) < first_use
    # Only the job env carries the raw matrix values, and only into scripts as variables.
    assert "matrix." not in str([step for step in steps if "uses" not in step])


def test_the_fix_job_checks_out_the_received_branch_without_credentials():
    job = _jobs()["fix"]
    (checkout,) = checkouts(job)
    assert checkout["with"] == {
        "ref": "${{ steps.gate.outputs.branch }}",
        "fetch-depth": 0,
        "submodules": "${{ inputs.submodules }}",
        "persist-credentials": False,
    }
    assert checkouts(_jobs()["push"]) == [], "the push job checks out only the factory scripts"


@pytest.mark.parametrize("name", ["fix", "push"])
def test_the_model_runs_on_the_subscription(name):
    """ADR-0041, amendment 2026-12-15: API credit does not cover action runs."""
    model = model_step(_jobs()[name])["with"]
    assert model["claude_code_oauth_token"] == SUBSCRIPTION_TOKEN
    assert model["settings"] == SETTINGS


def test_only_the_push_job_gets_the_app_token():
    fix, push = (model_step(_jobs()[name])["with"] for name in ("fix", "push"))
    # With github_token the action mints no App token (src/github/token.ts).
    assert fix["github_token"] == "${{ secrets.GITHUB_TOKEN }}"  # noqa: S105 -- an expression.
    assert "github_token" not in push
    assert model_step(_jobs()["fix"])["if"] == "steps.classify.outputs.conflict == 'true'"
    assert model_step(_jobs()["push"])["if"] == "steps.gate.outputs.outcome == 'ready'"


def test_the_push_model_may_run_only_the_checked_command():
    model = model_step(_jobs()["push"])["with"]
    assert model["claude_args"] == f'--model haiku --max-turns 3 --allowedTools "Bash({PUSH_TOOL})"'
    assert model["prompt"].rstrip().endswith(PUSH_TOOL)


@pytest.mark.parametrize(
    ("name", "allowed"),
    [
        (
            "fix",
            {
                "steps.gate.outputs.pr",
                "steps.gate.outputs.main",
                "steps.gate.outputs.branch",
                "steps.gate.outputs.head",
                "steps.gate.outputs.criteria",
                "steps.factory.outputs.dir",
                "github.repository",
            },
        ),
        ("push", {"steps.gate.outputs.push"}),
    ],
)
def test_prompts_interpolate_only_checked_values(name, allowed):
    model = model_step(_jobs()[name])["with"]
    assert set(EXPRESSION.findall(model["prompt"])) <= allowed
    assert set(EXPRESSION.findall(model["claude_args"])) <= {
        "steps.gate.outputs.model",
        "steps.gate.outputs.push",
    }


def test_the_fix_prompt_points_at_the_prompt_file():
    prompt = model_step(_jobs()["fix"])["with"]["prompt"]
    assert '"${{ steps.factory.outputs.dir }}/scripts/conflict_merge_prompt.md"' in prompt
    text = " ".join(PROMPT_FILE.read_text(encoding="utf-8").split())
    for rule in (
        (
            "Run every command in the foreground, `submit` included, and wait for its result"
            " before you end your turn"
        ),
        (
            "Give every Bash call `run_in_background: false` and `timeout: 600000`,"
            " and every subagent `run_in_background: false`"
        ),
        "when your turn ends, the run ends and kills anything still running in the background",
        "Never stage, commit, reset, stash, rebase, merge, check out or push yourself.",
        "Never comment, label or write to GitHub.",
    ):
        assert rule in text
    for command in ("submit", "give-up"):
        assert (
            f'python3 "$RUNNER_TEMP/factory/scripts/conflict_merge_push.py" {command}'
            ' --work-dir "$RUNNER_TEMP/conflict-merge"'
        ) in text
    assert set(re.findall(r"`(conflicting-intent|needs-context|unreadable-file)`", text)) == set(
        cmp.GIVE_UP_CATEGORIES
    )


def test_the_fix_prompt_names_no_check_run():
    """Run 49603865875: the check runs in a plain step after the model's turn, not in it."""
    text = " ".join(PROMPT_FILE.read_text(encoding="utf-8").split())
    assert '/conflict_merge_push.py" bundle' not in text
    sentences = [sentence.strip() for sentence in re.split(r"(?<=\.)\s", text)]
    # "check out" and "checked out" name git's checkout, not the check command.
    naming_a_check = [s for s in sentences if re.search(r"\bcheck(?!(?:ed)? out)", s)]
    assert naming_a_check == ["Never run the check command yourself."]


def test_a_plain_step_after_the_model_checks_commits_and_bundles():
    """Run 49603865875: inside the model's tool call the check failed where CI passed."""
    job = _jobs()["fix"]
    steps = job["steps"]
    step = named_step(job, BUNDLE_STEP)
    assert "uses" not in step
    assert steps.index(model_step(job)) < steps.index(step) < steps.index(report_step(job))
    # Also after a failed model step: a resolution submitted before it still
    # gets checked and bundled, and without one bundle leaves its diagnostic.
    assert step["if"] == "${{ !cancelled() && steps.classify.outputs.conflict == 'true' }}"
    assert step["env"] == {
        "FACTORY_DIR": "${{ steps.factory.outputs.dir }}",
        "CHECK_COMMAND": "${{ inputs.check_command }}",
    }
    assert "${{" not in step["run"], "values reach the shell through env only"
    assert '/scripts/conflict_merge_push.py" bundle' in step["run"]
    assert '--check-command="$CHECK_COMMAND"' in step["run"]
    # The check command reaches no step before the model's but the receive check.
    given = [s.get("id", s.get("name")) for s in steps if "inputs.check_command" in str(s)]
    assert given == ["gate", BUNDLE_STEP]


def test_the_plain_step_checks_and_bundles_what_the_model_submitted(tmp_path, monkeypatch):
    checkout = conflicted_checkout(tmp_path, monkeypatch)
    checkout.work_dir = tmp_path / "conflict-merge"
    job = _jobs()["fix"]
    env = _leg_env(tmp_path, HEAD_SHA=checkout.head, MAIN_SHA=checkout.main, SETUP_COMMAND="")
    classified = _run_step(step_with_id(job, "classify"), env, checkout.clone)
    assert classified.returncode == 0, classified.stderr
    checkout.resolve()
    assert checkout.submit() == cmp.EXIT_OK, "the model's call"
    ran = checkout.clone / "check-ran.log"
    assert not ran.exists()
    # No HOME and no git identity in the step's environment: bundle brings its own.
    env["CHECK_COMMAND"] = "touch check-ran.log"
    bundled = _run_step(named_step(job, BUNDLE_STEP), env, checkout.clone)
    assert bundled.returncode == 0, bundled.stderr
    assert ran.exists()
    outcome = checkout.outcome()
    assert outcome is not None and outcome["outcome"] == cmp.READY
    assert (checkout.work_dir / cmp.BUNDLE_FILE).exists()


def test_the_fix_step_merges_main_after_the_setup_command(tmp_path, monkeypatch):
    checkout = conflicted_checkout(tmp_path, monkeypatch)
    step = step_with_id(_jobs()["fix"], "classify")
    env = _leg_env(
        tmp_path,
        HEAD_SHA=checkout.head,
        MAIN_SHA=checkout.main,
        SETUP_COMMAND="touch setup-ran.log",
    )
    run = _run_step(step, env, checkout.clone)
    assert run.returncode == 0, run.stderr
    assert _outputs(Path(env["GITHUB_OUTPUT"])) == {"conflict": "true"}
    assert (checkout.clone / "setup-ran.log").exists()
    merge_head = subprocess.run(
        ["git", "rev-parse", "MERGE_HEAD"],  # noqa: S607
        cwd=checkout.clone,
        capture_output=True,
        text=True,
        check=True,
    )
    assert merge_head.stdout.strip() == checkout.main
    conflicts = json.loads((tmp_path / "conflict-merge" / "conflicts.json").read_text("utf-8"))
    assert conflicts["paths"] == [CONFLICTED]


def test_a_failed_setup_leaves_the_bundle_step_skipped(tmp_path, monkeypatch):
    """The bundle step runs under !cancelled(): only a started merge may set conflict."""
    checkout = conflicted_checkout(tmp_path, monkeypatch)
    step = step_with_id(_jobs()["fix"], "classify")
    env = _leg_env(tmp_path, HEAD_SHA=checkout.head, MAIN_SHA=checkout.main, SETUP_COMMAND="exit 3")
    run = _run_step(step, env, checkout.clone)
    assert run.returncode == 3
    assert _outputs(Path(env["GITHUB_OUTPUT"])) == {}


def test_the_push_step_gets_the_command_only_for_a_ready_fix(tmp_path):
    work = tmp_path / "conflict-merge"
    work.mkdir()
    outcome = {"outcome": cmp.READY, "pull_request": PR, "head": HEAD, "main": MAIN}
    (work / cmp.OUTCOME_FILE).write_text(json.dumps(outcome), encoding="utf-8")
    env = _leg_env(tmp_path)
    run = _run_step(step_with_id(_jobs()["push"], "gate"), env, tmp_path)
    assert run.returncode == 0, run.stderr
    outputs = _outputs(Path(env["GITHUB_OUTPUT"]))
    assert outputs["outcome"] == cmp.READY
    assert outputs["push"] == (
        f"python3 {REPO_ROOT}/scripts/conflict_merge_push.py push-bundle --work-dir {work}"
        f" --repo {REPO} --pr {PR} --branch {BRANCH} --head {HEAD} --main {MAIN}"
    )
    assert (tmp_path / "agent-run-settings.json").exists()


def test_the_push_step_refuses_a_value_the_gate_did_not_check(tmp_path):
    env = _leg_env(tmp_path, BRANCH="agent/x --force")
    run = _run_step(step_with_id(_jobs()["push"], "gate"), env, tmp_path)
    assert run.returncode == 2
    assert "push=" not in Path(env["GITHUB_OUTPUT"]).read_text(encoding="utf-8")


@pytest.mark.parametrize(("name", "job_flag"), [("fix", "--job fix"), ("push", "--job push")])
def test_each_leg_reports_its_outcome_and_hands_it_on(name, job_flag):
    job = _jobs()[name]
    report = report_step(job)
    assert job_flag in report["run"] and "agent_run_report.py" in report["run"]
    assert report["env"]["EXECUTION_FILE"] == "${{ steps.claude.outputs.execution_file }}"
    (upload,) = _uses(job, "actions/upload-artifact@")
    assert upload["with"]["name"] == ARTIFACT
    assert upload["if"] == report["if"]
    assert job["steps"][-1] is upload


def test_the_push_report_shows_why_push_bundle_failed_and_fails_the_job(tmp_path):
    """Run 49617760090: push-bundle recorded nothing and its cause reached no log."""
    work = tmp_path / "conflict-merge"
    work.mkdir()
    ready = {"outcome": cmp.READY, "pull_request": PR, "head": HEAD, "main": MAIN}
    (work / cmp.OUTCOME_FILE).write_text(json.dumps(ready), encoding="utf-8")
    why = "conflict_merge_push.py push-bundle failed: git fetch exited 128"
    (work / cmp.DIAGNOSTIC_FILE).write_text(f"{why}\n::error::forged\n", encoding="utf-8")
    page = tmp_path / "step-summary.md"
    env = _leg_env(tmp_path, EXECUTION_FILE="", GITHUB_STEP_SUMMARY=str(page))
    run = _run_step(report_step(_jobs()["push"]), env, tmp_path)
    assert run.returncode == 1, "a missing outcome still fails the step"
    assert run.stdout.splitlines()[-1].startswith("::error::RUN FAILED: the conflict merge")
    assert f"conflict_merge_gate.py: {cmp.DIAGNOSTIC_FILE}: {why}" in run.stderr.splitlines()
    assert "\n::" not in "\n" + run.stderr
    # agent_run_report.py ran after the outcome check: its diagnosis is on the job page.
    text = page.read_text(encoding="utf-8")
    assert text.startswith("RUN FAILED") and why in text and "No execution file" in text


def test_the_fix_job_hands_on_the_check_log():
    """A checks-red leg's full check output stays on the run page (run 49589387371)."""
    (upload,) = _uses(_jobs()["fix"], "actions/upload-artifact@")
    assert f"/conflict-merge/{CHECK_LOG}" in upload["with"]["path"]


def test_the_push_job_replaces_the_fix_artifact():
    job = _jobs()["push"]
    (download,) = _uses(job, "actions/download-artifact@")
    (upload,) = _uses(job, "actions/upload-artifact@")
    assert download["with"]["name"] == ARTIFACT
    assert upload["with"]["overwrite"] is True


def test_the_legs_stay_within_their_byte_budget():
    """Ticket #1469 capped both jobs at 9,000 bytes; ADR-0040 (2026-12-15) records the overshoot."""
    text = FACTORY.read_text(encoding="utf-8")
    legs = text[text.index("\n  fix:\n") : text.index("\n  handoff:\n")]
    assert len(legs.encode()) <= 11_000
    # #1471: the hand-off job adds at most 3,500 bytes, the file stays at most 18,500.
    assert len(text[text.index("\n  handoff:\n") :].encode()) <= 3_500
    assert len(text.encode()) <= 18_500
    assert (
        sum(
            step.get("uses", "").startswith(ACTION)
            for job in _jobs().values()
            for step in job["steps"]
        )
        == 2
    )


def test_the_handoff_job_runs_after_every_leg_with_only_its_writes():
    """#1471: model-free, after fix and push, whenever the gate listed a fix."""
    jobs = _jobs()
    job = jobs["handoff"]
    assert list(jobs) == ["gate", "fix", "push", "handoff"]
    assert job["needs"] == ["gate", "fix", "push"]
    assert job["if"] == (
        "${{ !cancelled() && needs.gate.result == 'success' && needs.gate.outputs.fixes != '[]' }}"
    )
    assert job["permissions"] == {"pull-requests": "write", "issues": "write"}
    assert checkouts(job) == []
    assert not any(step.get("uses", "").startswith(ACTION) for step in job["steps"])
    (download,) = _uses(job, "actions/download-artifact@")
    assert download["with"] == {
        "pattern": "conflict-merge-*",
        "path": "${{ runner.temp }}/outcomes",
    }
    assert download["continue-on-error"] is True
    run = job["steps"][-1]
    assert run["env"]["FIXES"] == "${{ needs.gate.outputs.fixes }}"
    assert run["env"]["MAIN_SHA"] == "${{ needs.gate.outputs.main }}"
    assert "conflict_merge_handoff.py" in run["run"] and "--write" in run["run"]
    assert not any("${{" in line for line in run["run"].splitlines()), "values go through env"
