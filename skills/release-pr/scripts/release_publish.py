#!/usr/bin/env python3
"""Decide whether a push to the default branch is a release merge, and plan the release.

For the pushed range `before..sha`, checked out at `sha`, it runs release_state.py
and prints one JSON outcome with its reason. The checks run in this order:

  fail     HEAD is not sha, or before is all zeros, missing or not an ancestor of sha.
  idle     the version source (DESCRIPTION, pyproject.toml, VERSION) did not change,
           whatever the state; there is none, or it is dynamic; or the version is
           already tagged at another commit.
  fail     the source changed but the state is open-heading, development or mismatch
           (with its `problems`), the tag is on the remote at another commit, or the
           changelog section is empty.
  tagged   the tag already points at sha.
  release  consistent and untagged: the plan names tag, title, prerelease and notes.

It only reads: nothing is written to the checkout or the remote.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

from release_state import has_prerelease

STATE_SCRIPT = Path(__file__).with_name("release_state.py")
SOURCES = ("DESCRIPTION", "pyproject.toml", "VERSION")
REFUSED = ("open-heading", "development", "mismatch")
FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
UNRELEASABLE, BAD_RANGE, TAG_ELSEWHERE, ERROR = 3, 4, 5, 6


def error(msg: str) -> NoReturn:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(ERROR)


def run(label: str, argv: list[str], ok: tuple[int, ...]) -> subprocess.CompletedProcess:
    """Run a read-only command; exit ERROR when it is missing or exits outside `ok`."""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)  # noqa: S603
    except FileNotFoundError:
        error(f"{argv[0]} not found")
    if proc.returncode not in ok:
        # A remote URL may carry a token in its userinfo, and git can echo the URL.
        cause = re.sub(r"://[^/@\s]+@", "://***@", proc.stderr.strip())
        error(f"{label} exited {proc.returncode}: {cause}")
    return proc


def git(repo: Path, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    return run(f"git {args[0]}", ["git", "-C", str(repo), *args], ok)


def release_state(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """release_state.py's own exit 3 (mismatch, or no such section) still answers."""
    argv = [sys.executable, str(STATE_SCRIPT), "--repo", str(repo), *args]
    return run("release_state.py", argv, ok=(0, 3))


def commit(repo: Path, rev: str) -> str | None:
    found = git(repo, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}", ok=(0, 1))
    return found.stdout.strip() or None


def range_problem(repo: Path, before: str, sha: str) -> str | None:
    head = commit(repo, "HEAD")
    if head != sha:
        return f"HEAD is {head}, not the pushed commit {sha}"
    if set(before) == {"0"}:
        return "before is all zeros: the push created the branch, so there is no range"
    if not commit(repo, before):
        return f"before {before} is not in the checkout's history: check out in full"
    if git(repo, "merge-base", "--is-ancestor", before, sha, ok=(0, 1)).returncode:
        return f"before {before} is not an ancestor of {sha}: the push rewrote history"
    return None


def remote_tag(repo: Path, remote: str, tag: str) -> str | None:
    """The commit the remote's tag points at, peeled through an annotated tag."""
    ref = f"refs/tags/{tag}"
    listed = git(repo, "ls-remote", remote, ref, f"{ref}^{{}}").stdout.splitlines()
    found = {name: oid for oid, _, name in (line.partition("\t") for line in listed)}
    return found.get(f"{ref}^{{}}") or found.get(ref)


def decide(args: argparse.Namespace, plan: dict) -> tuple[str, str, int]:
    """Fill `plan` and return the outcome, its reason and the exit code."""
    problem = range_problem(args.repo, args.before, args.sha)
    if problem:
        return "fail", problem, BAD_RANGE
    report = json.loads(release_state(args.repo, "--remote", args.remote).stdout)
    for key in ("state", "version_source", "package", "version", "problems"):
        plan[key] = report[key]
    source, state = report["version_source"], report["state"]
    if source not in SOURCES:
        return "idle", "dynamic version in pyproject.toml" if source else "no version source", 0
    diff = git(args.repo, "diff", "--quiet", args.before, args.sha, "--", source, ok=(0, 1))
    if not diff.returncode:
        return "idle", f"{source} did not change in before..sha", 0
    if state in REFUSED:
        causes = "; ".join(report["problems"]) or "a development version is never released"
        return "fail", f"{source} changed but the state is {state}: {causes}", UNRELEASABLE
    return decide_tag(args, plan, report)


def decide_tag(args: argparse.Namespace, plan: dict, report: dict) -> tuple[str, str, int]:
    """The outcome for a changed source in state consistent or released."""
    package, version = report["package"], report["version"]
    tag = plan["tag"] = f"{report['tag_prefix']}{version}"
    plan["title"] = f"{package} {version}"
    plan["prerelease"] = has_prerelease(report["language"], version)
    at = remote_tag(args.repo, args.remote, tag) or commit(args.repo, f"refs/tags/{tag}")
    if at and at != args.sha:
        if report["state"] == "released":
            return "idle", f"{version} is already tagged as {tag} at {at}", 0
        return "fail", f"{tag} already exists on {args.remote} at {at}, not at sha", TAG_ELSEWHERE
    notes = release_state(args.repo, "--section", version).stdout
    if not notes.strip():
        changelog = report["changelog"]["file"]
        return "fail", f"the {changelog} section for {version} is empty", UNRELEASABLE
    plan["notes"] = notes
    if at:
        return "tagged", f"{tag} already points at sha", 0
    return "release", f"{report['version_source']} changed and {tag} is untagged", 0


def full_sha(value: str) -> str:
    if not FULL_SHA.fullmatch(value):
        raise argparse.ArgumentTypeError(f"not a full commit SHA: {value!r}")
    return value


def remote_name(value: str) -> str:
    if value.startswith("-"):
        raise argparse.ArgumentTypeError(f"a remote cannot start with '-': {value!r}")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="release_publish.py",
        description="Decide whether a push to the default branch is a release; print the plan.",
        epilog=(
            "examples:\n"
            '  release_publish.py --before "$BEFORE" --sha "$SHA"\n'
            '  release_publish.py --repo ~/pkg --before "$(git -C ~/pkg rev-parse HEAD~1)" \\\n'
            '      --sha "$(git -C ~/pkg rev-parse HEAD)"\n'
            "exit: 0 idle, release or tagged (the outcome is on stdout) | 2 usage |\n"
            "  3 not releasable (state, empty section) | 4 HEAD or range unreadable |\n"
            "  5 tag exists on the remote at another commit | 6 git, remote or state error"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", type=Path, default=Path(), help="checkout (default: cwd)")
    parser.add_argument("--before", required=True, type=full_sha, help="the push's old tip")
    parser.add_argument("--sha", required=True, type=full_sha, help="the pushed commit, HEAD")
    parser.add_argument("--remote", default="origin", type=remote_name, help="remote to read tags")
    args = parser.parse_args()
    if not args.repo.is_dir():
        parser.error(f"not a directory: {args.repo}")

    fields = ("state", "version_source", "package", "version", "tag", "title", "prerelease")
    plan = {"outcome": None, "reason": None, "before": args.before, "sha": args.sha}
    plan.update(dict.fromkeys(fields), notes=None, problems=[])
    plan["outcome"], plan["reason"], code = decide(args, plan)
    print(json.dumps(plan, indent=2))
    if code:
        print(f"fail: {plan['reason']}", file=sys.stderr)
    sys.exit(code)


if __name__ == "__main__":
    main()
