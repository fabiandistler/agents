"""An in-memory GitHub that behaves like production, for ``factory_github`` tests.

``FakeGitHub`` holds one repository's state: refs, commits, issues with
their assignees, issue events, labels, comments, pull requests with their
requested reviewers, commits, files, reviews (a submitted one too) and review
comments, git commits and trees, repository activity, commit statuses,
workflow runs, jobs, check-run annotations and artifacts. It serves the REST
paths ``factory_github`` and ``pr_github.fetch_context`` call and the two
auto-merge GraphQL mutations,
writes change the state, and an error raises ``FetchError`` with the status
and the message that ``GitHubClient`` builds from GitHub's error body. A path
it does not serve is a 404, as GitHub answers one. ``failures`` makes one call
fail as GitHub can, for example with a 502, without a state that causes it;
``graphql_body`` does the same for a GraphQL answer with HTTP 200.
``total_counts`` maps an Actions listing's items key, such as ``"jobs"``, to
the ``total_count`` it reports in place of its length, as GitHub did in issue
#905.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

import _factory_github_actions
import _factory_github_pulls
from _factory_github_pulls import assign, in_state
from pr_github_client import GRAPHQL_PATH, FetchError, Response

NOT_FOUND = (404, "Not Found")
VALIDATION_FAILED = (422, "Validation Failed")
AUTO_MERGE_MUTATIONS = ("enablePullRequestAutoMerge", "disablePullRequestAutoMerge")


def _error(method: str, path: str, status_message: tuple[int, str]) -> FetchError:
    status, message = status_message
    return FetchError(f"GitHub API returned {status} for {method} {path}: {message}", status=status)


def _json(payload: object, status: int = 200) -> Response:
    return Response(status=status, body=json.dumps(payload).encode("utf-8"))


@dataclass
class FakeGitHub:
    """One repository, ``repo``, held in memory; ``dispatches`` records each workflow dispatch.

    ``failures`` maps ``"METHOD path"`` to the ``FetchError`` that call raises;
    ``login`` is the author of every comment a write posts. ``commits`` holds
    the default branch's commits per file path, newest first; the pull request
    parts (``pull_commits`` to ``review_comments``) are keyed by number.
    ``pull_reads`` holds, per number, the fields each single read lays over
    the pull request in turn (the last repeats): GitHub computes ``mergeable``
    only on a single read, and may need several. ``refs`` maps a branch to its
    tip; ``git_commits`` maps a commit's sha to its git commit object, and
    ``trees`` to the entries of its tree. ``activity`` is the repository
    activity, newest first, each with the ``ref`` it was pushed to. A single
    read with a diff media type answers with the diff of ``pull_files``.
    ``statuses`` maps a commit's sha to the statuses posted on it, in order.
    ``compares`` maps a ``BASE...HEAD`` to the comparison GitHub serves for it.
    ``mutations`` records each GraphQL mutation served, by name with its
    variables; an accepted one arms or disarms the pull request's
    ``auto_merge`` as ``login``. A single read of a pull request takes its
    labels from its issue; the ``/pulls`` listing serves each pull request's
    own ``labels``.
    ``graphql_body``, when set, is the body every auto-merge mutation answers
    with HTTP 200 in place of the served one, such as a refusal's errors list
    or a page that is not JSON.
    """

    repo: str = "owner/repo"
    default_branch: str | None = "main"
    refs: dict[str, str] = field(default_factory=dict)
    commits: dict[str, list[dict]] = field(default_factory=dict)
    labels: dict[str, dict] = field(default_factory=dict)
    issues: dict[int, dict] = field(default_factory=dict)
    comments: dict[int, list[dict]] = field(default_factory=dict)
    events: dict[int, list[dict]] = field(default_factory=dict)
    pulls: dict[int, dict] = field(default_factory=dict)
    pull_commits: dict[int, list[dict]] = field(default_factory=dict)
    pull_files: dict[int, list[dict]] = field(default_factory=dict)
    reviews: dict[int, list[dict]] = field(default_factory=dict)
    review_comments: dict[int, list[dict]] = field(default_factory=dict)
    pull_reads: dict[int, list[dict]] = field(default_factory=dict)
    git_commits: dict[str, dict] = field(default_factory=dict)
    trees: dict[str, list[dict]] = field(default_factory=dict)
    activity: list[dict] = field(default_factory=list)
    statuses: dict[str, list[dict]] = field(default_factory=dict)
    compares: dict[str, dict] = field(default_factory=dict)
    mutations: list[dict] = field(default_factory=list)
    graphql_body: bytes | None = None
    runs: dict[str, list[dict]] = field(default_factory=dict)
    jobs: dict[int, list[dict]] = field(default_factory=dict)
    annotations: dict[int, list[dict]] = field(default_factory=dict)
    artifacts: dict[int, list[dict]] = field(default_factory=dict)
    dispatches: list[dict] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    failures: dict[str, FetchError] = field(default_factory=dict)
    total_counts: dict[str, object] = field(default_factory=dict)
    login: str = "github-actions[bot]"

    # --- The client surface ---------------------------------------------------

    def get(
        self, path: str, params: dict[str, object] | None = None, accept: str | None = None
    ) -> Response:
        self._record("GET", path)
        params = params or {}
        local = self._local("GET", path)
        found = (
            self._get_diff(local, accept)
            or self._get_actions(local, params)
            or self._get_compare(local)
            or self._get_repository(path, local, params)
        )
        if found is None:
            raise _error("GET", path, NOT_FOUND)
        return found

    def _get_diff(self, local: str, accept: str | None) -> Response | None:
        match = re.fullmatch(r"/pulls/(\d+)", local)
        if not (accept or "").endswith(".diff") or not match or int(match[1]) not in self.pulls:
            return None
        diff = _factory_github_pulls.diff(self.pull_files.get(int(match[1]), []))
        return Response(status=200, body=diff.encode("utf-8"))

    def _get_compare(self, local: str) -> Response | None:
        match = re.fullmatch(r"/compare/(.+)", local)
        return _json(self.compares[match[1]]) if match and match[1] in self.compares else None

    def _get_actions(self, local: str, params: dict[str, object]) -> Response | None:
        if match := re.fullmatch(r"/actions/runs/(\d+)", local):
            run_id = int(match[1])
            found = [run for runs in self.runs.values() for run in runs if run.get("id") == run_id]
            return _json(found[0]) if found else None
        if match := re.fullmatch(r"/actions/workflows/([^/]+)/runs", local):
            return self._listing("workflow_runs", self._runs(match[1], params), params)
        if match := re.fullmatch(r"/actions/runs/(\d+)(?:/attempts/\d+)?/jobs", local):
            return self._listing("jobs", self.jobs.get(int(match[1]), []), params)
        if match := re.fullmatch(r"/actions/runs/(\d+)/artifacts", local):
            listed = [
                artifact
                for artifact in self.artifacts.get(int(match[1]), [])
                if "name" not in params or artifact["name"] == params["name"]
            ]
            return _json({"total_count": len(listed), "artifacts": listed})
        if match := re.fullmatch(r"/check-runs/(\d+)/annotations", local):
            return self._array(self.annotations.get(int(match[1]), []), params)
        return None

    def _get_repository(self, path: str, local: str, params: dict[str, object]) -> Response | None:
        if local == "":
            repository: dict[str, object] = {"full_name": self.repo}
            if self.default_branch is not None:
                repository["default_branch"] = self.default_branch
            return _json(repository)
        listings = {
            "/branches": [{"name": n, "commit": {"sha": s}} for n, s in self.refs.items()],
            "/labels": list(self.labels.values()),
            "/pulls": in_state(self.pulls.values(), params),
            "/issues": [
                self._issue_payload(issue) for issue in in_state(self.issues.values(), params)
            ],
            "/commits": self.commits.get(str(params.get("path")), []),
            "/activity": [
                activity
                for activity in self.activity
                if params.get("ref")
                in (None, activity.get("ref"), activity.get("ref", "")[len("refs/heads/") :])
            ],
        }
        if local in listings:
            return self._array(listings[local], params)
        if match := re.fullmatch(r"/(issues|pulls)/(\d+)/(\w+)", local):
            parts = {
                ("issues", "comments"): self.comments,
                ("issues", "events"): self.events,
                ("pulls", "commits"): self.pull_commits,
                ("pulls", "files"): self.pull_files,
                ("pulls", "reviews"): self.reviews,
                ("pulls", "comments"): self.review_comments,
            }.get((match[1], match[3]))
            return None if parts is None else self._array(parts.get(int(match[2]), []), params)
        if match := re.fullmatch(r"/issues/(\d+)", local):
            return _json(self._issue_payload(self._issue("GET", path, int(match[1]))))
        if match := re.fullmatch(r"/pulls/(\d+)", local):
            return _json(self._pull("GET", path, int(match[1])))
        if (match := re.fullmatch(r"/branches/(.+)", local)) and match[1] in self.refs:
            return _json({"name": match[1], "commit": {"sha": self.refs[match[1]]}})
        if (match := re.fullmatch(r"/git/commits/(\w+)", local)) and match[1] in self.git_commits:
            return _json(self.git_commits[match[1]])
        if (match := re.fullmatch(r"/git/trees/(\w+)", local)) and match[1] in self.trees:
            return _json({"sha": match[1], "tree": self.trees[match[1]], "truncated": False})
        if match := re.fullmatch(r"/commits/(\w+)/status", local):
            # The combined status holds the latest status of each context.
            latest = {status["context"]: status for status in self.statuses.get(match[1], [])}
            return _json({"sha": match[1], "statuses": list(latest.values())})
        return None

    def post(self, path: str, payload: dict[str, object] | None = None) -> Response:
        self._record("POST", path)
        payload = payload or {}
        local = self._local("POST", path)
        if match := re.fullmatch(r"/actions/workflows/([^/]+)/dispatches", local):
            if not isinstance(payload.get("ref"), str) or payload["ref"] not in self.refs:
                raise _error("POST", path, VALIDATION_FAILED)
            self.dispatches.append({"workflow": match[1], **payload})
            return Response(status=204)
        if local == "/labels":
            name = payload.get("name")
            if not isinstance(name, str) or name in self.labels:
                raise _error("POST", path, VALIDATION_FAILED)
            self.labels[name] = dict(payload)
            return _json(self.labels[name], status=201)
        if match := re.fullmatch(r"/issues/(\d+)/labels", local):
            issue = self._issue("POST", path, int(match[1]))
            names = payload.get("labels")
            for name in names if isinstance(names, list) else []:
                self.labels.setdefault(name, {"name": name})
                if name not in issue["labels"]:
                    issue["labels"].append(name)
            return _json([self.labels[name] for name in issue["labels"]])
        if match := re.fullmatch(r"/issues/(\d+)/comments", local):
            number = int(match[1])
            self._issue("POST", path, number)
            posted = {"body": payload.get("body"), "user": {"login": self.login}}
            comment = self.add_comment(number, posted)
            return _json(comment, status=201)
        found = (
            self._post_assignment(path, local, payload)
            or self._post_status(path, local, payload)
            or self._post_review(path, local, payload)
        )
        if found is None and local == GRAPHQL_PATH:
            found = self._graphql(path, payload)
        if found is None:
            raise _error("POST", path, NOT_FOUND)
        return found

    def _post_assignment(
        self, path: str, local: str, payload: dict[str, object]
    ) -> Response | None:
        if match := re.fullmatch(r"/pulls/(\d+)/requested_reviewers", local):
            if int(match[1]) not in self.pulls:
                raise _error("POST", path, NOT_FOUND)
            pull = self.pulls[int(match[1])]
            assign(pull.setdefault("requested_reviewers", []), payload.get("reviewers"))
            return _json(pull, status=201)
        if match := re.fullmatch(r"/issues/(\d+)/assignees", local):
            issue = self._issue("POST", path, int(match[1]))
            assign(issue.setdefault("assignees", []), payload.get("assignees"))
            return _json(self._issue_payload(issue), status=201)
        return None

    def _post_review(self, path: str, local: str, payload: dict[str, object]) -> Response | None:
        if not (match := re.fullmatch(r"/pulls/(\d+)/reviews", local)):
            return None
        if int(match[1]) not in self.pulls:
            raise _error("POST", path, NOT_FOUND)
        held = self.reviews.setdefault(int(match[1]), [])
        review = _factory_github_pulls.submitted_review(payload, self.login, len(held) + 1)
        if review is None:
            raise _error("POST", path, VALIDATION_FAILED)
        held.append(review)
        return _json(review)

    def _post_status(self, path: str, local: str, payload: dict[str, object]) -> Response | None:
        if not (match := re.fullmatch(r"/statuses/(\w+)", local)):
            return None
        if payload.get("state") not in ("error", "failure", "pending", "success"):
            raise _error("POST", path, VALIDATION_FAILED)
        self.statuses.setdefault(match[1], []).append(dict(payload))
        return _json(dict(payload), status=201)

    def _graphql(self, path: str, payload: dict[str, object]) -> Response:
        query = str(payload.get("query", ""))
        name = next((name for name in AUTO_MERGE_MUTATIONS if f"{name}(" in query), None)
        if name is None:
            raise _error("POST", path, NOT_FOUND)
        if self.graphql_body is not None:
            return Response(status=200, body=self.graphql_body)
        variables = payload.get("variables")
        node_id = variables.get("pullRequestId") if isinstance(variables, dict) else None
        pull = next((p for p in self.pulls.values() if p.get("node_id") == node_id), None)
        if pull is None:
            # GitHub answers an unresolved node with HTTP 200 and an errors list.
            message = f"Could not resolve to a node with the global id of '{node_id}'"
            return _json({"data": None, "errors": [{"type": "NOT_FOUND", "message": message}]})
        self.mutations.append({"name": name, "variables": variables})
        pull["auto_merge"] = _factory_github_pulls.auto_merge(name, variables, self.login)
        return _json({"data": {name: {"clientMutationId": None}}})

    def patch(self, path: str, payload: dict[str, object] | None = None) -> Response:
        self._record("PATCH", path)
        local = self._local("PATCH", path)
        if match := re.fullmatch(r"/issues/comments/(\d+)", local):
            for comment in (c for listed in self.comments.values() for c in listed):
                if comment["id"] == int(match[1]):
                    comment.update(payload or {})
                    return _json(comment)
        raise _error("PATCH", path, NOT_FOUND)

    def delete(self, path: str, payload: dict[str, object] | None = None) -> Response:
        self._record("DELETE", path)
        local = self._local("DELETE", path)
        if match := re.fullmatch(r"/issues/(\d+)/labels/(.+)", local):
            issue = self._issue("DELETE", path, int(match[1]))
            name = unquote(match[2])
            if name not in issue["labels"]:
                raise _error("DELETE", path, NOT_FOUND)
            issue["labels"].remove(name)
            return _json([])
        if match := re.fullmatch(r"/git/refs/heads/(.+)", local):
            if self.refs.pop(match[1], None) is None:
                raise _error("DELETE", path, (422, "Reference does not exist"))
            return Response(status=204)
        raise _error("DELETE", path, NOT_FOUND)

    # --- State helpers --------------------------------------------------------

    def add_issue(self, number: int, labels: tuple[str, ...] = ()) -> None:
        for name in labels:
            self.labels.setdefault(name, {"name": name})
        self.issues[number] = {"number": number, "state": "open", "labels": list(labels)}

    def add_comment(self, number: int, comment: dict) -> dict:
        """Hold ``comment`` on issue ``number`` under an id no held comment has, as GitHub does."""
        held = [c.get("id", 0) for listed in self.comments.values() for c in listed]
        added = {**comment, "id": max(held, default=0) + 1}
        self.comments.setdefault(number, []).append(added)
        return added

    def writes(self) -> list[str]:
        """The ``"METHOD path"`` of every request that is not a GET, in order."""
        return [request for request in self.requests if not request.startswith("GET ")]

    def _record(self, method: str, path: str) -> None:
        self.requests.append(f"{method} {path}")
        if f"{method} {path}" in self.failures:
            raise self.failures[f"{method} {path}"]

    def _local(self, method: str, path: str) -> str:
        prefix = f"/repos/{self.repo}"
        if path == prefix or path.startswith(prefix + "/"):
            return path[len(prefix) :]
        if path.startswith("/repos/"):
            raise _error(method, path, NOT_FOUND)
        return path

    def _issue(self, method: str, path: str, number: int) -> dict:
        if number not in self.issues:
            raise _error(method, path, NOT_FOUND)
        return self.issues[number]

    def _issue_payload(self, issue: dict) -> dict:
        payload = {**issue, "labels": [{"name": name} for name in issue["labels"]]}
        if issue["number"] in self.pulls:
            # GitHub lists a pull request among the issues, marked as one.
            payload["pull_request"] = {}
        return payload

    def _pull(self, method: str, path: str, number: int) -> dict:
        if number not in self.pulls:
            raise _error(method, path, NOT_FOUND)
        reads = self.pull_reads.get(number, [{}])
        read = reads.pop(0) if len(reads) > 1 else reads[0]
        return _factory_github_pulls.payload(self.pulls[number], read, self.issues.get(number))

    def _runs(self, workflow: str, params: dict[str, object]) -> list[dict]:
        return _factory_github_actions.filter_runs(self.runs.get(workflow, []), params)

    @staticmethod
    def _page(items: list[dict], params: dict[str, object]) -> list[dict]:
        per_page = int(str(params.get("per_page", 30)))  # GitHub's default page size
        page = int(str(params.get("page", 1)))
        return items[(page - 1) * per_page : page * per_page]

    def _listing(self, items_key: str, items: list[dict], params: dict[str, object]) -> Response:
        total_count = self.total_counts.get(items_key, len(items))
        return _json({"total_count": total_count, items_key: self._page(items, params)})

    def _array(self, items: list[dict], params: dict[str, object]) -> Response:
        return _json(self._page(items, params))
