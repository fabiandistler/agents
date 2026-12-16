"""Guardrails for the allowlist check: factory-task-allowlist.yml and task-allowlist.yml.

The reusable workflow runs scripts/check_task_allowlist.py on every pull request
(spec #1201, "Allowlist check"); the script passes any branch that is not
agent/retro-* or agent/consolidation-*. The caller in this repository passes the
editable paths of its Retro and Consolidation callers, so the check enforces what
the prompts state.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from check_task_allowlist import allowlist_violations
from consolidation_candidates import candidate_files

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
CALLER = WORKFLOWS / "task-allowlist.yml"
ALLOWLIST = WORKFLOWS / "factory-task-allowlist.yml"
RETRO_CALLER = WORKFLOWS / "retro.yml"
CONSOLIDATION_CALLER = WORKFLOWS / "consolidation.yml"


def _workflow(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _caller_job() -> dict:
    (job,) = _workflow(CALLER)["jobs"].values()
    return job


def _called_job() -> dict:
    (job,) = _workflow(ALLOWLIST)["jobs"].values()
    return job


def _editable(path: Path) -> list[str]:
    (job,) = _workflow(path)["jobs"].values()
    return job["with"]["editable_paths"].split()


def _check_step() -> dict:
    (step,) = [s for s in _called_job()["steps"] if "check_task_allowlist.py" in s.get("run", "")]
    return step


def test_caller_runs_on_every_pull_request_so_the_check_can_be_required():
    assert set(_workflow(CALLER)[True]) == {"pull_request"}
    assert set(_workflow(ALLOWLIST)[True]) == {"workflow_call"}


def test_permissions_are_empty_by_default_and_read_only_in_the_job():
    for path in (CALLER, ALLOWLIST):
        assert _workflow(path)["permissions"] == {}
    assert _called_job()["permissions"] == {"contents": "read"}
    assert _caller_job()["permissions"] == {"contents": "read"}
    assert _caller_job()["uses"] == f"./.github/workflows/{ALLOWLIST.name}"
    assert "secrets" not in _caller_job()


def test_checkout_is_the_pull_requests_head_with_history_and_no_credentials():
    (checkout,) = [s for s in _called_job()["steps"] if "actions/checkout@" in s.get("uses", "")]
    assert checkout["with"] == {
        "ref": "${{ github.event.pull_request.head.sha }}",
        "fetch-depth": 0,
        "persist-credentials": False,
    }


def test_the_script_runs_from_the_factory_not_from_the_pull_request():
    run = _check_step()["run"]
    assert '"$FACTORY_DIR/scripts/check_task_allowlist.py"' in run
    assert "${{" not in run, "event text reaches the step through env only"


def _fetch_step() -> dict:
    (step,) = [s for s in _called_job()["steps"] if s.get("id") == "factory"]
    return step


def _run_fetch(
    tmp_path: Path, *, caller_repository: str, base_checker: str | None = "base\n"
) -> tuple[Path, str]:
    """Run the fetch step against a local "server" holding agents/agents.

    The pull request's head writes a checker that passes everything; the base commit
    holds `base_checker`, or no checker at all when it is None (a base that predates
    the check). Returns the fetched directory and the base commit.
    """
    server = tmp_path / "server"
    repo = server / "agents" / "agents"
    checker = repo / "scripts" / "check_task_allowlist.py"
    checker.parent.mkdir(parents=True)
    (repo / "README.md").write_text("factory\n")
    if base_checker is not None:
        checker.write_text(base_checker)
    _git(repo, "init", "--quiet")
    _git(repo, "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    checker.write_text("raise SystemExit(0)\n")
    _git(repo, "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "head")
    head = _git(repo, "rev-parse", "HEAD")
    step = _fetch_step()
    assert step["env"]["FACTORY_SHA"] == "${{ job.workflow_sha }}"
    assert step["env"]["BASE_SHA"] == "${{ github.event.pull_request.base.sha }}"
    assert step["env"]["CALLER_REPOSITORY"] == "${{ github.repository }}"
    assert "${{" not in step["run"], "event text reaches the step through env only"
    output = tmp_path / "output"
    env = {
        **os.environ,
        "RUNNER_TEMP": str(tmp_path / "runner"),
        "GITHUB_OUTPUT": str(output),
        "SERVER_URL": server.as_uri(),
        "FACTORY_REPOSITORY": "agents/agents",
        "FACTORY_SHA": head,  # a local call: job.workflow_sha is the pull request's commit
        "BASE_SHA": base,
        "CALLER_REPOSITORY": caller_repository,
    }
    (tmp_path / "runner").mkdir()
    subprocess.run(  # noqa: S603
        [shutil.which("bash") or "bash", "-c", step["run"]],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )
    (line,) = output.read_text().splitlines()
    return Path(line.removeprefix("dir=")), base


def test_a_local_call_runs_the_checker_from_the_base_not_from_the_pull_request(tmp_path):
    # In the factory's own repository the pull request could edit the checker it is judged by.
    factory, _ = _run_fetch(tmp_path, caller_repository="agents/agents")
    assert (factory / "scripts" / "check_task_allowlist.py").read_text() == "base\n"


def test_a_pinned_call_runs_the_checker_from_the_pinned_factory_commit(tmp_path):
    # In another repository the pull request cannot change the factory commit its caller pins.
    factory, _ = _run_fetch(tmp_path, caller_repository="someone/target")
    assert (factory / "scripts" / "check_task_allowlist.py").read_text() == "raise SystemExit(0)\n"


def test_a_local_call_passes_with_a_notice_while_the_base_has_no_checker(tmp_path):
    # Bootstrap: the pull request that adds the checker, and any whose base predates it.
    # The pull request's own checker does not run in its place.
    factory, base = _run_fetch(tmp_path, caller_repository="agents/agents", base_checker=None)
    done = _run_check(
        tmp_path, cwd=tmp_path, factory_dir=factory, branch="agent/retro-12", base=base
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.startswith("::notice"), done.stdout
    assert "nothing to enforce" in done.stdout


def test_a_missing_checker_fails_unless_the_fetched_commit_is_the_base(tmp_path):
    # Only the pull request's base may lack the checker; a pinned commit without it is a bad pin.
    factory, _ = _run_fetch(tmp_path, caller_repository="agents/agents", base_checker=None)
    other = "0" * 40
    done = _run_check(
        tmp_path, cwd=tmp_path, factory_dir=factory, branch="agent/retro-12", base=other
    )
    assert done.returncode != 0
    assert "::notice" not in done.stdout


def test_a_base_checker_that_crashes_still_fails(tmp_path):
    factory, base = _run_fetch(
        tmp_path, caller_repository="agents/agents", base_checker="raise SystemExit(3)\n"
    )
    done = _run_check(
        tmp_path, cwd=tmp_path, factory_dir=factory, branch="agent/retro-12", base=base
    )
    assert done.returncode == 3, done.stdout + done.stderr


def test_the_retro_list_is_the_retro_callers():
    assert _caller_job()["with"]["retro_editable_paths"].split() == _editable(RETRO_CALLER)


def test_the_consolidation_list_is_the_consolidation_callers_with_markdown_only():
    # The gate reads `dir/` as every Markdown file below it, the check as every
    # file below it; the check's `dir/*.md` means the gate's `dir/` (`*` crosses `/`).
    expected = [f"{p}*.md" if p.endswith("/") else p for p in _editable(CONSOLIDATION_CALLER)]
    assert _caller_job()["with"]["consolidation_editable_paths"].split() == expected


def test_the_check_lets_through_exactly_the_files_the_gate_may_select(tmp_path):
    """The two lists mean one set of files: a gate candidate passes the check, nothing else does."""
    files = [
        "AGENTS.md",
        "scripts/pr_review_prompt.md",
        "scripts/issue_triage_prompt.md",
        "scripts/consolidation_gate.py",
        "docs/agents/retro.md",
        "docs/agents/deep/notes.md",
        "docs/agents/diagram.svg",
        "docs/README.md",
        "skills/README.md",
        "skills/tdd/SKILL.md",
        "skills/tdd/references/mocking.md",
        "skills/tdd/scripts/run.py",
        "skills/tldr/SKILL.md",
    ]
    root = tmp_path / "checkout"
    for path in files:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("x\n")
    (root / ".github").mkdir()
    (root / ".github" / "protected-skills.txt").write_text("tldr\n")
    _git(root, "init", "--quiet")

    candidates = candidate_files(root, _editable(CONSOLIDATION_CALLER))
    check_list = _caller_job()["with"]["consolidation_editable_paths"].split()
    passing = [
        path
        for path in files
        if not allowlist_violations(
            [path], check_list, vendored=frozenset(), protected_skills=frozenset({"tldr"})
        )
    ]

    assert candidates == sorted(passing)
    assert "docs/agents/diagram.svg" not in passing


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(  # noqa: S603
        [shutil.which("git") or "git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _pull_request(tmp_path: Path, changed: str) -> tuple[Path, str]:
    root = tmp_path / "checkout"
    (root / "skills" / "tdd").mkdir(parents=True)
    (root / "AGENTS.md").write_text("base\n")
    # An unreadable list protects every skill.
    (root / ".github").mkdir()
    (root / ".github" / "protected-skills.txt").write_text("documentation\n")
    _git(root, "init", "--quiet")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "base")
    base = _git(root, "rev-parse", "HEAD")
    (root / changed).parent.mkdir(parents=True, exist_ok=True)
    (root / changed).write_text("change\n")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "head")
    return root, base


@pytest.mark.parametrize(
    ("branch", "changed", "passes"),
    [
        ("agent/consolidation-2026-12-07", "skills/tdd/SKILL.md", True),
        ("agent/consolidation-2026-12-07", "skills/tdd/check.py", False),
        ("agent/consolidation-2026-12-07", ".github/workflows/ci.yml", False),
        ("agent/consolidation-2026-12-07", "skills/documentation/SKILL.md", False),
        ("agent/retro-12", "docs/agents/retro.md", True),
        ("agent/retro-12", "skills/tdd/SKILL.md", False),
        # The review prompt's snapshot is editable; the other fixtures are not (#1511).
        ("agent/retro-12", "scripts/fixtures/pr_review_request/payload.txt", False),
        ("agent/retro-12", "scripts/fixtures/ticket_blockers/README.md", False),
        ("agent/issue-12", "scripts/anything.py", True),
        # The checker and its workflows are never editable by the tasks it checks.
        *[
            (branch, path, False)
            for branch in ("agent/retro-12", "agent/consolidation-2026-12-07")
            for path in (
                "scripts/check_task_allowlist.py",
                "scripts/task_paths.py",
                "scripts/factory_handoff.py",
                ".github/workflows/factory-task-allowlist.yml",
                ".github/workflows/task-allowlist.yml",
            )
        ],
    ],
)
def test_the_step_checks_each_task_against_its_own_list(tmp_path, branch, changed, passes):
    root, base = _pull_request(tmp_path, changed)
    done = _run_check(tmp_path, cwd=root, factory_dir=REPO_ROOT, branch=branch, base=base)
    assert (done.returncode == 0) is passes, done.stdout + done.stderr


def test_a_retro_may_change_the_review_prompt_with_its_snapshot(tmp_path):
    # A retro change to the review prompt breaks the byte-for-byte snapshot
    # test_pr_review.py pins, so the retro must update both in one diff (#1511).
    root, base = _pull_request(tmp_path, "scripts/pr_review_prompt.md")
    snapshot = root / "scripts" / "fixtures" / "pr_review_request" / "system.txt"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("change\n")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "snap")
    done = _run_check(tmp_path, cwd=root, factory_dir=REPO_ROOT, branch="agent/retro-12", base=base)
    assert done.returncode == 0, done.stdout + done.stderr


def _run_check(
    tmp_path: Path, *, cwd: Path, factory_dir: Path, branch: str, base: str
) -> subprocess.CompletedProcess[str]:
    """Run the check step in `cwd`, the pull request's checkout, with the caller's lists."""
    step = _check_step()
    assert set(step["env"]) == {
        "FACTORY_DIR",
        "HEAD_REF",
        "BASE_SHA",
        "RETRO_PATHS",
        "CONSOLIDATION_PATHS",
    }
    with_ = _caller_job()["with"]
    env = {
        **os.environ,
        "RUNNER_TEMP": str(tmp_path),
        "FACTORY_DIR": str(factory_dir),
        "HEAD_REF": branch,
        "BASE_SHA": base,
        "RETRO_PATHS": with_["retro_editable_paths"],
        "CONSOLIDATION_PATHS": with_["consolidation_editable_paths"],
    }
    return subprocess.run(  # noqa: S603
        [shutil.which("bash") or "bash", "-c", step["run"]],
        cwd=cwd,
        check=False,
        env=env,
        capture_output=True,
        text=True,
    )
