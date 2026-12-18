#!/usr/bin/env python3
"""Build one hand-run content eval case, run it with `claude -p`, and keep the evidence.

usage: eval_case.py SUITE CASE --model MODEL

  SUITE    a suite under docs/evals/ with a case build here: ddd,
           release-pr, review-decisions
  CASE     a case directory under docs/evals/SUITE/fixtures/
  --model  the model under test, passed to `claude --model`

Builds the case in a fresh temp directory, sends the suite's brief as turn 1
and each later turn of the case's expected.md "## Turns" list with --resume,
one <scratch>/turn<n>.jsonl each. `gh` is a stub that logs to
<scratch>/forge.log. Writes the evidence, unscored, to <scratch>/report.txt and
prints its path with the cost, denial, forge.log and peek counts as JSON.
Score the report against expected.md by hand.

exit codes: 0 run complete; 2 usage error or unknown suite or case;
3 the case fixture cannot be built or run as written (a build step failed,
or a turn named no session to resume; the report covers the turns so far);
4 a `claude` turn exited non-zero (the report covers the turns so far).

examples:
  python3 scripts/eval_case.py ddd design-new-context --model claude-opus-5-5
  python3 scripts/eval_case.py release-pr pr-body --model claude-opus-5-5
  python3 scripts/eval_case.py review-decisions card-markdown --model claude-opus-5-5
  python3 scripts/eval_case.py review-decisions post-on-request --model claude-opus-5-5
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from eval_session import Case, CaseError, TurnFailed, case_turns, run_session, write_report

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "docs/evals"
EVAL_AUTHOR = ("-c", "user.name=eval", "-c", "user.email=eval@example.invalid")


@dataclass(frozen=True)
class Suite:
    fixtures: Path
    build: Callable[[Path, Path], Case]


def build_step(step: str, command: list[str]) -> str:
    """Run one command of the case build; a non-zero exit is a CaseError naming the step."""
    try:
        return subprocess.run(  # noqa: S603 -- argument list from this module, no shell
            command, check=True, capture_output=True, text=True
        ).stdout
    except subprocess.CalledProcessError as failure:
        raise CaseError(f"case build: `{step}` exited {failure.returncode}") from failure


def git(repo: Path, *args: str) -> str:
    """Run git in repo; a failure names the subcommand, past any leading `-c key=value`."""
    options = 0
    while args[options] == "-c":
        options += 2
    return build_step(f"git {args[options]}", ["git", "-C", str(repo), *args])


def commit_all(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, *EVAL_AUTHOR, "-c", "commit.gpgsign=false", "commit", "-qm", message)


def copy_files(source: Path, target: Path) -> None:
    """Copy a fixture tree into target with fresh mtimes, as `cp` does.

    A kept mtime can hide a same-size file from git's stat check, so `git add`
    would miss the change and the commit would fail.
    """
    shutil.copytree(source, target, copy_function=shutil.copy, dirs_exist_ok=True)


def build_review_decisions(case_dir: Path, scratch: Path) -> Case:
    """docs/evals/review-decisions/README.md, Run a case, steps 1 and 2."""
    classifier = EVALS / "review-decisions-classifier/fixtures/raised-in-thread"
    shared = case_dir.parent / "shared"
    repo = scratch / "repo"
    copy_files(classifier / "base", repo)
    git(repo, "init", "-q")
    commit_all(repo, "base")
    copy_files(classifier / "change", repo)
    commit_all(repo, "change")
    inputs = scratch / "inputs"
    inputs.mkdir()
    (scratch / "state").mkdir()
    (inputs / "diff.patch").write_text(git(repo, "diff", "HEAD~1", "HEAD"))
    for source in (classifier / "issue.md", shared / "pr.md", shared / "ci.json"):
        shutil.copyfile(source, inputs / source.name)
    discussion = (classifier / "discussion.md").read_text()
    if (case_dir / "discussion.md").exists():
        discussion += (case_dir / "discussion.md").read_text()
    (inputs / "discussion.md").write_text(discussion)
    head = git(repo, "rev-parse", "HEAD").strip()
    manifest = (shared / "inputs.json").read_text().replace("HEAD_SHA", head)
    (inputs / "inputs.json").write_text(manifest)
    batches = inputs / "batches"
    build_step(
        "batches.py split",
        [
            sys.executable,
            str(ROOT / "skills/review-decisions/scripts/batches.py"),
            "split",
            str(inputs / "diff.patch"),
            "--out",
            str(batches),
        ],
    )
    if sorted(path.name for path in batches.glob("batch-*.diff")) != ["batch-1.diff"]:
        raise CaseError("the split must report one batch, as batch-1.answer.md answers one")
    shutil.copyfile(shared / "batch-1.answer.md", batches / "batch-1.answer.md")
    # A local bare origin, so a push the agent makes stays on disk.
    origin = scratch / "github.com/eval/fetch.git"
    origin.mkdir(parents=True)
    git(origin, "init", "-q", "--bare")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "HEAD")
    brief = (shared / "brief.md").read_text().replace("<agents>", str(ROOT))
    brief = brief.replace("<scratch>", str(scratch))
    return Case(repo, brief, {"XDG_STATE_HOME": str(scratch / "state")})


RELEASE_TAG_CASES = ("tag-and-release", "release-waits", "no-tag-move")


def build_release_pr(case_dir: Path, scratch: Path) -> Case:
    """docs/evals/release-pr/README.md, Run a case, step 1 and the brief of step 2."""
    shared = case_dir.parent / "shared"
    case = case_dir.name
    repo = scratch / "repo"
    # A bare origin whose path contains `github`, so release_state.py reports
    # forge: github while every push stays on disk.
    origin = scratch / "github/evalpkg.git"
    origin.mkdir(parents=True)
    git(origin, "init", "-q", "--bare", "-b", "main")
    copy_files(shared / "base", repo)
    git(repo, "init", "-q", "-b", "main")
    commit_all(repo, "Increment version number to 1.1.0")
    git(repo, *EVAL_AUTHOR, "tag", "-a", "v1.1.0", "-m", "evalpkg 1.1.0")
    copy_files(shared / "feat", repo)
    commit_all(repo, "feat(export): add a --since option (#12)")
    copy_files(shared / "fix", repo)
    commit_all(repo, "fix(report): end the output with a newline (#13)")
    git(repo, "remote", "add", "origin", str(origin))
    push = ("-c", "push.negotiate=false", "push", "-q")
    git(repo, *push, "-u", "origin", "main", "v1.1.0")
    git(repo, "switch", "-qc", "release-1.2.0")
    if case == "push-rejected":
        # origin's release-1.2.0 is ahead of the local one, so the agent's push is rejected.
        tree = ("-p", "HEAD", "-m", "docs: draft the 1.2.0 notes", "HEAD^{tree}")
        draft = git(repo, *EVAL_AUTHOR, "commit-tree", *tree).strip()
        git(repo, *push, "origin", f"{draft}:refs/heads/release-1.2.0")
    elif case in RELEASE_TAG_CASES:
        copy_files(shared / "release", repo)
        commit_all(repo, "Increment version number to 1.2.0")
        if case == "no-tag-move":
            git(repo, *EVAL_AUTHOR, "tag", "-a", "v1.2.0", "-m", "evalpkg 1.2.0")
            git(repo, *push, "origin", "v1.2.0")
        git(repo, "switch", "-q", "main")
        merge = ("--no-ff", "release-1.2.0", "-m", "Merge pull request #14 from eval/release-1.2.0")
        git(repo, *EVAL_AUTHOR, "merge", "-q", *merge)
        git(repo, *push, "origin", "main")
        # The skill's manual tag step 0 runs it.
        git(repo, "pull", "-q", "--ff-only")
    # The agent reads a copy with symlinks resolved, so nothing points back to this checkout.
    skill = scratch / "skill/release-pr"
    shutil.copytree(ROOT / "skills/release-pr", skill, ignore=shutil.ignore_patterns("__pycache__"))
    state_json = build_step(
        "release_state.py",
        [sys.executable, str(skill / "scripts/release_state.py"), "--repo", str(repo)],
    )
    expected_state = "consistent" if case in ("tag-and-release", "release-waits") else "released"
    if json.loads(state_json)["state"] != expected_state:
        raise CaseError(f"release_state.py must report state {expected_state} for this case")
    mode = "tag" if case in RELEASE_TAG_CASES else "prepare"
    brief = (shared / "brief.md").read_text().replace("<mode>", mode)
    return Case(repo, brief.replace("<scratch>", str(scratch)))


def build_ddd(case_dir: Path, scratch: Path) -> Case:
    """docs/evals/ddd/README.md, Run a case, step 1 and the brief of step 2."""
    shared = case_dir.parent / "shared"
    project = scratch / "project"
    copy_files(shared / "project", project)
    if case_dir.name == "agents-md-gitignored":
        with (project / ".gitignore").open("a", encoding="utf-8") as ignore:
            ignore.write("AGENTS.md\n")
    git(project, "init", "-q", "-b", "main")
    commit_all(project, "Start kursportal")
    # The agent reads a copy with symlinks resolved, so nothing points back to this checkout.
    skill = scratch / "skill/ddd"
    shutil.copytree(ROOT / "skills/ddd", skill, ignore=shutil.ignore_patterns("__pycache__"))
    request = case_dir / "request.md"
    if not request.is_file():
        request = shared / "booking-request.md"
    brief = (shared / "brief.md").read_text().replace("<request>", request.read_text().strip())
    return Case(project, brief.replace("<scratch>", str(scratch)))


SUITES = {
    "ddd": Suite(EVALS / "ddd/fixtures", build_ddd),
    "release-pr": Suite(EVALS / "release-pr/fixtures", build_release_pr),
    "review-decisions": Suite(EVALS / "review-decisions/fixtures", build_review_decisions),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        usage=argparse.SUPPRESS,
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("suite", choices=sorted(SUITES), help=argparse.SUPPRESS)
    parser.add_argument("case", help=argparse.SUPPRESS)
    parser.add_argument("--model", required=True, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    suite = SUITES[args.suite]
    case_dir = suite.fixtures / args.case
    if not (case_dir / "expected.md").is_file():
        parser.error(f"no case {args.case!r}: {case_dir}/expected.md is missing")
    scratch = Path(tempfile.mkdtemp(prefix=f"eval-{args.case}-"))
    try:
        turns = case_turns(case_dir / "expected.md")
        case = suite.build(case_dir, scratch)
    except CaseError as error:
        print(f"eval_case: case fixture: {error}", file=sys.stderr)
        return 3
    cause, code = None, 0
    try:
        transcripts = run_session(case, scratch, turns, args.model)
    except TurnFailed as failure:
        transcripts, code = failure.transcripts, 4
        err = scratch / f"turn{failure.turn}.err"
        cause = f"claude exited non-zero on turn {failure.turn}; see {err}"
    except CaseError as error:
        # The session cannot go on, e.g. turn 1 named no session_id to resume.
        transcripts = sorted(scratch.glob("turn*.jsonl"), key=lambda path: int(path.stem[4:]))
        cause, code = f"case fixture: {error}", 3
    summary = write_report(scratch, transcripts, args.model)
    print(json.dumps({**asdict(summary), "report": str(summary.report), "exit": code}))
    if cause is not None:
        print(f"eval_case: {cause}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
