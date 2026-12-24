"""Check a PR's closing declarations against GitHub's resolved issue links."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from collections.abc import Set as AbstractSet
from pathlib import Path

REFERENCE = r"(?:https://github\.com/[\w.-]+/[\w.-]+/issues/|[\w.-]+/[\w.-]+#|#)[1-9]\d*"
CLOSING = re.compile(
    rf"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\s*:?\s+({REFERENCE})", re.IGNORECASE
)
PART_OF = re.compile(rf"\bpart\s+of\s*:?\s+({REFERENCE})", re.IGNORECASE)
# Only a line that starts with "No issue:" states it; "no issue" in a sentence does not.
NO_ISSUE = re.compile(r"^[ \t]*no[ -]issue[ \t]*:", re.IGNORECASE | re.MULTILINE)
CONTINUATION = re.compile(rf"\s*(?:,\s*(?:and\s+)?|and\s+)({REFERENCE})", re.IGNORECASE)
QUERY = """query($owner:String!,$name:String!,$number:Int!,$cursor:String) {
  repository(owner:$owner,name:$name) {
    defaultBranchRef { name }
    pullRequest(number:$number) {
      body baseRefName headRefOid
      closingIssuesReferences(first:100,after:$cursor) {
        nodes { number repository { nameWithOwner } }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}"""
ISSUE_QUERY = """query($owner:String!,$name:String!,$number:Int!) {
  repository(owner:$owner,name:$name) { issue(number:$number) { number } }
}"""


class GitHubError(Exception):
    """The live pull-request snapshot could not be obtained consistently."""


def closing_references(body: str, repo: str) -> set[str]:
    """Every issue a PR body declares it closes, as lower-case ``owner/repo#n``."""
    return {
        reference
        for first, comma_joined in _closing_declarations(markdown_prose(body), repo)
        for reference in (first, *comma_joined)
    }


def native_closing_references(body: str, repo: str) -> set[str]:
    """The issues GitHub itself closes for a PR body: only the one right after each keyword."""
    return {first for first, _ in _closing_declarations(markdown_prose(body), repo)}


def part_of_references(body: str, repo: str) -> set[str]:
    """Every issue a PR body says it is part of, as lower-case ``owner/repo#n``."""
    return {
        normalized_reference(match[1], repo) for match in PART_OF.finditer(markdown_prose(body))
    }


def issue_link_errors(
    body: str,
    repo: str,
    linked: set[str],
    *,
    default_base: bool,
    resolved: AbstractSet[str] = frozenset(),
) -> list[str]:
    """Compare closing intent, including accidentally comma-joined issues.

    ``resolved`` holds the "Part of" references that are issues. Such a link
    never closes its issue, so it is not compared with GitHub's closing links.
    """
    prose = markdown_prose(body)
    declared: set[str] = set()
    malformed: list[str] = []
    for first, comma_joined in _closing_declarations(prose, repo):
        declared.add(first)
        for reference in comma_joined:
            declared.add(reference)
            malformed.append(
                f"{_display(reference, repo)} needs its own closing keyword; "
                f"use 'Closes {_display(first, repo)}, closes {_display(reference, repo)}'"
            )
    errors = list(dict.fromkeys(malformed))
    part_of = part_of_references(body, repo)
    errors.extend(
        f"Part of {_display(x, repo)} does not resolve to an issue"
        for x in sorted(part_of - resolved)
    )
    states_no_issue = bool(NO_ISSUE.search(prose))
    if not declared and not part_of and not states_no_issue:
        errors.append(
            "Add a closing issue declaration, 'Part of #n' or a line 'No issue: <reason>'"
        )
    if declared and states_no_issue:
        errors.append(
            "A 'no issue' body must not declare a closing; GitHub would close "
            + ", ".join(_display(x, repo) for x in sorted(declared))
            + ". Write 'Refs #n' or '(#n)' instead"
        )
    if default_base:
        missing = declared - linked
        extra = linked - declared
        if missing:
            errors.append(
                "Unlinked closing issues: " + ", ".join(_display(x, repo) for x in sorted(missing))
            )
        if extra:
            errors.append(
                "Closing links absent from the body: "
                + ", ".join(_display(x, repo) for x in sorted(extra))
            )
    return errors


def read_pull_request(repo: str, number: int) -> tuple[dict[str, str], set[str]]:
    """Read all native closing links without mixing changing PR snapshots."""
    owner, name = repo.split("/")
    cursor = None
    seen_cursors: set[str] = set()
    linked: set[str] = set()
    snapshot = None
    while True:
        payload = _query({"owner": owner, "name": name, "number": number, "cursor": cursor})
        try:
            repository = payload["data"]["repository"]
            pull = repository["pullRequest"]
            current = {key: pull[key] for key in ("body", "baseRefName", "headRefOid")}
            current["defaultBranch"] = repository["defaultBranchRef"]["name"]
            if not all(isinstance(value, str) for value in current.values()):
                raise TypeError
            connection = pull["closingIssuesReferences"]
            nodes = connection["nodes"]
            if not isinstance(nodes, list):
                raise TypeError
            for node in nodes:
                issue_number = node["number"]
                issue_repo = node["repository"]["nameWithOwner"]
                if (
                    type(issue_number) is not int
                    or issue_number <= 0
                    or not isinstance(issue_repo, str)
                ):
                    raise TypeError
                _repo(issue_repo)
                linked.add(f"{issue_repo.lower()}#{issue_number}")
            page = connection["pageInfo"]
            if type(page["hasNextPage"]) is not bool:
                raise TypeError
            next_cursor = page["endCursor"]
        except (KeyError, TypeError, ValueError) as error:
            raise GitHubError("GitHub response has an invalid pull-request shape") from error
        if snapshot is not None and current != snapshot:
            raise GitHubError("Pull request changed while reading closing links; rerun the check")
        snapshot = current
        if not page["hasNextPage"]:
            return snapshot, linked
        if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
            raise GitHubError("GitHub returned invalid closing-link pagination")
        seen_cursors.add(next_cursor)
        cursor = next_cursor


def resolve_issues(references: set[str]) -> set[str]:
    """The ``owner/repo#n`` references that name an existing issue, not a pull request."""
    resolved = set()
    for reference in sorted(references):
        repository, number = reference.rsplit("#", 1)
        owner, name = repository.split("/")
        payload = _issue_query({"owner": owner, "name": name, "number": int(number)})
        try:
            repository_data = payload["data"]["repository"]
            issue = None if repository_data is None else repository_data["issue"]
            if issue is not None and type(issue["number"]) is not int:
                raise TypeError
        except (KeyError, TypeError) as error:
            raise GitHubError("GitHub response has an invalid issue shape") from error
        if issue is not None:
            resolved.add(reference)
    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Examples:\n  python3 scripts/check_pr_issue_links.py --repo owner/repo --pr 1\n"
        "  python3 scripts/check_pr_issue_links.py --repo owner/repo --pr 1 --output links.json\n"
        "Exit: 0 pass | 1 policy failure | 2 usage error | 3 API/stale snapshot\n"
        "      4 report write failure",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", required=True, type=_repo, help="base owner/repository")
    parser.add_argument("--pr", required=True, type=_positive, help="pull request number")
    parser.add_argument("--expected-head", help="reject a changed head commit")
    parser.add_argument("--output", type=Path, help="write the full JSON report")
    args = parser.parse_args(argv)
    try:
        snapshot, linked = read_pull_request(args.repo, args.pr)
        if args.expected_head and snapshot["headRefOid"] != args.expected_head:
            raise GitHubError("Pull request head changed; rerun the check on the current head")
        default_base = snapshot["baseRefName"] == snapshot["defaultBranch"]
        resolved = resolve_issues(part_of_references(snapshot["body"], args.repo))
        errors = issue_link_errors(
            snapshot["body"], args.repo, linked, default_base=default_base, resolved=resolved
        )
    except GitHubError as error:
        sys.stderr.write(str(error) + "\n")
        return 3
    report = {
        "status": "fail" if errors else "pass",
        "native_comparison": "checked" if default_base else "skipped_non_default_base",
        "linked_issues": sorted(linked),
        "errors": errors,
    }
    if args.output:
        try:
            args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        except OSError:
            sys.stderr.write("Cannot write the report to --output\n")
            return 4
    print(json.dumps({key: report[key] for key in ("status", "native_comparison")}))
    for error in errors[:10]:
        sys.stderr.write(error + "\n")
    if len(errors) > 10:
        sys.stderr.write("Additional violations omitted; use --output for the full report\n")
    return int(bool(errors))


def _closing_declarations(prose: str, repo: str) -> Iterator[tuple[str, list[str]]]:
    """Yield each closing keyword's reference and the references comma-joined to it."""
    for closing in CLOSING.finditer(prose):
        comma_joined = []
        position = closing.end()
        while following := CONTINUATION.match(prose, position):
            comma_joined.append(normalized_reference(following[1], repo))
            position = following.end()
        yield normalized_reference(closing[1], repo), comma_joined


def markdown_prose(body: str) -> str:
    """The prose of a Markdown body: no HTML comments, code blocks or inline code."""
    body = re.sub(r"<!--.*?(?:-->|$)", "", body, flags=re.DOTALL)
    lines = []
    fence = ""
    for line in body.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence):
                fence = ""
        elif marker:
            fence = marker[1]
        elif not line.startswith(("    ", "\t")):
            lines.append(line)
    return re.sub(r"(`+).*?\1", "", "\n".join(lines), flags=re.DOTALL)


def normalized_reference(reference: str, repo: str) -> str:
    """An issue reference in any accepted form, as lower-case ``owner/repo#n``."""
    reference = re.sub(r"^https://github\.com/", "", reference, flags=re.IGNORECASE).replace(
        "/issues/", "#"
    )
    return (repo + reference if reference.startswith("#") else reference).lower()


def _display(reference: str, repo: str) -> str:
    prefix = repo.lower() + "#"
    return reference[len(repo) :] if reference.startswith(prefix) else reference


def _repo(value: str) -> str:
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", value):
        raise ValueError("repo must be owner/repository")
    return value


def _positive(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("pr must be positive")
    return number


def _query(variables: dict[str, object]) -> dict:
    return _graphql(QUERY, variables, not_found_ok=False)


def _issue_query(variables: dict[str, object]) -> dict:
    """One issue lookup; GitHub's NOT_FOUND answers mean the reference does not resolve."""
    return _graphql(ISSUE_QUERY, variables, not_found_ok=True)


def _graphql(query: str, variables: dict[str, object], *, not_found_ok: bool) -> dict:
    executable = shutil.which("gh")
    if executable is None:
        raise GitHubError("GitHub CLI is required for a live check")
    try:
        # External input stays in JSON stdin; the executable and arguments are fixed.
        response = subprocess.run(  # noqa: S603
            [executable, "api", "graphql", "--input", "-"],
            input=json.dumps({"query": query, "variables": variables}),
            text=True,
            capture_output=True,
            timeout=45,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise GitHubError("GitHub closing-link request timed out") from error
    # gh exits non-zero when the answer carries errors, so a NOT_FOUND answer
    # is read from stdout before the exit status decides.
    if response.returncode and not not_found_ok:
        raise GitHubError("GitHub closing-link request failed; verify read access and retry")
    try:
        payload = json.loads(response.stdout)
    except json.JSONDecodeError as error:
        raise GitHubError("GitHub response must be JSON") from error
    if not isinstance(payload, dict):
        raise GitHubError("GitHub closing-link query failed")
    errors = payload.get("errors")
    if errors and not (not_found_ok and _all_not_found(errors)):
        raise GitHubError("GitHub closing-link query failed")
    if response.returncode and not errors:
        raise GitHubError("GitHub closing-link request failed; verify read access and retry")
    return payload


def _all_not_found(errors: object) -> bool:
    return (
        isinstance(errors, list)
        and bool(errors)
        and all(isinstance(error, dict) and error.get("type") == "NOT_FOUND" for error in errors)
    )


if __name__ == "__main__":
    sys.exit(main())
