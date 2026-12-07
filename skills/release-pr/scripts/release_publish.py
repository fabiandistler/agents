#!/usr/bin/env python3
"""Decide whether a push to the default branch is a release merge, then tag and release it.

For the pushed range `before..sha`, checked out at `sha`, it runs release_state.py,
plans one outcome with its reason, acts on it, prints the plan as JSON and then
`<outcome>: <reason>` on stderr, the line a job log shows. The checks run in this order:

  fail     HEAD is not sha, or before is all zeros, missing or not an ancestor of sha.
  idle     the version source (DESCRIPTION, pyproject.toml, VERSION) did not change,
           whatever the state; there is none, or it is dynamic; or the version is
           already tagged at another commit.
  fail     the source changed but the state is open-heading, development or mismatch
           (with its `problems`), the tag is on the remote at another commit, or the
           changelog section is empty.
  done     the tag already points at sha and gh finds its release: nothing to write.
  tagged   the tag already points at sha but has no release: push the tag if only the
           checkout has it (`tag_on_remote` false), then create the release.
  release  consistent and untagged: wait for the checks, then create the annotated tag at
           sha with the Actions bot as tagger, push that one ref and create the release.

The checks are the workflow runs the push started: event `push` with head SHA sha,
without the run --run-id names (the release run itself). Runs of other events
(workflow_run, schedule, Dependabot's dynamic) attach to the newest default-branch commit
and say nothing about the merge. The script reads them over REST every --poll-seconds
until all have completed, for at most --wait-minutes; success, skipped and neutral are
green. Red checks, checks still running at the cap or none on two reads one poll apart
end in fail (exit 7) with nothing tagged, and the plan's `checks` and the summary list
them. idle, done, tagged and --dry-run read no runs.

The release is `gh release create <tag> --verify-tag` with the title `<package> X.Y.Z`,
the changelog section as notes and --prerelease for a Python a/b/rc version. A push the
remote refuses because the tag appeared there meanwhile ends in fail (exit 5) with no
release; any other failed push is an error (exit 6). gh acts on the GitHub repository
that the configured URL of --remote names (`GH_REPO`, set per call), never on a
repository gh would pick from the checkout's other remotes. git pushes with its
configured credentials and gh takes its token from its own environment. With
GITHUB_STEP_SUMMARY set, the outcome is appended to the job summary. --dry-run prints
the plan and writes nothing.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from release_state import has_prerelease

STATE_SCRIPT = Path(__file__).with_name("release_state.py")
SOURCES = ("DESCRIPTION", "pyproject.toml", "VERSION")
REFUSED = ("open-heading", "development", "mismatch")
FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# git's push status for a tag the remote has: (already exists) when it was there before
# the push, (reference already exists) when it appeared during it. git 2.43 reports the
# latter as (failed to update ref), after "cannot lock ref '<ref>': reference already exists".
TAG_EXISTS = re.compile(r"\((?:reference )?already exists\)|: reference already exists")
# https://[user@]host[:port]/owner/name[.git], the same with ssh:// or git://, or the
# scp form [user@]host:owner/name[.git]. A local path names no GitHub repository.
GITHUB_URL = re.compile(
    r"(?:(?:https?|ssh|git)://(?:[^@/]+@)?(?P<host>[^/:]+)(?::\d+)?/"
    r"|(?:[^@/]+@)?(?P<scp_host>[^/:]+):)"
    r"(?P<owner>[^/]+)/(?P<name>[^/]+?)(?:\.git)?/?"
)
UNRELEASABLE, BAD_RANGE, TAG_ELSEWHERE, ERROR, CHECKS = 3, 4, 5, 6, 7
GREEN, PER_PAGE = ("success", "skipped", "neutral"), 100
BOT = ("github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com")
NO_FOLLOW_UP = (
    "When the tag push and the release use the job's `GITHUB_TOKEN`, they start no other"
    " workflow: no `push` run for the tag and no `release` run."
)


class Failed(Exception):
    """A command is missing or failed: the outcome is fail, with exit ERROR."""


def redact(stderr: str) -> str:
    """A remote URL may carry a token in its userinfo, and git can echo the URL."""
    return re.sub(r"://[^/@\s]+@", "://***@", stderr.strip())


def run(
    label: str, argv: list[str], ok: tuple[int, ...], env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    """Run a command; raise Failed when it is missing or exits outside `ok`."""
    try:
        proc = subprocess.run(  # noqa: S603
            argv, capture_output=True, text=True, check=False, env=env
        )
    except FileNotFoundError:
        raise Failed(f"{argv[0]} not found") from None
    if proc.returncode not in ok:
        raise Failed(f"{label} exited {proc.returncode}: {redact(proc.stderr)}")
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


def gh(repo: Path, remote: str, label: str, argv: list[str], ok: tuple[int, ...]):
    """Run gh against the GitHub repository that `remote`'s configured URL names.

    Left alone, gh picks the repository from the checkout's remotes and prefers
    `upstream` over `origin`, so the release could land beside another repository's tag.
    The URL is read as configured, before any url.<base>.insteadOf rewrite.
    """
    url = git(repo, "config", "--get", f"remote.{remote}.url", ok=(0, 1)).stdout.strip()
    found = GITHUB_URL.fullmatch(url)
    if not found:
        raise Failed(f"the URL of remote {remote} names no host/owner/repo for gh")
    host = found["host"] or found["scp_host"]
    env = {**os.environ, "GH_REPO": f"{host}/{found['owner']}/{found['name']}"}
    return run(label, ["gh", *argv], ok=ok, env=env)


def release_url(repo: Path, remote: str, tag: str) -> str | None:
    """The URL of the tag's release over REST, or None when the API answers 404.

    gh fills {owner}/{repo} from GH_REPO. On an HTTP error gh api skips --jq and
    prints the error body, so stdout counts only on exit 0.
    """
    argv = ["api", f"repos/{{owner}}/{{repo}}/releases/tags/{tag}", "--jq", ".html_url"]
    found = gh(repo, remote, "gh api", argv, ok=(0, 1))
    if not found.returncode:
        return found.stdout.strip()
    if "HTTP 404" in found.stderr:
        return None
    raise Failed(f"gh api exited 1: {redact(found.stderr)}")


def push_runs(args: argparse.Namespace) -> list[dict]:
    """The runs the push started on sha, read page by page, without the run --run-id names."""
    found, page = [], 1
    while True:
        query = f"head_sha={args.sha}&per_page={PER_PAGE}&page={page}"
        argv = ["api", f"repos/{{owner}}/{{repo}}/actions/runs?{query}"]
        runs = json.loads(gh(args.repo, args.remote, "gh api", argv, ok=(0,)).stdout)
        found += [
            {key: run[key] for key in ("name", "status", "conclusion")} | {"url": run["html_url"]}
            for run in runs["workflow_runs"]
            if run["event"] == "push" and run["head_sha"] == args.sha and run["id"] != args.run_id
        ]
        if len(runs["workflow_runs"]) < PER_PAGE:
            return found
        page += 1


def wait_for_checks(args: argparse.Namespace, plan: dict) -> str | None:
    """Poll the checks until all have completed or the cap has passed; the cause of a fail."""
    deadline, reads = time.monotonic() + args.wait_minutes * 60, 0
    while True:
        checks = plan["checks"] = push_runs(args)
        reads += 1
        running = [check["name"] for check in checks if check["status"] != "completed"]
        if not checks:
            # GitHub may list the push runs a moment after this run starts: read once more.
            if reads > 1:
                return "missing checks: two reads found no push run on sha but this one"
        elif not running:
            red = [
                f"{c['name']} ({c['conclusion']})" for c in checks if c["conclusion"] not in GREEN
            ]
            return f"red checks: {', '.join(red)}" if red else None
        elif time.monotonic() >= deadline:
            return f"checks still running after {args.wait_minutes:g} minutes: {', '.join(running)}"
        time.sleep(args.poll_seconds)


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
    on_remote = remote_tag(args.repo, args.remote, tag)
    plan["tag_on_remote"] = bool(on_remote)
    at = on_remote or commit(args.repo, f"refs/tags/{tag}")
    if at and at != args.sha:
        if report["state"] == "released":
            return "idle", f"{version} is already tagged as {tag} at {at}", 0
        return "fail", f"{tag} already exists on {args.remote} at {at}, not at sha", TAG_ELSEWHERE
    notes = release_state(args.repo, "--section", version).stdout
    if not notes.strip():
        changelog = report["changelog"]["file"]
        return "fail", f"the {changelog} section for {version} is empty", UNRELEASABLE
    plan["notes"] = notes
    if not at:
        return "release", f"{report['version_source']} changed and {tag} is untagged", 0
    plan["url"] = release_url(args.repo, args.remote, tag) if on_remote else None
    if plan["url"]:
        return "done", f"{tag} already points at sha and has a release", 0
    local = "" if on_remote else f", only in the checkout: the run pushes it to {args.remote}"
    return "tagged", f"{tag} already points at sha{local}; its release is missing", 0


def create_release(repo: Path, remote: str, plan: dict) -> str:
    """Create the release from the pushed tag; --verify-tag refuses a tag the remote lacks."""
    with tempfile.TemporaryDirectory() as tmp:
        notes = Path(tmp, "notes.md")
        notes.write_text(plan["notes"], encoding="utf-8")
        argv = ["release", "create", plan["tag"], "--verify-tag", "--title", plan["title"]]
        argv += ["--notes-file", str(notes)] + (["--prerelease"] if plan["prerelease"] else [])
        return gh(repo, remote, "gh release create", argv, ok=(0,)).stdout.strip()


def act(args: argparse.Namespace, plan: dict) -> tuple[str, str, int]:
    """Wait for the checks and tag (release only), push a tag the remote lacks, release."""
    tag = plan["tag"]
    if plan["outcome"] == "release":
        cause = wait_for_checks(args, plan)
        if cause:
            return "fail", f"{cause}; nothing was tagged", CHECKS
        identity = ["-c", f"user.name={BOT[0]}", "-c", f"user.email={BOT[1]}"]
        argv = ["git", "-C", str(args.repo), *identity, "tag", "-a", tag, "-m", plan["title"]]
        run("git tag", [*argv, args.sha], ok=(0,))
    if not plan["tag_on_remote"]:
        pushed = git(args.repo, "push", args.remote, f"refs/tags/{tag}", ok=(0, 1))
        if pushed.returncode and TAG_EXISTS.search(pushed.stderr):
            cause = f"{tag} appeared on {args.remote} meanwhile, so nothing was released"
            return "fail", f"{cause}: {redact(pushed.stderr)}", TAG_ELSEWHERE
        if pushed.returncode:
            raise Failed(f"git push exited 1, so nothing was released: {redact(pushed.stderr)}")
    plan["url"] = create_release(args.repo, args.remote, plan)
    return plan["outcome"], plan["reason"], 0


def write_summary(plan: dict) -> None:
    """Append the outcome to the job summary when the runner provides the file."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [
        f"## Release: {plan['outcome']}\n",
        f"- Tag: `{plan['tag'] or 'none'}`",
        f"- Commit: `{plan['sha']}`",
        f"- Release: {plan['url'] or 'none'}",
        f"- Reason: {plan['reason']}",
    ]
    if plan["checks"]:
        lines.append("- Checks, the push runs on the commit:")
        for check in plan["checks"]:
            state = check["conclusion"] or check["status"]
            lines.append(f"  - [{check['name']}]({check['url']}): {state}")
    if plan["outcome"] in ("release", "tagged"):
        lines.append(f"\n{NO_FOLLOW_UP}")
    with open(path, "a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n")


