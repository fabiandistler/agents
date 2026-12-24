#!/usr/bin/env python3
"""Fail when a caller does not fit the factory workflow it calls.

GitHub refuses the whole run (startup_failure) when a called job asks for a
permission the calling job does not grant, when a required input or secret is
missing, and when an undeclared one is passed. A caller that starts on `issues`,
`schedule`, `workflow_run` or `pull_request_target` does not run in the pull
request that bumps its pin, so factory-caller-check.yml checks every caller there.

Reads the called file at the caller's pin from the factory's public repository,
behind a `./` call from the checkout. Needs git and PyYAML. Run it in the root:
  python3 scripts/check_factory_callers.py
  cd ../target && python3 ../agents/scripts/check_factory_callers.py
Exit: 0 every caller fits | 1 a caller does not | 2 usage error, or no caller here
"""

from __future__ import annotations

import argparse
import functools
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import yaml
from factory_onboarding_check import FACTORY_REPO, WORKFLOWS_DIR
from vendoring import git

FACTORY_URL = f"https://github.com/{FACTORY_REPO}"
PINNED_CALL = f"{FACTORY_REPO}/{WORKFLOWS_DIR}/"
LOCAL_CALL = f"./{WORKFLOWS_DIR}/factory-"
LEVELS = ("none", "read", "write")


@functools.cache  # Callers that share a pin share its fetch.
def _fetched_commit(pin: str, factory: Path) -> str:
    git("fetch", "--quiet", "--depth", "1", "--no-tags", "--", FACTORY_URL, pin, cwd=factory)
    return git("rev-parse", "FETCH_HEAD", cwd=factory)


def _called_workflow(uses: str, factory: Path) -> dict:
    if uses.startswith(LOCAL_CALL):
        return yaml.safe_load(Path(uses).read_text(encoding="utf-8"))
    path, _, pin = uses.removeprefix(f"{FACTORY_REPO}/").partition("@")
    return yaml.safe_load(git("show", f"{_fetched_commit(pin, factory)}:{path}", cwd=factory))


def _asked_levels(called: dict) -> dict[str, str]:
    """Scope -> the highest level a job of the called workflow asks for."""
    asked: dict[str, str] = {}
    for job in called["jobs"].values():
        # Undeclared on the job and on its workflow, it takes what the caller grants.
        for scope, level in (job.get("permissions", called.get("permissions")) or {}).items():
            asked[scope] = max(level, asked.get(scope, "none"), key=LEVELS.index)
    return asked


def misfits(caller: dict, job: dict, factory: Path) -> Iterator[str]:
    """What GitHub refuses the call of ``job`` for, one clause each; nothing when it fits."""
    try:
        called = _called_workflow(job["uses"], factory)
    except subprocess.CalledProcessError as error:
        yield f"cannot be read: {error.stderr.strip().splitlines()[-1]}"
        return
    except FileNotFoundError:
        yield "does not exist"
        return
    asked = _asked_levels(called)
    declared_grants = job.get("permissions", caller.get("permissions"))
    grants = declared_grants or {}
    if isinstance(grants, str):  # `read-all` or `write-all`
        grants = dict.fromkeys(asked, grants.removesuffix("-all"))
    for scope, level in asked.items():
        granted = grants.get(scope, "none")
        if LEVELS.index(granted) < LEVELS.index(level):
            # Undeclared, the grant is a repository setting this check cannot read.
            grant = (
                "declares no permissions"
                if declared_grants is None
                else f"grants `{scope}: {granted}`"
            )
            yield f"asks for `{scope}: {level}`; the job {grant}"
    call = called[True]["workflow_call"] or {}  # YAML 1.1 reads the bare key `on` as True.
    for kind, key in (("input", "with"), ("secret", "secrets")):
        declared, passed = call.get(f"{kind}s") or {}, job.get(key) or {}
        if passed == "inherit":
            continue
        for name, spec in declared.items():
            if (spec or {}).get("required") and name not in passed:
                yield f"requires {kind} `{name}`; the job does not pass it"
        for name in passed:
            if name not in declared:
                yield f"declares no {kind} `{name}`; the job passes it"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.parse_args(argv)
    calls, lines = 0, []
    with tempfile.TemporaryDirectory() as scratch:
        git("init", "--quiet", cwd=Path(scratch))
        for path in sorted(Path(WORKFLOWS_DIR).glob("*.y*ml")):
            caller = yaml.safe_load(path.read_text(encoding="utf-8"))
            for job_id, job in caller["jobs"].items():
                if job.get("uses", "").startswith((PINNED_CALL, LOCAL_CALL)):
                    calls += 1
                    subject = f"{path}: job {job_id} calls {job['uses']}, which"
                    lines += [f"{subject} {text}" for text in misfits(caller, job, Path(scratch))]
    if not calls:
        parser.error(f"no factory caller in {Path.cwd() / WORKFLOWS_DIR}")
    if lines:
        sys.stderr.write("\n".join(lines) + "\n")
        return 1
    print(f"{calls} factory callers fit the workflows they call")
    return 0


if __name__ == "__main__":
    sys.exit(main())
