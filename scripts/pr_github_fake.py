"""Test double for the GitHub REST fetcher (scripts/pr_github.py).

``FakeClient`` speaks the same ``get`` contract as ``GitHubClient`` and returns
``Response`` objects, so the ``test_pr_github*`` suites exercise pagination,
diff fetching and base-file budgeting without a network call.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pr_github
import pr_github_client
from implementer_contract import release_marker
from pr_context import PROTECTED_SKILLS_PATH, SELF_MERGE_PATHS_PATH

REPO = "fabiandistler/agents"
NUMBER = 42
PR_PATH = f"/repos/{REPO}/pulls/{NUMBER}"
FILES_PATH = f"{PR_PATH}/files"
COMMENTS_PATH = f"/repos/{REPO}/issues/{NUMBER}/comments"
REVIEWS_PATH = f"{PR_PATH}/reviews"
CONTENTS_PREFIX = f"/repos/{REPO}/contents/"
# The policy lists that the fetcher reads raw at the base commit.
POLICY_LIST_CONTENTS = tuple(
    f"{CONTENTS_PREFIX}{path}" for path in (PROTECTED_SKILLS_PATH, SELF_MERGE_PATHS_PATH)
)
TREE_PATH = f"/repos/{REPO}/git/trees/base-sha"
ISSUES_PREFIX = f"/repos/{REPO}/issues/"
COLLABORATORS_PREFIX = f"/repos/{REPO}/collaborators/"

SCRIPT = Path(__file__).resolve().parent / "pr_github.py"
DIFF_ACCEPT = "application/vnd.github.v3.diff"

OMITTED = object()


@dataclass
class Call:
    path: str
    params: dict
    accept: str | None


def json_response(payload: object, status: int = 200) -> pr_github_client.Response:
    return pr_github_client.Response(status=status, body=json.dumps(payload).encode("utf-8"))


def text_response(text: str, status: int = 200) -> pr_github_client.Response:
    return pr_github_client.Response(status=status, body=text.encode("utf-8"))


@dataclass
class IssueThread:
    """One issue as the REST API serves it: the issue itself, its comments and its events.

    ``issue`` is the payload, or a ``Response`` to serve as is (an error status).
    """

    issue: object
    comments: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)


@dataclass
class FakePullRequest:
    """The pull request as the REST API serves it: its payload, diff, files, comments and reviews.

    The page tuples are what successive ``page=`` requests return.
    """

    payload: dict = field(default_factory=lambda: pull_request())
    file_pages: tuple[list[dict], ...] = ([],)
    comment_pages: tuple[list[dict], ...] = ([],)
    review_pages: tuple[list[dict], ...] = ([],)
    diff: str = ""


@dataclass
class FakeBaseCommit:
    """The base commit as the REST API serves it: its recursive tree and file contents.

    A ``contents`` value is the payload, or a ``Response`` to serve as is, such
    as a raw policy list (``text_response``).
    """

    tree: object = field(
        default_factory=lambda: {"sha": "base-sha", "tree": [], "truncated": False}
    )
    contents: dict[str, Any] = field(default_factory=dict)


class FakeClient:
    """A routed fake for the read-only client surface."""

    def __init__(
        self,
        pr: FakePullRequest | None = None,
        *,
        base: FakeBaseCommit | None = None,
        issues: dict[int, IssueThread] | None = None,
        collaborators: dict[str, str] | None = None,
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.pr = pr or FakePullRequest()
        self.base = base or FakeBaseCommit()
        self.issues = issues or {}
        # A login's base role, as the collaborator permission endpoint reports it.
        self.collaborators = collaborators or {}
        self.errors = errors or {}
        self.calls: list[Call] = []

    def get(
        self, path: str, params: dict | None = None, accept: str | None = None
    ) -> pr_github_client.Response:
        params = dict(params or {})
        self.calls.append(Call(path, params, accept))
        # An error keyed "<path>#diff" fails only the raw diff request.
        error_key = f"{path}#diff" if accept == DIFF_ACCEPT else path
        if error_key in self.errors:
            raise self.errors[error_key]
        if path == PR_PATH:
            if accept == DIFF_ACCEPT:
                return text_response(self.pr.diff)
            return json_response(self.pr.payload)
        paged = {
            FILES_PATH: self.pr.file_pages,
            COMMENTS_PATH: self.pr.comment_pages,
            REVIEWS_PATH: self.pr.review_pages,
        }
        if path in paged:
            return _page(paged[path], params)
        if path == TREE_PATH:
            if params != {"recursive": "1"}:
                raise AssertionError("the base tree must be fetched recursively")
            return json_response(self.base.tree)
        if path.startswith(CONTENTS_PREFIX):
            return self._get_contents(path)
        if path.startswith(ISSUES_PREFIX):
            return self._get_issue_thread(path, params)
        if path.startswith(COLLABORATORS_PREFIX):
            return self._get_permission(path)
        raise AssertionError(f"unexpected GET {path}")

    def _get_contents(self, path: str) -> pr_github_client.Response:
        """A base file's contents; 404 for a path the fake does not hold."""
        handler = self.base.contents.get(path[len(CONTENTS_PREFIX) :])
        if handler is None:
            raise pr_github_client.FetchError(f"GitHub API returned 404 for {path}", status=404)
        if isinstance(handler, pr_github_client.Response):
            return handler
        return json_response(handler)

    def _get_permission(self, path: str) -> pr_github_client.Response:
        """A login's repository permission; 404 for a login the fake does not know."""
        login, _, rest = path[len(COLLABORATORS_PREFIX) :].partition("/")
        if rest != "permission":
            raise AssertionError(f"unexpected GET {path}")
        if login not in self.collaborators:
            raise pr_github_client.FetchError(f"GitHub API returned 404 for {path}", status=404)
        return json_response({"permission": self.collaborators[login]})

    def _get_issue_thread(self, path: str, params: dict) -> pr_github_client.Response:
        """An issue, its comments or its events; 404 for an issue the fake does not hold."""
        number, _, rest = path[len(ISSUES_PREFIX) :].partition("/")
        if not number.isdigit():
            raise AssertionError(f"unexpected GET {path}")
        thread = self.issues.get(int(number))
        if thread is None:
            raise pr_github_client.FetchError(f"GitHub API returned 404 for {path}", status=404)
        if rest == "comments":
            return _page((thread.comments,), params)
        if rest == "events":
            return _page((thread.events,), params)
        if rest:
            raise AssertionError(f"unexpected GET {path}")
        if isinstance(thread.issue, pr_github_client.Response):
            return thread.issue
        return json_response(thread.issue)

    def issue_calls(self) -> list[Call]:
        return [
            call
            for call in self.calls
            if call.path.startswith(ISSUES_PREFIX) and call.path[len(ISSUES_PREFIX) :].isdigit()
        ]

    def contents_calls(self) -> list[Call]:
        """The base-file content requests; a policy list is not one."""
        return [
            call
            for call in self.calls
            if call.path.startswith(CONTENTS_PREFIX) and call.path not in POLICY_LIST_CONTENTS
        ]