def full_sha(value: str) -> str:
    if not FULL_SHA.fullmatch(value):
        raise argparse.ArgumentTypeError(f"not a full commit SHA: {value!r}")
    return value


def non_negative(value: str) -> float:
    number = float(value)
    if not (math.isfinite(number) and number >= 0):
        raise argparse.ArgumentTypeError(f"must be 0 or more and finite: {value!r}")
    return number


def remote_name(value: str) -> str:
    if value.startswith("-"):
        raise argparse.ArgumentTypeError(f"a remote cannot start with '-': {value!r}")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="release_publish.py",
        description="Decide whether a push to the default branch is a release; tag and release it.",
        epilog=(
            "examples:\n"
            '  release_publish.py --before "$BEFORE" --sha "$SHA"\n'
            "  release_publish.py --repo ~/pkg --dry-run \\\n"
            '      --before "$(git -C ~/pkg rev-parse HEAD~1)" \\\n'
            '      --sha "$(git -C ~/pkg rev-parse HEAD)"\n'
            "env: GITHUB_STEP_SUMMARY, when set, is the file the job summary is appended to;\n"
            "  GITHUB_RUN_ID is the default of --run-id\n"
            "exit: 0 idle, release, tagged or done (the outcome is on stdout) | 2 usage |\n"
            "  3 not releasable (state, empty section) | 4 HEAD or range unreadable |\n"
            "  5 tag on the remote at another commit, also when it appears during the push |\n"
            "  6 git, gh, remote or state error, including any other failed push |\n"
            "  7 checks red, missing or still running at the cap, so nothing was tagged"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", type=Path, default=Path(), help="checkout (default: cwd)")
    parser.add_argument("--before", required=True, type=full_sha, help="the push's old tip")
    parser.add_argument("--sha", required=True, type=full_sha, help="the pushed commit, HEAD")
    parser.add_argument(
        "--remote",
        default="origin",
        type=remote_name,
        help="remote to read and push tags; its URL names the GitHub repository",
    )
    parser.add_argument(
        "--run-id",
        type=int,
        default=os.environ.get("GITHUB_RUN_ID"),
        help="this workflow run, left out of the checks (default: GITHUB_RUN_ID)",
    )
    parser.add_argument(
        "--wait-minutes",
        type=non_negative,
        default=60,
        help="how long to wait at most for running checks (default: 60)",
    )
    parser.add_argument(
        "--poll-seconds",
        type=non_negative,
        default=30,
        help="pause between two reads of the checks (default: 30)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan, read no checks, write nothing"
    )
    args = parser.parse_args()
    if not args.repo.is_dir():
        parser.error(f"not a directory: {args.repo}")

    fields = ("state", "version_source", "package", "version", "tag", "title", "prerelease")
    plan = {"outcome": None, "reason": None, "before": args.before, "sha": args.sha}
    plan.update(dict.fromkeys(fields), tag_on_remote=None, url=None, notes=None, problems=[])
    plan["checks"] = None
    try:
        plan["outcome"], plan["reason"], code = decide(args, plan)
        if plan["outcome"] in ("release", "tagged") and not args.dry_run:
            plan["outcome"], plan["reason"], code = act(args, plan)
    except Failed as exc:
        plan["outcome"], plan["reason"], code = "fail", str(exc), ERROR
    print(json.dumps(plan, indent=2))
    if not args.dry_run:
        write_summary(plan)
    # The job log's line for the skill's `tag` procedure; for a fail, also its cause.
    print(f"{plan['outcome']}: {plan['reason']}", file=sys.stderr)
    sys.exit(code)


if __name__ == "__main__":
    main()
