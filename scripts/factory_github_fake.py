"""An in-memory GitHub that behaves like production, for ``factory_github`` tests.

``FakeGitHub`` holds one repository's state: refs, issues, labels, comments,
pull requests, workflow runs, jobs, check-run annotations and artifacts. It
serves the REST paths ``factory_github`` calls, writes change the state, and
an error raises ``FetchError`` with the status and the message that
``GitHubClient`` builds from GitHub's error body. A path it does not serve is
a 404, as GitHub answers one. ``failures`` makes one call fail as GitHub can,
for example with a 502, without a state that causes it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

from pr_github_client import FetchError, Response

NOT_FOUND = (404, "Not Found")
VALIDATION_FAILED = (422, "Validation Failed")


def _error(method: str, path: str, status_message: tuple[int, str]) -> FetchError:
    status, message = status_message
    return FetchError(f"GitHub API returned {status} for {method} {path}: {message}", status=status)


def _json(payload: object, status: int = 200) -> Response:
    return Response(status=status, body=json.dumps(payload).encode("utf-8"))


@dataclass
class FakeGitHub:
    """One repository, ``repo``, held in memory; ``dispatches`` records each workflow dispatch.

    ``failures`` maps ``"METHOD path"`` to the ``FetchError`` that call raises;
    ``login`` is the author of every comment a write posts.
    """

    repo: str = "owner/repo"
    default_branch: str | None = "main"
    refs: dict[str, str] = field(default_factory=dict)
    labels: dict[str, dict] = field(default_factory=dict)
    issues: dict[int, dict] = field(default_factory=dict)
    comments: dict[int, list[dict]] = field(default_factory=dict)
    pulls: dict[int, dict] = field(default_factory=dict)
    runs: dict[str, list[dict]] = field(default_factory=dict)
    jobs: dict[int, list[dict]] = field(default_factory=dict)
    annotations: dict[int, list[dict]] = field(default_factory=dict)
    artifacts: dict[int, list[dict]] = field(default_factory=dict)
    dispatches: list[dict] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    failures: dict[str, FetchError] = field(default_factory=dict)
    login: str = "github-actions[bot]"

    # --- The client surface ---------------------------------------------------

    def get(
        self, path: str, params: dict[str, object] | None = None, accept: str | None = None
    ) -> Response:
        self._record("GET", path)
        params = params or {}
        local = self._local("GET", path)
        found = self._get_actions(local, params) or self._get_repository(path, local, params)
        if found is None:
            raise _error("GET", path, NOT_FOUND)
        return found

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
        # GitHub lists open pull requests unless asked for another state.
        state = params.get("state", "open")
        pulls = [pull for pull in self.pulls.values() if state in ("all", pull.get("state"))]
        listings = {"/labels": list(self.labels.values()), "/pulls": pulls}
        if local in listings:
            return self._array(listings[local], params)
        if match := re.fullmatch(r"/issues/(\d+)/comments", local):
            return self._array(self.comments.get(int(match[1]), []), params)
        if match := re.fullmatch(r"/issues/(\d+)", local):
            issue = self._issue("GET", path, int(match[1]))
            return _json({**issue, "labels": [{"name": name} for name in issue["labels"]]})
        if match := re.fullmatch(r"/pulls/(\d+)", local):
            return _json(self._pull("GET", path, int(match[1])))
        if (match := re.fullmatch(r"/git/ref/heads/(.+)", local)) and match[1] in self.refs:
            return _json({"ref": f"refs/heads/{match[1]}", "object": {"sha": self.refs[match[1]]}})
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
            comment = {
                "id": len(self.requests),
                "body": payload.get("body"),
                "user": {"login": self.login},
            }
            self.comments.setdefault(number, []).append(comment)
            return _json(comment, status=201)
        raise _error("POST", path, NOT_FOUND)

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
        raise _error("DELETE", path, NOT_FOUND)

    # --- State helpers --------------------------------------------------------

    def add_issue(self, number: int, labels: tuple[str, ...] = ()) -> None:
        for name in labels:
            self.labels.setdefault(name, {"name": name})
        self.issues[number] = {"number": number, "state": "open", "labels": list(labels)}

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

    def _pull(self, method: str, path: str, number: int) -> dict:
        if number not in self.pulls:
            raise _error(method, path, NOT_FOUND)
        return self.pulls[number]

    def _runs(self, workflow: str, params: dict[str, object]) -> list[dict]:
        listed = self.runs.get(workflow, [])
        for key in ("head_sha", "event"):
            if key in params:
                listed = [run for run in listed if run.get(key) == params[key]]
        if "status" in params:
            wanted = params["status"]
            listed = [run for run in listed if wanted in (run.get("status"), run.get("conclusion"))]
        created = params.get("created")
        if isinstance(created, str) and created.startswith(">="):
            since = created[2:]
            listed = [run for run in listed if str(run.get("created_at", "")) >= since]
        return listed

    @staticmethod
    def _page(items: list[dict], params: dict[str, object]) -> list[dict]:
        per_page = int(str(params.get("per_page", 30)))  # GitHub's default page size
        page = int(str(params.get("page", 1)))
        return items[(page - 1) * per_page : page * per_page]

    def _listing(self, items_key: str, items: list[dict], params: dict[str, object]) -> Response:
        return _json({"total_count": len(items), items_key: self._page(items, params)})

    def _array(self, items: list[dict], params: dict[str, object]) -> Response:
        return _json(self._page(items, params))
