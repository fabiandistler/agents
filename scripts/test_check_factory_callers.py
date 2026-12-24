"""Tests for the caller check: check_factory_callers.py and factory-caller-check.yml."""

from __future__ import annotations

import json
import os
from pathlib import Path

import check_factory_callers as check
import pytest
from agent_run_workflow_testkit import REPO_ROOT, WORKFLOWS, step_path, workflow
from new_smells_testkit import commit_all, git, run

CALL = "fabiandistler/agents/.github/workflows/factory-build.yml"
LOCAL = "./.github/workflows/factory-local.yml"
# The called workflow at the old pin, and at the new one, which asks for more.
OLD = """\
on: {workflow_call: {inputs: {command: {required: true}, model: {}}, secrets: {TOKEN: }}}
permissions: {}
jobs: {build: {permissions: {contents: read}}}
"""
NEW_CALL = """\
on:
  workflow_call:
    inputs: {command: {required: true}, paths: {required: true}}
    secrets: {TOKEN: {required: true}}
"""
NEW = f"""{NEW_CALL}
permissions: {{}}
jobs:
  publish: {{permissions: {{contents: read, issues: write, id-token: write}}}}
  build: {{permissions: {{contents: write, issues: read}}}}
"""
BARE_JOB = f"{NEW_CALL}jobs: {{build: {{}}}}\n"
FITS_OLD = {"permissions": {"contents": "read"}, "with": {"command": "make", "model": "opus"}}
ARGUMENTS = {"with": {"command": "make", "paths": "docs/"}, "secrets": {"TOKEN": "t"}}
GRANTS = {"permissions": {"contents": "write", "issues": "write", "id-token": "write"}}


@pytest.fixture
def pins(tmp_path, monkeypatch) -> list[str]:
    """The factory's commits with OLD and NEW; the working directory is an empty checkout."""
    factory, checkout = tmp_path / "factory", tmp_path / "checkout"
    for root in (factory, checkout):
        (root / check.WORKFLOWS_DIR).mkdir(parents=True)
    git(factory, "init", "--quiet")
    commits = []
    for text in (OLD, NEW):
        (factory / check.WORKFLOWS_DIR / "factory-build.yml").write_text(text)
        commit_all(factory, "pin")
        commits.append(git(factory, "rev-parse", "HEAD").strip())
    monkeypatch.setattr(check, "FACTORY_URL", factory.as_uri())
    monkeypatch.chdir(checkout)
    return commits


def write_caller(name: str, uses: str, job: dict, **top_level: object) -> None:
    document = {**top_level, "jobs": {"run": {**job, "uses": uses}}}
    Path(check.WORKFLOWS_DIR, name).write_text(json.dumps(document))  # JSON is YAML too.


def test_callers_that_fit_their_own_pin_print_one_line_with_the_count(pins, capsys):
    write_caller("old.yml", f"{CALL}@{pins[0]}", FITS_OLD)
    write_caller("new.yaml", f"{CALL}@{pins[1]}", {**ARGUMENTS, **GRANTS})
    write_caller("other.yml", "someone/else/.github/workflows/factory-build.yml@v1", {})

    assert check.main([]) == 0
    assert capsys.readouterr().out == "2 factory callers fit the workflows they call\n"


def test_every_misfit_of_every_caller_is_one_line(pins, assert_exit_cause):
    write_caller("a.yml", f"{CALL}@{pins[1]}", FITS_OLD)
    write_caller("b.yml", f"{CALL}@{pins[0]}", FITS_OLD)
    write_caller("c.yml", f"{CALL}@{pins[1]}", {**ARGUMENTS, **GRANTS, "secrets": {"TOKNE": "t"}})

    _, stderr = assert_exit_cause(check.main([]), 1)
    a, c = (f".github/workflows/{x}.yml: job run calls {CALL}@{pins[1]}, which" for x in "ac")
    assert stderr.splitlines() == [
        f"{a} asks for `contents: write`; the job grants `contents: read`",
        f"{a} asks for `issues: write`; the job grants `issues: none`",
        f"{a} asks for `id-token: write`; the job grants `id-token: none`",
        f"{a} requires input `paths`; the job does not pass it",
        f"{a} declares no input `model`; the job passes it",
        f"{a} requires secret `TOKEN`; the job does not pass it",
        f"{c} requires secret `TOKEN`; the job does not pass it",
        f"{c} declares no secret `TOKNE`; the job passes it",
    ]


