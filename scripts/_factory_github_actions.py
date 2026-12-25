"""Run, artifact and activity listings of ``factory_github_fake``, filtered as GitHub does it.

Split from ``factory_github_fake.py`` to keep that file under the 5000-token
file budget that ``.pre-commit-config.yaml`` enforces; only the fake imports
this module.
"""

from __future__ import annotations


def filter_runs(listed: list[dict], params: dict[str, object]) -> list[dict]:
    """The runs of one workflow that match the listing's query ``params``."""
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


def filter_artifacts(listed: list[dict], params: dict[str, object]) -> list[dict]:
    """The artifacts of one run that match the listing's query ``params``."""
    return [
        artifact
        for artifact in listed
        if "name" not in params or artifact["name"] == params["name"]
    ]


def filter_activity(listed: list[dict], params: dict[str, object]) -> list[dict]:
    """The repository activity on the ``ref`` in ``params``, named with or without its prefix."""
    return [
        activity
        for activity in listed
        if params.get("ref")
        in (None, activity.get("ref"), activity.get("ref", "")[len("refs/heads/") :])
    ]


def one_page(items: list[dict], params: dict[str, object]) -> list[dict]:
    """The page of a listing that ``params`` asks for."""
    per_page = int(str(params.get("per_page", 30)))  # GitHub's default page size
    page = int(str(params.get("page", 1)))
    return items[(page - 1) * per_page : page * per_page]
