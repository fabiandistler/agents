"""The factory gates' GitHub interface: Actions reads and every write.

Each function takes a client (``GitHubClient`` in production,
``factory_github_fake.FakeGitHub`` in tests) and raises ``FetchError`` as the
client does.

The paging rule of an Actions listing lives here once, in
``actions_pages``: GitHub wraps each page in
``{"total_count": n, <items_key>: [...]}``, so ``pr_github_client.paginate``,
which reads top-level arrays, cannot read it. Reading stops once
``total_count`` items are held or a page comes back short or empty.
``total_count`` may exceed the items the listing returns (the status-filtered
runs listing did, issue #905), and a short page is the listing's own end, so
neither case is an error. The pages are read lazily: a caller that reads one
page by design takes the first and says why.

Standard library only. Errors name the API call, never payload text.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from pr_github_client import (
    PER_PAGE,
    FetchError,
    Operation,
    ReadClient,
    WriteClient,
    get_json,
    paginate,
    send_operation,
)

__all__ = [
    "UNKNOWN",
    "Dispatcher",
    "RunFailure",
    "actions_pages",
    "create_label",
    "create_label_operation",
    "default_branch",
    "dispatch_workflow",
    "first_failure",
    "run_failure",
    "run_jobs",
    "send_operation",
    "uploaded_artifact",
    "workflow_run_count",
    "workflow_run_pages",
    "workflow_runs",
]


def actions_pages(
    client: ReadClient, path: str, items_key: str, params: dict[str, object] | None = None
) -> Iterator[list[dict]]:
    """The pages of an Actions listing, each the JSON objects under ``items_key``."""
    held = 0
    page = 1
    while True:
        listing = get_json(
            client, path, params={**(params or {}), "per_page": PER_PAGE, "page": page}
        )
        items = listing.get(items_key) if isinstance(listing, dict) else None
        total_count = listing.get("total_count") if isinstance(listing, dict) else None
        if not isinstance(items, list) or type(total_count) is not int:
            raise FetchError(f"GitHub API returned an unexpected payload for {path}")
        if not all(isinstance(item, dict) for item in items):
            raise FetchError(f"GitHub API returned a malformed item for {path}")
        yield items
        held += len(items)
        if len(items) < PER_PAGE or held >= total_count:
            return
        page += 1


def _runs_path(repo: str, workflow: str) -> str:
    return f"/repos/{repo}/actions/workflows/{workflow}/runs"


def workflow_run_pages(
    client: ReadClient, repo: str, workflow: str, params: dict[str, object] | None = None
) -> Iterator[list[dict]]:
    """The runs of ``workflow``, newest first, page by page."""
    return actions_pages(client, _runs_path(repo, workflow), "workflow_runs", params)


def workflow_runs(
    client: ReadClient, repo: str, workflow: str, params: dict[str, object] | None = None
) -> Iterator[dict]:
    """Every run of ``workflow``, newest first; the next page is read only when needed."""
    for page in workflow_run_pages(client, repo, workflow, params):
        yield from page


def workflow_run_count(
    client: ReadClient, repo: str, workflow: str, params: dict[str, object] | None = None
) -> int:
    """How many runs of ``workflow`` match ``params``, from the listing's ``total_count``."""
    payload = get_json(client, _runs_path(repo, workflow), params={**(params or {}), "per_page": 1})
    count = payload.get("total_count") if isinstance(payload, dict) else None
    if type(count) is not int:
        raise FetchError(f"GitHub API returned an unexpected payload for {workflow} runs")
    return count


def _jobs_path(repo: str, run_id: int, attempt: int | None) -> str:
    if attempt is None:
        return f"/repos/{repo}/actions/runs/{run_id}/jobs"
    return f"/repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs"


def run_jobs(client: ReadClient, repo: str, run_id: int) -> list[dict]:
    """Every job of the latest attempt of run ``run_id``."""
    return [
        job
        for page in actions_pages(client, _jobs_path(repo, run_id, None), "jobs")
        for job in page
    ]


UNKNOWN = "(unknown)"