def _page(pages: tuple[list[dict], ...], params: dict) -> pr_github_client.Response:
    if params.get("per_page") != 100:
        raise AssertionError("pagination must request per_page=100")
    page = int(params.get("page", 1))
    if page > len(pages):
        raise AssertionError(f"page {page} requested but only {len(pages)} exist")
    return json_response(pages[page - 1])


def pull_request(**overrides: object) -> dict:
    payload = {
        "number": NUMBER,
        "title": "Fix docs",
        "body": "Body",
        "user": {"login": "fabiandistler"},
        "head": {
            "sha": "abc123",
            "ref": "fix/x",
            "repo": {"full_name": REPO},
        },
        "base": {
            "ref": "main",
            "sha": "base-sha",
            "repo": {"full_name": REPO, "default_branch": "main"},
        },
        "node_id": "PR_kwDOtest42",
        "state": "open",
        "draft": False,
        "mergeable": True,
        "labels": [{"name": "do-not-merge"}],
    }
    payload.update(overrides)
    return payload


def api_file(
    path: str,
    *,
    status: str = "modified",
    additions: int = 1,
    deletions: int = 0,
    patch: object = OMITTED,
    previous: str | None = None,
) -> dict:
    entry = {
        "filename": path,
        "status": status,
        "additions": additions,
        "deletions": deletions,
    }
    if patch is not OMITTED:
        entry["patch"] = patch
    else:
        entry["patch"] = "@@ -1 +1 @@\n"
    if previous is not None:
        entry["previous_filename"] = previous
    return entry


def binary_api_file(path: str, *, additions: int = 1, deletions: int = 0) -> dict:
    entry = {
        "filename": path,
        "status": "modified",
        "additions": additions,
        "deletions": deletions,
    }
    # No patch key: GitHub omits it for binary content.
    return entry


def contents_response(text: str | bytes, *, encoding: str = "base64", type_: str = "file") -> dict:
    data = text.encode("utf-8") if isinstance(text, str) else text
    return {
        "type": type_,
        "encoding": encoding,
        "size": len(data),
        "content": base64.b64encode(data).decode("ascii"),
    }


def api_comment(body: str, association: str | None = "OWNER", login: str = "someone") -> dict:
    return {"id": 1, "body": body, "user": {"login": login}, "author_association": association}


def api_issue(number: int, *, title: str = "", body: str = "", association: str = "OWNER") -> dict:
    return {
        "number": number,
        "title": title or f"Issue {number}",
        "body": body or f"Body of issue {number}",
        "author_association": association,
    }


def release_pin(body: str, *, at: str, login: str = "github-actions[bot]") -> dict:
    """An issue comment holding the audit release marker for ``body``, posted at ``at``."""
    return {
        "body": release_marker({"body": body}) + "\nReleased.",
        "user": {"login": login, "type": "Bot"},
        "created_at": at,
        "author_association": "NONE",
    }


def tree_entry(path: str, type_: str = "blob") -> dict:
    return {"path": path, "mode": "100644", "type": type_, "sha": "0" * 40}


def fetch(client: FakeClient) -> dict:
    return pr_github.fetch_context(REPO, NUMBER, client=client)
