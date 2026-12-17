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
from collections.abc import Set as AbstractSet

from factory_handoff import REVIEW_STICKY, read_markers
from pr_context import SEVERITIES, VERDICTS
from pr_diff import changed_head_lines
from pr_github_client import FetchError, ReadClient, get_json

# The cap on the delta the context carries; the review caps it again to its room.
DELTA_LIMIT = 32 * 1024
# GitHub caps both lists even when the response is otherwise successful.
COMPARE_FILE_LIMIT = 300
PR_FILE_LIMIT = 3000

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
    client: ReadClient, repo: str, comments: list[dict], head_sha: str, pr_files: list[dict]
) -> dict | None:
    """The previous review and the verified overlap of the two GitHub diffs."""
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
    pr_files_by_path = {entry["filename"]: entry for entry in pr_files}
    compared_files = comparison.get("files")
    delta, delta_status = _delta(compared_files, pr_files_by_path.keys())
    changed_lines = (
        _changed_lines(compared_files, pr_files_by_path) if len(pr_files) < PR_FILE_LIMIT else None
    )
    return {
        "head_sha": previous_sha,
        "verdict": verdict["verdict"],
        "findings": _findings(body),
        "delta": delta,
        "delta_status": delta_status,
        **({"changed_lines": changed_lines} if changed_lines is not None else {}),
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


def _delta(files: object, paths: AbstractSet[str]) -> tuple[str, str]:
    """The diff sections of the files in ``paths``, capped, and complete or truncated."""
    listed = files if isinstance(files, list) else []
    complete = isinstance(files, list) and len(listed) < COMPARE_FILE_LIMIT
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


def _changed_lines(files: object, pr_files: dict[str, dict]) -> dict[str, list[int]] | None:
    # Intersect edits in current-head coordinates to exclude base-only changes.
    if not isinstance(files, list) or len(files) >= COMPARE_FILE_LIMIT:
        return None
    overlap: dict[str, list[int]] = {}
    seen = set()
    for entry in files:
        if not isinstance(entry, dict) or not isinstance(path := entry.get("filename"), str):
            return None
        if path not in pr_files:
            continue
        if path in seen:
            return None
        seen.add(path)
        delta_lines = changed_head_lines(
            entry.get("patch"), entry.get("additions"), entry.get("deletions")
        )
        if delta_lines == set():
            continue
        pr_file = pr_files[path]
        pr_lines = changed_head_lines(
            pr_file.get("patch"), pr_file.get("additions"), pr_file.get("deletions")
        )
        if delta_lines is None or pr_lines is None:
            return None
        if lines := delta_lines & pr_lines:
            overlap[path] = sorted(lines)
    return overlap
