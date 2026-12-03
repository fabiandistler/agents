"""Fail a pull request over 500 changed lines unless its body has a `Size:` line.

Changed lines are additions plus deletions from the pull request's files, minus
generated files: lock files, and the paths the base commit's root .gitattributes
marks linguist-generated or linguist-vendored. The base commit is read through
the API, so the pull request cannot change its own exclusions.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from check_pr_issue_links import markdown_prose
from pr_github_client import (
    REPO_PATTERN,
    FetchError,
    GitHubClient,
    MissingTokenError,
    get_json,
    paginate,
)

LIMIT = 500
# GitHub lists at most 3000 files of a pull request.
FILE_LIST_LIMIT = 3000
GENERATED_ATTRIBUTES = ("linguist-generated", "linguist-vendored")
RAW_ACCEPT = "application/vnd.github.raw+json"
LOCK_FILE_NAMES = frozenset(
    {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "go.sum"}
)
SIZE_LINE = re.compile(r"^ {0,3}Size:[ \t]*(\S.*)$", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class Size:
    """The counted lines of a pull request, and the generated ones left out."""

    lines: int
    generated_lines: int
    complete: bool


@dataclass(frozen=True)
class PullRequestSize:
    body: str
    head_sha: str
    size: Size


def count_changed_lines(files: Sequence[dict], gitattributes: str, total_files: int) -> Size:
    """Sum additions and deletions of ``files``; ``total_files`` is the PR's file count."""
    generated = _generated_matcher(gitattributes)
    lines = generated_lines = 0
    for entry in files:
        changed = entry["additions"] + entry["deletions"]
        if _is_lock_file(entry["filename"]) or generated(entry["filename"]):
            generated_lines += changed
        else:
            lines += changed
    return Size(lines, generated_lines, complete=total_files <= len(files))


def size_errors(size: Size, body: str, *, limit: int = LIMIT) -> list[str]:
    """The findings for a pull request of this size; none when it fits or says why not."""
    if size.complete and size.lines <= limit:
        return []
    if SIZE_LINE.search(markdown_prose(body)):
        return []
    if size.complete:
        problem = (
            f"The pull request changes {size.lines} lines, above the limit of {limit} "
            f"({size.generated_lines} generated lines not counted)."
        )
    else:
        problem = (
            f"The pull request changes more than {FILE_LIST_LIMIT} files, "
            "so its lines cannot be counted."
        )
    remedy = "Split it into smaller pull requests, or add a line 'Size: <reason>' to the body."
    return [f"{problem} {remedy}"]


def read_pull_request(client, repo: str, number: int) -> PullRequestSize:
    """The body, head commit and size of a pull request, read through the API."""
    path = f"/repos/{repo}/pulls/{number}"
    pull = get_json(client, path)
    try:
        body = pull["body"] or ""
        head_sha = pull["head"]["sha"]
        base_sha = pull["base"]["sha"]
        total_files = pull["changed_files"]
        if not (isinstance(body, str) and isinstance(head_sha, str) and isinstance(base_sha, str)):
            raise TypeError
        if type(total_files) is not int:
            raise TypeError
    except (KeyError, TypeError) as error:
        raise FetchError(f"GitHub API returned an unexpected payload for {path}") from error
    files = paginate(client, f"{path}/files")
    try:
        size = count_changed_lines(files, _read_gitattributes(client, repo, base_sha), total_files)
    except (KeyError, TypeError) as error:
        raise FetchError(f"GitHub API returned an unexpected file list for {path}") from error
    return PullRequestSize(body, head_sha, size)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Example:\n  GITHUB_TOKEN=... python3 scripts/check_pr_size.py --repo o/r --pr 1\n"
        "Exit: 0 pass | 1 over the limit | 2 usage error | 3 API error or stale head",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", required=True, help="base owner/repository")
    parser.add_argument("--pr", required=True, type=int, help="pull request number")
    parser.add_argument("--expected-head", help="reject a changed head commit")
    args = parser.parse_args(argv)
    if not REPO_PATTERN.fullmatch(args.repo) or args.pr <= 0:
        parser.error("repo must be owner/repository and pr must be positive")
    try:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise MissingTokenError("GITHUB_TOKEN is not set")
        pull = read_pull_request(GitHubClient(token), args.repo, args.pr)
    except FetchError as error:
        sys.stderr.write(f"{error}\n")
        return 3
    if args.expected_head and pull.head_sha != args.expected_head:
        sys.stderr.write("Pull request head changed; rerun the check on the current head\n")
        return 3
    errors = size_errors(pull.size, pull.body)
    print(
        json.dumps(
            {
                "status": "fail" if errors else "pass",
                "changed_lines": pull.size.lines,
                "generated_lines": pull.size.generated_lines,
                "limit": LIMIT,
            }
        )
    )
    for error in errors:
        sys.stderr.write(error + "\n")
    return int(bool(errors))


def _is_lock_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return name.endswith(".lock") or name in LOCK_FILE_NAMES


def _read_gitattributes(client, repo: str, base_sha: str) -> str:
    try:
        response = client.get(
            f"/repos/{repo}/contents/.gitattributes", params={"ref": base_sha}, accept=RAW_ACCEPT
        )
    except FetchError as error:
        if error.status == 404:
            return ""
        raise
    return response.text


def _generated_matcher(gitattributes: str):
    """A predicate for the paths the attributes mark generated or vendored."""
    rules = []
    for line in gitattributes.splitlines():
        fields = line.split()
        if not fields or fields[0].startswith(("#", '"', "[attr]")):
            continue
        pattern = _glob_regex(fields[0])
        for attribute in fields[1:]:
            name, _, value = attribute.lstrip("-!").partition("=")
            if name in GENERATED_ATTRIBUTES:
                is_set = not attribute.startswith(("-", "!")) and value in ("", "true")
                rules.append((pattern, name, is_set))

    def is_generated(path: str) -> bool:
        # The last matching line decides each attribute.
        state: dict[str, bool] = {}
        for pattern, name, is_set in rules:
            if pattern.fullmatch(path):
                state[name] = is_set
        return any(state.values())

    return is_generated


def _glob_regex(pattern: str) -> re.Pattern[str]:
    """A .gitattributes pattern as a regex over a repository-relative path."""
    anchored = pattern.startswith("/") or "/" in pattern
    pattern = pattern.lstrip("/")
    out = []
    i = 0
    while i < len(pattern):
        char = pattern[i]
        at_segment_start = i == 0 or pattern[i - 1] == "/"
        if pattern.startswith("**/", i) and at_segment_start:
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            out.append("/.*")
            i += 3
        elif char == "*":
            out.append("[^/]*")
            i += 1
            while i < len(pattern) and pattern[i] == "*":
                i += 1
        elif char == "?":
            out.append("[^/]")
            i += 1
        elif char == "[" and (end := pattern.find("]", i + 2)) != -1:
            body = pattern[i + 1 : end]
            out.append("[" + ("^" + body[1:] if body.startswith("!") else body) + "]")
            i = end + 1
        elif char == "\\" and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(char))
            i += 1
    return re.compile(("" if anchored else "(?:.*/)?") + "".join(out))


if __name__ == "__main__":
    sys.exit(main())
