"""Structure tests for the reusable PR review (.github/workflows/factory-pr-review.yml).

The workflow is the trust boundary of the pipeline: it decides which credential
each stage holds and guarantees that the pull request head is never checked out
or executed. Each safety property is asserted on its own, so removing one names
itself in the failing test instead of hiding behind a generic YAML comparison.
This module holds the trigger, the inputs, the permissions and the run-wide
invariants; the per-job tests live in test_pr_workflow_assess_review.py,
test_pr_workflow_hold.py, test_pr_workflow_publish.py and
test_pr_workflow_release.py, and this repository's caller is tested in
test_pr_review_caller.py.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
from pr_workflow_testkit import (
    FACTORY_ENV,
    FACTORY_SCRIPTS,
    HOLD_CONDITION,
    JOB_NAMES,
    MODEL_KEY,
    PIPELINE_CLIS,
    REPO_ROOT,
    downloaded_names,
    job_named,
    jobs_of,
    load_workflow_text,
    normalize,
    parse_workflow,
    run_containing,
    runs_of,
    steps_of,
    triggers_of,
    upload_steps,
    uploaded_names,
)


@pytest.fixture(scope="module")
def workflow_text() -> str:
    return load_workflow_text()


@pytest.fixture(scope="module")
def workflow(workflow_text: str) -> dict[Any, Any]:
    return parse_workflow(workflow_text)


def test_the_pipeline_is_only_callable(workflow: dict[Any, Any]) -> None:
    # The triggers live in each caller; a direct trigger here would run the
    # pipeline without the caller's permission cap.
    assert list(triggers_of(workflow)) == ["workflow_call"], (
        f"the reusable pipeline triggers only on workflow_call; found {list(triggers_of(workflow))}"
    )


# Name -> (type, default) of every input a caller may pass (#792).
CALLER_INPUTS = {
    "pr": ("string", ""),
    "dry_run": ("boolean", True),
    "skip_head_prefixes": ("string", ""),
    "standards_path": ("string", ""),
    "fail_on_unavailable": ("boolean", False),
    "quiet_logs": ("boolean", False),
    "setup_command": ("string", ""),
}


def test_the_inputs_default_to_todays_behaviour(workflow: dict[Any, Any]) -> None:
    inputs = triggers_of(workflow)["workflow_call"].get("inputs") or {}
    found = {
        name: (spec.get("type"), spec.get("default"), spec.get("required"))
        for name, spec in inputs.items()
    }
    expected = {name: (kind, default, False) for name, (kind, default) in CALLER_INPUTS.items()}
    assert found == expected, "a caller that passes nothing must get the review as it was"


def test_the_model_token_is_the_one_required_secret(workflow: dict[Any, Any]) -> None:
    secrets = triggers_of(workflow)["workflow_call"].get("secrets")
    assert secrets == {MODEL_KEY: {"required": True}}


def test_default_permissions_are_empty(workflow: dict[Any, Any]) -> None:
    assert "permissions" in workflow, "the workflow must declare top-level permissions explicitly"
    assert workflow["permissions"] == {}, (
        "top-level permissions must be empty; every job opts in to its own scope"
    )


def test_the_pipeline_has_exactly_its_five_jobs(workflow: dict[Any, Any]) -> None:
    assert set(jobs_of(workflow)) == JOB_NAMES, (
        f"the pipeline is {sorted(JOB_NAMES)}; found {sorted(jobs_of(workflow))}"
    )


GUARDED_WRITE = re.compile(
    r'if \[ "\$WRITE" = "true" \]; then\n(?P<write>.*?)\n\s*else\n(?P<dry>.*?)\n\s*fi\n',
    re.DOTALL,
)


def test_the_write_flag_appears_once_in_the_guarded_publish_branch(
    workflow: dict[Any, Any], workflow_text: str
) -> None:
    assert workflow_text.count("--write") == 4, (
        "the write flag belongs to exactly four invocations: the guarded publish step, "
        "and the hold, the release and the review:rerun removal, which never run on a "
        "manual run"
    )
    for name, job in jobs_of(workflow).items():
        for step in steps_of(job):
            if "--write" in str(step.get("run", "")):
                assert name in {"publish", "hold", "release"}, f"job {name!r} must not write"
                assert (
                    name in {"hold", "release"}
                    or "WRITE" in step["run"]
                    or "'labeled'" in step["if"]
                )
    assert normalize(job_named(workflow, "hold").get("if")) == HOLD_CONDITION, (
        "the hold writes unguarded, so it must never run on workflow_dispatch"
    )
    assert normalize(job_named(workflow, "release").get("if")).startswith(
        "github.event.action == 'labeled' && "
    ), "the release writes unguarded, so it must never run on workflow_dispatch"

    command = run_containing(job_named(workflow, "publish"), "scripts/pr_publish.py")
    match = GUARDED_WRITE.search(command)
    assert match is not None, "the publish step needs a WRITE-guarded branch and a dry-run branch"

    write_branch = match.group("write")
    assert "--write" in write_branch
    assert "--live" in write_branch, "the write path re-fetches the pull request"
    assert '--pr "$PR"' in write_branch
    assert "github.repository" in write_branch
    assert "--assessment assessment.json" in write_branch
    assert "--review review.json" in write_branch

    dry_branch = match.group("dry")
    assert "--write" not in dry_branch
    # A manual dry run plans like the write path: from a fresh fetch, so the
    # head SHA re-check and the current policy run, not the assess-time context.
    assert "--live" in dry_branch, "the dry run re-fetches the pull request"
    assert '--pr "$PR"' in dry_branch
    assert "--context" not in dry_branch, "the dry run must not plan from assess-time data"
    assert "--assessment assessment.json" in dry_branch
    assert "--review review.json" in dry_branch


def test_concurrency_is_keyed_by_pull_request(workflow: dict[Any, Any]) -> None:
    concurrency = workflow.get("concurrency")
    assert isinstance(concurrency, dict), "the workflow needs a concurrency group"
    group = normalize(concurrency.get("group") or "")
    assert group.startswith("pr-review-"), f"the group must be namespaced; found {group!r}"
    assert "github.event.pull_request.number" in group, "the group must key on the pull request"
    assert "inputs.pr" in group, "a manual run must key on its input as well"
    assert concurrency.get("cancel-in-progress") is True, "a superseded run must be cancelled"


def test_a_label_event_never_cancels_a_review_run(workflow: dict[Any, Any]) -> None:
    # A label run must not cancel the run reviewing the head, and a later label
    # must not cancel a do-not-merge hold: label runs get a group per label.
    group = normalize(workflow["concurrency"]["group"])
    suffix = "github.event.action == 'labeled' && format('-label-{0}', github.event.label.name)"
    assert suffix in group, f"label events need their own group per label; found {group!r}"


def test_every_run_step_calls_a_cli_that_exists(workflow: dict[Any, Any]) -> None:
    referenced: set[str] = set()
    for job in jobs_of(workflow).values():
        for command in runs_of(job):
            referenced.update(re.findall(r"scripts/[\w./-]+\.py", command))

    assert referenced, "the workflow runs no repository CLI"
    missing = sorted(path for path in referenced if not (REPO_ROOT / path).is_file())
    assert not missing, f"run steps reference CLIs that do not exist: {missing}"

    unexpected = sorted({Path(path).name for path in referenced} - PIPELINE_CLIS)
    assert not unexpected, f"the pipeline runs a CLI outside its three stages: {unexpected}"


def test_every_uploaded_artifact_is_downloaded_by_publish(workflow: dict[Any, Any]) -> None:
    uploaded: set[str] = set()
    for name in jobs_of(workflow):
        uploaded.update(uploaded_names(job_named(workflow, name)))
    downloaded = downloaded_names(job_named(workflow, "publish"))

    assert uploaded, "the pipeline hands nothing to publish"
    assert uploaded <= downloaded, (
        f"publish never downloads the artifacts {sorted(uploaded - downloaded)}"
    )


def test_publish_downloads_only_artifacts_that_are_uploaded(workflow: dict[Any, Any]) -> None:
    uploaded: set[str] = set()
    for name in jobs_of(workflow):
        uploaded.update(uploaded_names(job_named(workflow, name)))
    downloaded = downloaded_names(job_named(workflow, "publish"))

    assert downloaded <= uploaded, (
        f"publish downloads artifacts nobody uploads: {sorted(downloaded - uploaded)}"
    )


def test_uploads_fail_when_the_file_is_missing(workflow: dict[Any, Any]) -> None:
    for name in jobs_of(workflow):
        for step in upload_steps(job_named(workflow, name)):
            artifact = (step.get("with") or {}).get("name")
            assert (step.get("with") or {}).get("if-no-files-found") == "error", (
                f"artifact {artifact!r} would silently upload nothing; set if-no-files-found: error"
            )


def test_every_action_is_pinned_to_a_commit_sha(
    workflow: dict[Any, Any], workflow_text: str
) -> None:
    # A tag can be moved to new code; a full commit SHA cannot. A moved tag
    # would run unreviewed third-party code next to the write token and the
    # model key.
    for name, job in jobs_of(workflow).items():
        for step in steps_of(job):
            uses = step.get("uses")
            if uses is None:
                continue
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", str(uses)), (
                f"job {name!r} uses {uses!r}; pin every action to a full commit SHA"
            )

    # YAML drops comments, so the version comment is checked on the raw text.
    uses_lines = [
        line for line in workflow_text.splitlines() if re.match(r"\s*(?:-\s+)?uses:", line)
    ]
    assert uses_lines, "the workflow uses no actions; the pinning check would be vacuous"
    untagged = [
        line.strip()
        for line in uses_lines
        if not re.search(r"@[0-9a-f]{40} # v\d+(?:\.\d+)*$", line)
    ]
    assert not untagged, (
        f"every pinned action needs its tag as a trailing `# vX.Y.Z` comment; found {untagged}"
    )


HEAD_MARKERS = (
    "github.event.pull_request.head.sha",
    "github.event.pull_request.head.ref",
    "refs/pull/",
    "gh pr checkout",
)


def head_checkouts(workflow: dict[Any, Any], workflow_text: str) -> list[str]:
    """Name every way the workflow would check out the pull request head."""
    found: list[str] = []
    for name, job in jobs_of(workflow).items():
        for step in steps_of(job):
            if "actions/checkout@" not in str(step.get("uses", "")):
                continue
            # Without these keys the checkout is the base commit of this repository;
            # `repository:` could point at the fork that holds the head.
            for key in ("ref", "repository"):
                if key in (step.get("with") or {}):
                    found.append(f"job {name!r} checks out with {key}:")
    found.extend(f"references {marker}" for marker in HEAD_MARKERS if marker in workflow_text)
    return found


def test_no_job_checks_out_the_pull_request_head(
    workflow: dict[Any, Any], workflow_text: str
) -> None:
    assert head_checkouts(workflow, workflow_text) == [], (
        "the workflow runs from the base commit: the pull request head is never checked out"
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("ref", "${{ github.event.pull_request.head.sha }}"),
        ("repository", "${{ github.event.pull_request.head.repo.full_name }}"),
    ],
)
def test_the_head_checkout_check_catches_a_head_checkout(
    workflow: dict[Any, Any], workflow_text: str, key: str, value: str
) -> None:
    tampered = copy.deepcopy(workflow)
    checkout = next(
        step
        for step in steps_of(job_named(tampered, "review"))
        if "actions/checkout@" in str(step.get("uses", ""))
    )
    checkout.setdefault("with", {})[key] = value

    assert f"job 'review' checks out with {key}:" in head_checkouts(tampered, workflow_text)


# Event and dispatch data are attacker-influenced; inside run: they would be
# pasted into the shell source. They reach a script only through env.
UNTRUSTED_EXPRESSION = re.compile(r"\$\{\{(?P<body>.*?)\}\}", re.DOTALL)


def untrusted_interpolations(workflow: dict[Any, Any]) -> list[str]:
    found: list[str] = []
    for name, job in jobs_of(workflow).items():
        for command in runs_of(job):
            for match in UNTRUSTED_EXPRESSION.finditer(command):
                body = match.group("body")
                if "inputs." in body or "github.event." in body:
                    found.append(f"job {name!r} interpolates {match.group(0)!r}")
    return found


def test_no_run_script_interpolates_event_or_input_data(workflow: dict[Any, Any]) -> None:
    assert untrusted_interpolations(workflow) == [], (
        "pass event and dispatch values to run scripts through env, never as ${{ }} source"
    )


def test_the_interpolation_check_catches_an_input_in_a_run_script(
    workflow: dict[Any, Any],
) -> None:
    tampered = copy.deepcopy(workflow)
    step = steps_of(job_named(tampered, "assess"))[-1]
    step["run"] = 'echo "${{ inputs.pr }}"'

    assert untrusted_interpolations(tampered) == ["job 'assess' interpolates '${{ inputs.pr }}'"]


# --- Factory checkout ---------------------------------------------------------


def factory_fetch(job: dict[str, Any]) -> dict[str, Any]:
    fetches = [step for step in steps_of(job) if "FACTORY_SHA" in (step.get("env") or {})]
    assert len(fetches) == 1, "every job fetches the factory scripts exactly once"
    return fetches[0]


def test_every_job_fetches_this_workflows_own_commit(workflow: dict[Any, Any]) -> None:
    for name, job in jobs_of(workflow).items():
        env = factory_fetch(job).get("env") or {}
        for key, expected in FACTORY_ENV.items():
            assert env.get(key) == expected, (
                f"job {name!r}: the scripts must come from the pinned workflow's repository "
                f"and commit ({key}={expected})"
            )


def test_the_factory_lands_outside_the_workspace_without_a_credential(
    workflow: dict[Any, Any],
) -> None:
    for name, job in jobs_of(workflow).items():
        step = factory_fetch(job)
        command = str(step["run"])
        assert 'git init --quiet "$RUNNER_TEMP/factory"' in command, name
        assert '"$FACTORY_SHA"' in command, f"job {name!r} must fetch the exact commit"
        assert "checkout --quiet --detach FETCH_HEAD" in command, name
        assert "secrets." not in str(step), f"job {name!r} fetches a public repository anonymously"


def test_the_factory_is_fetched_before_any_script_runs(workflow: dict[Any, Any]) -> None:
    for name, job in jobs_of(workflow).items():
        steps = steps_of(job)
        first_script = next(
            index for index, step in enumerate(steps) if FACTORY_SCRIPTS in str(step.get("run", ""))
        )
        assert steps.index(factory_fetch(job)) < first_script, name


def test_every_script_runs_from_the_factory_checkout(workflow: dict[Any, Any]) -> None:
    for name, job in jobs_of(workflow).items():
        for command in runs_of(job):
            for path in re.findall(r"\S*scripts/[\w./-]+\.py", command):
                assert path.startswith(FACTORY_SCRIPTS), (
                    f"job {name!r} runs {path} from the workspace; the caller's checkout "
                    "holds no factory scripts"
                )


def test_only_the_review_checks_out_the_caller(workflow: dict[Any, Any]) -> None:
    for name, job in jobs_of(workflow).items():
        checkouts = [
            step for step in steps_of(job) if "actions/checkout@" in str(step.get("uses", ""))
        ]
        if name == "review":
            # One for standards_path and setup_command, one the model reads.
            assert len(checkouts) == 2, "review checks out the caller and the model's base tree"
            for checkout in checkouts:
                assert (checkout.get("with") or {}).get("persist-credentials") is False
        else:
            assert checkouts == [], f"job {name!r} reads no file of the caller"


def test_the_model_token_is_read_from_the_called_workflows_secret(
    workflow: dict[Any, Any], workflow_text: str
) -> None:
    assert workflow_text.count(f"secrets.{MODEL_KEY}") == 1
