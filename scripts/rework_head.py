#!/usr/bin/env python3
"""Pins the Rework model job to the commit its gate verified (factory-rework.yml).

The gate checks the pull request at its head commit and refuses a head from a
fork (rework_policy._pull_stop); the model job then checks out the branch by
name. A push between the two would run code no gate saw, so this runs right
after the checkout, before any branch code: it compares the tip with the
findings' ``head_sha``. On a match it appends ``fresh=true`` to ``--outputs``;
otherwise ``fresh=false`` and a German summary for the report step, and the
job's later steps skip. CodeQL's actions/untrusted-checkout alert cannot see
the gate's check; this narrows the window it names to nothing.

Standard library only. exit codes: 0 checked (either outcome); 1 the findings
name no well-formed commit, or git fails; 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

_SHA = re.compile(r"[0-9a-f]{40}")


def reviewed_commit(findings: Path) -> str:
    """The findings' ``head_sha``; ValueError unless it is a full lowercase SHA."""
    value = json.loads(findings.read_text(encoding="utf-8")).get("head_sha")
    if not isinstance(value, str) or _SHA.fullmatch(value) is None:
        raise ValueError("the findings must name the reviewed commit")
    return value


def stale_summary(pr: int, reviewed: str) -> str:
    """The three-line summary of a run that stops because the branch moved."""
    return (
        f"Pull Request #{pr}: kein Rework.\n"
        f"Grund: nach dem Review von {reviewed} wurde auf den Branch gepusht.\n"
        "Findings: keine bearbeitet; das Review des neuen Commits entscheidet.\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--findings", type=Path, required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--outputs", type=Path, required=True, help="append fresh=… to FILE")
    parser.add_argument("--summary", type=Path, required=True, help="write here when stale")
    args = parser.parse_args(argv)
    try:
        reviewed = reviewed_commit(args.findings)
        tip = subprocess.run(
            ["git", "rev-parse", "HEAD"],  # noqa: S607 -- git resolves from PATH.
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    fresh = tip == reviewed
    if not fresh:
        print(f"::notice::the branch moved after the review of {reviewed}; no rework")
        args.summary.write_text(stale_summary(args.pr, reviewed), encoding="utf-8")
    with args.outputs.open("a", encoding="utf-8") as outputs:
        outputs.write(f"fresh={'true' if fresh else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
