#!/usr/bin/env python3
"""Run the publish step of factory-pr-review.yml: pr_publish.py with the caller's switches.

``WRITE=true`` (every pull request event, or a manual run with ``dry_run``
false) adds ``--write``; the dry run plans from the same fresh fetch, so it
re-checks the head SHA and runs the current policy as the write path does.
``QUIET_LOGS=true`` adds ``--quiet`` and keeps the plan JSON, which holds the
model's text, out of the log. ``FAIL_ON_UNAVAILABLE=true`` adds
``--fail-on-unavailable``. The publisher writes the run summary itself; the
plan is printed once it returns, also after a failure, and its exit status
becomes this script's.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
from collections.abc import Callable, Mapping

import pr_cli
import pr_publish

USAGE = f"""\
usage: pr_publish_step.py

Run pr_publish.py --live on assessment.json and review.json for the publish job
of factory-pr-review.yml, with flags from the environment, and exit with its status.

  -h, --help  show this message
env: GITHUB_REPOSITORY, PR, GITHUB_STEP_SUMMARY, RUN_URL become --repo, --pr,
  --summary, --status-url; WRITE=true adds --write, QUIET_LOGS=true --quiet (and
  no plan on stdout), FAIL_ON_UNAVAILABLE=true --fail-on-unavailable

example:
  PR=7 GITHUB_REPOSITORY=o/r GITHUB_STEP_SUMMARY=s.md RUN_URL=https://x \\
    python3 scripts/pr_publish_step.py

{pr_cli.exit_help(0, 1, 2, 3, 4, 5, 6, 7, 8)}
"""


def _switch(env: Mapping[str, str], name: str) -> bool:
    return env.get(name) == "true"


def publish_arguments(env: Mapping[str, str]) -> list[str]:
    """The pr_publish.py command line; a missing value stays empty, a usage error there."""
    arguments = ["--live", "--repo", env.get("GITHUB_REPOSITORY", ""), "--pr", env.get("PR", "")]
    arguments += ["--assessment", "assessment.json", "--review", "review.json"]
    arguments += ["--summary", env.get("GITHUB_STEP_SUMMARY", "")]
    arguments += ["--status-url", env.get("RUN_URL", "")]
    switches = (("QUIET_LOGS", "--quiet"), ("FAIL_ON_UNAVAILABLE", "--fail-on-unavailable"))
    arguments += [flag for name, flag in (*switches, ("WRITE", "--write")) if _switch(env, name)]
    return arguments


def main(
    argv: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    publish: Callable[[list[str]], int] = pr_publish.main,
) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    try:
        if pr_cli.parse_flags(arguments, ()) is None:
            print(USAGE, end="")
            return pr_cli.EXIT_OK
    except pr_cli.UsageError as error:
        return pr_cli.usage_failure("pr_publish_step.py", USAGE, error)
    env = os.environ if env is None else env
    plan = io.StringIO()
    try:
        with contextlib.redirect_stdout(plan):
            status = publish(publish_arguments(env))
    finally:
        if not _switch(env, "QUIET_LOGS"):
            sys.stdout.write(plan.getvalue())
    return status


if __name__ == "__main__":
    raise SystemExit(main())