def test_a_pin_that_cannot_be_read_does_not_hide_the_other_misfits(pins, assert_exit_cause):
    write_caller("a.yml", f"{CALL}@{'1' * 40}", FITS_OLD)
    write_caller("b.yml", f"{CALL}.gone@{pins[0]}", FITS_OLD)
    write_caller("c.yml", LOCAL, {})
    write_caller("d.yml", f"{CALL}@{pins[1]}", {**GRANTS, "with": ARGUMENTS["with"]})

    lines = assert_exit_cause(check.main([]), 1)[1].splitlines()
    causes = (
        "which cannot be read: fatal: ",
        "does not exist in",
        f"{LOCAL}, which does not exist",
        "requires secret `TOKEN`",
    )
    assert all(cause in line for cause, line in zip(causes, lines, strict=True)), lines


@pytest.mark.parametrize(
    ("called", "job", "top_level", "fits"),
    [
        pytest.param(NEW, {}, GRANTS, True, id="workflow-grants"),
        pytest.param(NEW, {"permissions": {}}, GRANTS, False, id="job-replaces-workflow"),
        pytest.param(NEW, {}, {}, False, id="undeclared-grants-nothing"),
        pytest.param(NEW, {"permissions": "write-all"}, {}, True, id="write-all"),
        pytest.param(NEW, {"permissions": "read-all"}, {}, False, id="read-all"),
        pytest.param(NEW, {"secrets": "inherit"}, GRANTS, True, id="secrets-inherit"),
        pytest.param(BARE_JOB, {}, {}, True, id="called-job-takes-the-grant"),
        pytest.param(f"{BARE_JOB}permissions: {{issues: read}}", {}, {}, False, id="workflow-asks"),
    ],
)
def test_every_form_of_permissions_and_secrets(pins, called, job, top_level, fits):
    Path(LOCAL).write_text(called)
    write_caller("form.yml", LOCAL, {**ARGUMENTS, **job}, **top_level)

    assert check.main([]) == (0 if fits else 1)


def test_a_caller_without_permissions_is_told_so(pins, assert_exit_cause):
    write_caller("a.yml", f"{CALL}@{pins[0]}", {"with": {"command": "make"}})

    _, stderr = assert_exit_cause(check.main([]), 1)
    assert stderr.endswith("asks for `contents: read`; the job declares no permissions\n")


def test_a_directory_without_a_factory_caller_is_a_usage_error(pins, assert_exit_cause):
    with pytest.raises(SystemExit) as stopped:
        check.main([])
    assert "no factory caller" in assert_exit_cause(stopped.value.code, 2)[1]


def test_the_reusable_workflow_only_reads_and_passes_this_repository(tmp_path):
    called = workflow(WORKFLOWS / "factory-caller-check.yml")
    (job,) = called["jobs"].values()
    assert called[True] == {"workflow_call": None}, "no input, no secret"
    assert (called["permissions"], job["permissions"]) == ({}, {"contents": "read"})
    # The last step, with a pip that only prints what it would install.
    pip = tmp_path / "pip"
    pip.write_text('#!/bin/sh\necho "$@"\n')
    pip.chmod(0o755)
    env = {"FACTORY_DIR": str(REPO_ROOT), "PATH": f"{tmp_path}{os.pathsep}{step_path()}"}
    done = run(["bash", "-c", job["steps"][-1]["run"]], cwd=REPO_ROOT, env=env)
    assert done.returncode == 0, done.stderr
    assert "install --quiet pyyaml==" in done.stdout