def first_failure(jobs: list[dict]) -> dict:
    """The first failed job and its first failed step, by name, and the job id."""
    failed = [job for job in jobs if job.get("conclusion") in ("failure", "timed_out")]
    if not failed:
        failed = [job for job in jobs if job.get("conclusion") not in ("success", "skipped")]
    if not failed:
        return {"job": UNKNOWN, "step": UNKNOWN, "job_id": None}
    job = failed[0]
    steps = job.get("steps") or []
    step = next((s for s in steps if s.get("conclusion") == "failure"), None)
    if step is None:
        step = next((s for s in steps if s.get("conclusion") in ("cancelled", "timed_out")), None)
    return {
        "job": str(job.get("name") or UNKNOWN),
        "step": str((step or {}).get("name") or UNKNOWN),
        "job_id": job.get("id"),
    }


@dataclass(frozen=True)
class RunFailure:
    """A failed run attempt: its jobs, its first failed job (``job_id`` None for none)
    and that job's annotations."""

    jobs: list[dict]
    job: str
    step: str
    job_id: object
    annotations: list[dict]


def run_failure(client: ReadClient, repo: str, run_id: int, attempt: int) -> RunFailure | None:
    """The first failed job of one run attempt, or None when the listing has no job list.

    One page of PER_PAGE (100) jobs: the watched workflows have at most four
    jobs and no matrix. A watched workflow past 100 jobs needs the pages here.
    """
    path = _jobs_path(repo, run_id, attempt)
    listing = get_json(client, path, params={"per_page": PER_PAGE})
    jobs = listing.get("jobs") if isinstance(listing, dict) else None
    if not isinstance(jobs, list):
        return None
    jobs = [job for job in jobs if isinstance(job, dict)]
    failure = first_failure(jobs)
    annotations: list[dict] = []
    if failure["job_id"] is not None:
        annotations = paginate(client, f"/repos/{repo}/check-runs/{failure['job_id']}/annotations")
    return RunFailure(jobs, failure["job"], failure["step"], failure["job_id"], annotations)


def uploaded_artifact(client: ReadClient, repo: str, run_id: int, name: str) -> bool:
    """Whether run ``run_id`` still holds an unexpired artifact called ``name``."""
    path = f"/repos/{repo}/actions/runs/{run_id}/artifacts"
    listing = get_json(client, path, params={"name": name})
    artifacts = listing.get("artifacts") if isinstance(listing, dict) else None
    if not isinstance(artifacts, list):
        raise FetchError(f"GitHub API returned an unexpected payload for {path}")
    return any(
        isinstance(artifact, dict)
        and artifact.get("name") == name
        and artifact.get("expired") is False
        for artifact in artifacts
    )


def default_branch(client: ReadClient, repo: str) -> str:
    """The repository's default branch; a missing or empty one is an API error."""
    path = f"/repos/{repo}"
    repository = get_json(client, path)
    branch = repository.get("default_branch") if isinstance(repository, dict) else None
    if not isinstance(branch, str) or not branch:
        raise FetchError(f"GitHub API returned a malformed repository for {path}")
    return branch


class Dispatcher(Protocol):
    """The one call a dispatch makes; ``GitHubClient`` and test fakes implement it."""

    def post(self, path: str, payload: dict[str, object] | None = None) -> object: ...


def dispatch_workflow(
    client: Dispatcher, repo: str, workflow: str, ref: str, inputs: dict[str, str]
) -> None:
    """Start ``workflow`` on ``ref`` by `workflow_dispatch`."""
    client.post(
        f"/repos/{repo}/actions/workflows/{workflow}/dispatches", {"ref": ref, "inputs": inputs}
    )


def create_label_operation(repo: str, name: str, color: str, description: str) -> Operation:
    """The write that creates label ``name``; one that already exists counts as done."""
    return Operation(
        kind="set_labels",
        method="POST",
        path=f"/repos/{repo}/labels",
        payload={"name": name, "color": color, "description": description},
        tolerate="already_exists",
    )


def create_label(client: WriteClient, repo: str, name: str, color: str, description: str) -> None:
    """Create label ``name`` unless it exists."""
    send_operation(client, create_label_operation(repo, name, color, description))
