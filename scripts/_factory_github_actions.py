"""Workflow run listings of ``factory_github_fake``, filtered as GitHub filters them.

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
