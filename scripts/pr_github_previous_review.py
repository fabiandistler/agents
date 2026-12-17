"""The bot's previous review of a pull request, for ``pr_github.fetch_context``.

A re-review that does not know its earlier findings reviews the whole pull
request again (issue #1550). This module reads the review bot's sticky comment
(the one ``factory_handoff`` attributes to the workflow bot), takes the verdict
and findings of the commit it reviewed, and asks GitHub's compare API for the
diff from that commit to the current head. The comment shows a short SHA;
the compare answer resolves it to the full one.

Anything but an earlier, successful review of an ancestor of the head is a
first review, and the context gets no ``previous_review`` field: no sticky, a
sticky of a review that did not run, the same head (a rerun asks for a fresh
review), a force push (``diverged``) or a commit GitHub cannot find. The delta
keeps only the files of the pull request's own diff, so the files a merge of
the default branch brings in drop out.
"""

from __future__ import annotations

import re
import sys

from factory_handoff import REVIEW_STICKY, read_markers
from pr_context import SEVERITIES, VERDICTS
from pr_github_client import FetchError, ReadClient, get_json

# The cap on the delta the context carries; the review caps it again to its room.
DELTA_LIMIT = 32 * 1024
# GitHub's compare lists at most this many files.
COMPARE_FILE_LIMIT = 300

# The lines of the sticky comment that pr_comment.py renders.
_REVIEWED = re.compile(r"^Reviewed commit `(?P<sha>[0-9a-f]{7,40})`\.$", re.MULTILINE)
_VERDICT = re.compile(
    r"^(?:## Automated PR review: risk \*\*[a-z]+\*\*, verdict|Verdict:)"
    rf" \*\*(?P<verdict>{'|'.join(VERDICTS)})\*\*$",
    re.MULTILINE,
)
_FINDING = re.compile(
    rf"^- `(?P<location>[^`]*)` — \*\*(?P<severity>{'|'.join(SEVERITIES)})\*\*: (?P<message>.*)$"
)
_FIX = re.compile(r"^  - Fix: (?P<suggestion>.*)$")


def fetch_previous_review(
    client: ReadClient, repo: str, comments: list[dict], head_sha: str, paths: set[str]
) -> dict | None:
    """The previous review of the pull request at ``head_sha``, or None for a first review.

    ``paths`` are the files of the pull request's own diff.
    """
    reads = read_markers(REVIEW_STICKY, comments)
    if not reads:
        return None
    body = str(reads[0].entry.get("body"))
    reviewed = _REVIEWED.search(body)
    verdict = _VERDICT.search(body)
    if reviewed is None or verdict is None or head_sha.startswith(reviewed["sha"]):
        return None
    path = f"/repos/{repo}/compare/{reviewed['sha']}...{head_sha}"
    try:
        comparison = get_json(client, path)
    except FetchError as error:
        # The reviewed commit is gone or ambiguous; the review starts over.
        print(f"pr_github.py: previous review not compared (HTTP {error.status})", file=sys.stderr)
        return None
    if not isinstance(comparison, dict) or comparison.get("status") != "ahead":
        return None
    base = comparison.get("base_commit")
    previous_sha = base.get("sha") if isinstance(base, dict) else None
    if not isinstance(previous_sha, str):
        return None
    delta, delta_status = _delta(comparison.get("files"), paths)
    return {
        "head_sha": previous_sha,
        "verdict": verdict["verdict"],
        "findings": _findings(body),
        "delta": delta,
        "delta_status": delta_status,
    }


def _findings(body: str) -> list[dict]:
    findings: list[dict] = []
    for line in body.splitlines():
        if (fix := _FIX.match(line)) and findings and not findings[-1]["suggestion"]:
            findings[-1]["suggestion"] = fix["suggestion"]
        elif finding := _FINDING.match(line):
            path, colon, line_number = finding["location"].rpartition(":")
            if not (colon and line_number.isdigit()):
                path, line_number = finding["location"], ""
            findings.append(
                {
                    "path": path,
                    # A line 0, which a model can name, is no line.
                    "line": int(line_number or 0) or None,
                    "severity": finding["severity"],
                    "message": finding["message"],
                    "suggestion": "",
                }
            )
    return findings


def _delta(files: object, paths: set[str]) -> tuple[str, str]:
    """The diff sections of the files in ``paths``, capped, and complete or truncated."""
    listed = files if isinstance(files, list) else []
    complete = len(listed) < COMPARE_FILE_LIMIT
    sections = ""
    for entry in listed:
        name = entry.get("filename") if isinstance(entry, dict) else None
        if name not in paths:
            continue
        patch = entry.get("patch")
        section = f"diff --git a/{name} b/{name}\n{patch}\n"
        if not isinstance(patch, str) or len((sections + section).encode()) > DELTA_LIMIT:
            complete = False
            continue
        sections += section
    return sections, "complete" if complete else "truncated"
