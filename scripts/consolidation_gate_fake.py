"""Test doubles for the Consolidation gate's tests: a checkout and a routed client.

Built on the Retro gate's routed client (`retro_gate_fake.RoutedClient`): GET
by exact path, POSTs recorded in order, `events` holding both.
"""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from pr_github_client import Response
from pr_github_fake import json_response
from retro_gate_fake import FLOOR, REPO, Branch, RoutedClient, after, api_pull, comment, iso

__all__ = [
    "FLOOR",
    "REPO",
    "TODAY",
    "Branch",
    "FakeRepo",
    "after",
    "api_pull",
    "comment",
    "commit",
    "iso",
    "write_tree",
]

# A Wednesday: its ISO week starts on Monday 2026-12-07.
TODAY = date(2026, 12, 9)
WEEK_START = "2026-12-07"
RUNS_PATH = f"/repos/{REPO}/actions/workflows/consolidation.yml/runs"
RUN_ID = 7000
DEFAULT_LABELS = ("ready-for-agent", "review:pass", "retro:done")


def commit(message: str, login: str | None = "fabiandistler", parents: int = 1) -> dict:
    """A pull request commit as GitHub lists it; ``login`` None for an unlinked author."""
    sha = hashlib.sha1(f"{message}\0{login}".encode(), usedforsecurity=False).hexdigest()
    return {
        "sha": sha,
        "html_url": f"https://github.com/{REPO}/commit/{sha}",
        "author": None if login is None else {"login": login},
        "commit": {"message": message, "author": {"date": iso(after(1))}},
        "parents": [{"sha": f"{n:040x}"} for n in range(parents)],
    }


def write_tree(root: Path, files: dict[str, str]) -> Path:
    """Write ``files`` (path to text) below ``root``, a git repository without commits.

    Git reads the vendored marks (`git check-attr`); without a commit the
    checkout has no history, so every missing path a text names is dead.
    """
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".git").exists():
        subprocess.run(["git", "init", "--quiet", str(root)], check=True)  # noqa: S603, S607
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class GateClient(RoutedClient):
    """The routed client, with DELETEs recorded in ``deletes`` and ``events``."""

    def __init__(self, routes: dict[str, object], floor: datetime | None = FLOOR) -> None:
        super().__init__(routes, floor=floor)
        self.deletes: list[str] = []

    def delete(self, path: str, payload: dict[str, object] | None = None) -> Response:
        self.deletes.append(path)
        self.events.append(f"DELETE {path}")
        return json_response({}, status=204)


@dataclass
class FakeRepo:
    """One repository's GitHub state for a gate run; ``client()`` routes it.

    Every closed pull request gets its label events, changed files, comments
    and commits, empty unless given here by number, and a ``closed_at`` (its
    merge time, else the floor) unless it has one.
    """

    # The week's successful caller runs, oldest first, by the conclusion of
    # each run's model job; None for a run that lists no model job.
    runs_this_week: tuple[str | None, ...] = ()
    open_pulls: list[dict] = field(default_factory=list)
    closed_pulls: list[dict] = field(default_factory=lambda: [api_pull(1, merged_at=after(1))])
    labels: tuple[str, ...] = DEFAULT_LABELS
    label_events: dict[int, list[tuple[str, datetime]]] = field(default_factory=dict)
    pull_files: dict[int, list[str]] = field(default_factory=dict)
    comments: dict[int, list[dict]] = field(default_factory=dict)
    commits: dict[int, list[dict]] = field(default_factory=dict)
    floor: datetime | None = FLOOR
    extra: dict[str, object] = field(default_factory=dict)

    def client(self) -> GateClient:
        routes: dict[str, object] = {
            RUNS_PATH: {
                "total_count": len(self.runs_this_week),
                "workflow_runs": [
                    {"id": RUN_ID + n, "conclusion": "success"}
                    for n in range(len(self.runs_this_week))
                ],
            },
            f"/repos/{REPO}/pulls?state=open": self.open_pulls,
            f"/repos/{REPO}/pulls?state=closed": [
                {"closed_at": pull["merged_at"] or iso(FLOOR), **pull} for pull in self.closed_pulls
            ],
            f"/repos/{REPO}/labels": [{"name": name} for name in self.labels],
            # Issues updated since the watermark, for triage overrides; none by default.
            f"/repos/{REPO}/issues": [],
        }
        for n, model_job in enumerate(self.runs_this_week):
            jobs = [{"name": "consolidation / gate", "conclusion": "success"}]
            if model_job is not None:
                jobs.append({"name": "consolidation / consolidation", "conclusion": model_job})
            routes[f"/repos/{REPO}/actions/runs/{RUN_ID + n}/jobs"] = {
                "total_count": len(jobs),
                "jobs": jobs,
            }
        for pull in self.closed_pulls:
            number = pull["number"]
            routes[f"/repos/{REPO}/issues/{number}/events"] = [
                {"event": "labeled", "label": {"name": name}, "created_at": iso(at)}
                for name, at in self.label_events.get(number, [])
            ]
            routes[f"/repos/{REPO}/pulls/{number}/files"] = [
                {"filename": name} for name in self.pull_files.get(number, [])
            ]
            routes[f"/repos/{REPO}/issues/{number}/comments"] = self.comments.get(number, [])
            routes[f"/repos/{REPO}/pulls/{number}/commits"] = self.commits.get(number, [])
        routes.update(self.extra)
        return GateClient(routes, floor=self.floor)
