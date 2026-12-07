"""The rework job runs branch code only at the commit the gate verified.

The gate checks the pull request at its head commit; the model job checks out
the branch by name. The step right after the checkout (scripts/rework_head.py)
compares the tip with the findings' head_sha and stops the job cleanly when they
differ (agents code-scanning alert #9, actions/untrusted-checkout).
"""

import json
import subprocess
from pathlib import Path

import pytest
import rework_head
import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "factory-rework.yml"


def _steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["rework"]["steps"]


def test_no_branch_code_runs_before_the_check_or_after_a_stale_one():
    steps = _steps()
    checkout = next(i for i, s in enumerate(steps) if "actions/checkout@" in s.get("uses", ""))
    download = next(i for i, s in enumerate(steps) if "download-artifact" in s.get("uses", ""))
    head = next(i for i, s in enumerate(steps) if s.get("id") == "head")
    assert download < checkout < head == checkout + 1
    assert '"$FACTORY_DIR/scripts/rework_head.py"' in steps[head]["run"]
    # setup-python runs no branch code; the report runs always, for the stale summary too.
    ungated = ("Report the run", "actions/setup-python@")
    for step in steps[head + 1 :]:
        if not any(
            n in (step.get("name", ""), step.get("uses", "").split("@")[0] + "@") for n in ungated
        ):
            assert "steps.head.outputs.fresh == 'true'" in step.get("if", ""), step.get("name")


def _git(cwd: Path, *args: str) -> str:
    argv = ["git", *args]
    return subprocess.run(  # noqa: S603 -- fixed argv built by the test.
        argv, cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _run(tmp_path: Path, monkeypatch, head_sha: object, *, at_tip: bool) -> tuple[int, str, str]:
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "-q", str(repo))
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "x",
    )
    tip = _git(repo, "rev-parse", "HEAD")
    findings, outputs, summary = (tmp_path / n for n in ("findings.json", "out", "summary.md"))
    findings.write_text(json.dumps({"head_sha": tip if at_tip else head_sha}), encoding="utf-8")
    outputs.write_text("", encoding="utf-8")
    monkeypatch.chdir(repo)
    code = rework_head.main(
        [
            "--findings",
            str(findings),
            "--pr",
            "42",
            "--outputs",
            str(outputs),
            "--summary",
            str(summary),
        ]
    )
    text = summary.read_text(encoding="utf-8") if summary.exists() else ""
    return code, outputs.read_text(encoding="utf-8"), text


def test_the_reviewed_tip_is_fresh(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, None, at_tip=True) == (0, "fresh=true\n", "")


def test_a_later_push_stops_cleanly_with_a_summary(tmp_path, monkeypatch):
    code, outputs, summary = _run(tmp_path, monkeypatch, "a" * 40, at_tip=False)
    assert (code, outputs) == (0, "fresh=false\n")
    assert summary.startswith("Pull Request #42: kein Rework.") and summary.count("\n") == 3


@pytest.mark.parametrize("head_sha", [None, "", "abc", "A" * 40, "a" * 39 + "\n", 7])
def test_a_malformed_commit_is_refused(tmp_path, monkeypatch, head_sha):
    code, outputs, summary = _run(tmp_path, monkeypatch, head_sha, at_tip=False)
    assert (code, outputs, summary) == (1, "", "")
