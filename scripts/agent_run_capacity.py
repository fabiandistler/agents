"""How many runs of an agent workflow are working ahead of this one.

The agent-run workflows (the implementer and Rework callers) allow a fixed number of
runs to work at a time. Each asks the Actions API, from inside its own run,
how many other runs of the same workflow are working and come earlier.

A workflow names its *working jobs*. The first one is the job that asks; its
start orders the runs. A run is working while its first job is in progress, or
after it, while a later working job has not completed. Every status but
`completed` counts (queued, waiting, pending): the run has decided to work, so a
job held back by its concurrency group keeps the capacity until it ends. A job
the workflow's ``if`` skipped is completed.

The jobs API names a job of a called workflow `<caller job> / <called job>`
(python/cpython run 43566160543 lists `Docs / Doctest`, read 2026-11-14), so a
working job matches by its plain or its composed name.

Standard library only. Errors name the API call, never run or job payloads.
"""

from __future__ import annotations

from datetime import datetime

from pr_github_client import PER_PAGE, FetchError, ReadClient, get_json

CALLED_JOB_SEPARATOR = " / "

# How many implementer runs may work at a time, per repository; the claim asks
# how many work ahead of it, the queue whether any works.
MAX_WORKING_RUNS = 1


def _all_pages(
    client: ReadClient, path: str, items_key: str, params: dict[str, object] | None = None
) -> list:
    """Every item under ``items_key`` of an Actions listing, read page by page.

    An Actions listing wraps one page in ``{"total_count": n, items_key: [...]}``,
    so ``pr_github_client.paginate``, which reads top-level arrays, cannot read it.
    Reading stops once ``total_count`` items are held or a page comes back short
    or empty. ``total_count`` may exceed the items the listing returns (the
    status-filtered runs listing did, issue #905), and a short page is the
    listing's own end, so neither case is an error.
    """
    items: list = []
    page = 1
    while True:
        listing = get_json(
            client, path, params={**(params or {}), "per_page": PER_PAGE, "page": page}
        )
        page_items = listing.get(items_key) if isinstance(listing, dict) else None
        total_count = listing.get("total_count") if isinstance(listing, dict) else None
        if not isinstance(page_items, list) or type(total_count) is not int:
            raise FetchError(f"GitHub API returned an unexpected payload for {path}")
        items.extend(page_items)
        if len(page_items) < PER_PAGE or len(items) >= total_count:
            return items
        page += 1


def _job_statuses(client: ReadClient, path: str, jobs: tuple[str, ...]) -> dict[str, dict]:
    """The listed jobs of one run attempt that are working jobs, by name."""
    found: dict[str, dict] = {}
    for job in _all_pages(client, path, "jobs"):
        try:
            name = job["name"]
            status = job["status"]
        except (KeyError, TypeError) as error:
            raise FetchError(f"GitHub API returned a malformed job for {path}") from error
        working = next((wanted for wanted in jobs if is_job(name, wanted)), None)
        if working is not None and isinstance(status, str):
            found[working] = job
    return found


def is_job(listed_name: object, job: str) -> bool:
    """Whether the jobs API's ``listed_name`` is ``job``, plain or inside a called workflow."""
    return isinstance(listed_name, str) and (
        listed_name == job or listed_name.endswith(f"{CALLED_JOB_SEPARATOR}{job}")
    )


def _work_start(
    client: ReadClient, repo: str, run_id: int, jobs: tuple[str, ...]
) -> datetime | None:
    """When the run's latest attempt started working, or None while it is not working.

    The job's status tells a working run from one whose job the workflow's `if`
    skipped, or one still queued.
    """
    path = f"/repos/{repo}/actions/runs/{run_id}/jobs"
    listed = _job_statuses(client, path, jobs)
    first = listed.get(jobs[0])
    if first is None:
        return None
    later_working = any(
        listed[name]["status"] != "completed" for name in jobs[1:] if name in listed
    )
    if first["status"] != "in_progress" and not (first["status"] == "completed" and later_working):
        return None
    try:
        started_at = datetime.fromisoformat(first["started_at"])
    except (KeyError, TypeError, ValueError) as error:
        raise FetchError(f"GitHub API returned a malformed job for {path}") from error
    if started_at.tzinfo is None:
        raise FetchError(f"GitHub API returned a malformed job for {path}")
    return started_at


def runs_working_ahead(
    client: ReadClient, repo: str, run_id: int, workflow: str, jobs: tuple[str, ...]
) -> int:
    """How many other working runs of ``workflow`` come before run ``run_id``.

    Runs are ordered by (start of the first working job, run id), and only
    earlier runs count, so of two simultaneous starts exactly one sees the
    other and stops. The job start comes first because a re-run keeps its old
    run id: ordering by id alone would let a re-run ignore every newer run
    already working.
    """
    own_start = _work_start(client, repo, run_id, jobs)
    if own_start is None:
        raise FetchError(f"GitHub API lists no working {jobs[0]} job for this run")
    return sum(
        1
        for other_id, other_start in working_runs(client, repo, workflow, jobs, skip=run_id).items()
        if (other_start, other_id) < (own_start, run_id)
    )


def working_runs(
    client: ReadClient, repo: str, workflow: str, jobs: tuple[str, ...], skip: int | None = None
) -> dict[int, datetime]:
    """Every working run of ``workflow`` but run ``skip``, by run id, with its work start."""
    runs_path = f"/repos/{repo}/actions/workflows/{workflow}/runs"
    working: dict[int, datetime] = {}
    for run in _all_pages(client, runs_path, "workflow_runs", {"status": "in_progress"}):
        run_id = run.get("id") if isinstance(run, dict) else None
        if not isinstance(run_id, int):
            raise FetchError(f"GitHub API returned a malformed run for {runs_path}")
        if run_id == skip:
            continue
        start = _work_start(client, repo, run_id, jobs)
        if start is not None:
            working[run_id] = start
    return working
