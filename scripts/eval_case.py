#!/usr/bin/env python3
"""Build one hand-run content eval case, run it with `claude -p`, and keep the evidence.

usage: eval_case.py SUITE CASE --model MODEL

  SUITE    a suite under docs/evals/ with a case build here: review-decisions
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


def build_review_decisions(case_dir: Path, scratch: Path) -> Case:
    """docs/evals/review-decisions/README.md, Run a case, steps 1 and 2."""
    classifier = EVALS / "review-decisions-classifier/fixtures/raised-in-thread"
    shared = case_dir.parent / "shared"
    repo = scratch / "repo"
    shutil.copytree(classifier / "base", repo)
    git(repo, "init", "-q")
    commit_all(repo, "base")
    shutil.copytree(classifier / "change", repo, dirs_exist_ok=True)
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


SUITES = {"review-decisions": Suite(EVALS / "review-decisions/fixtures", build_review_decisions)}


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
