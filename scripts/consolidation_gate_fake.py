"""Test doubles for the Consolidation gate's tests: a checkout and a routed client.

Built on the Retro gate's routed client (`retro_gate_fake.RoutedClient`): GET
by exact path, POSTs recorded in order, `events` holding both.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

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
    "iso",
    "write_tree",
]

# A Wednesday: its ISO week starts on Monday 2026-12-07.
TODAY = date(2026, 12, 9)
WEEK_START = "2026-12-07"
RUNS_PATH = f"/repos/{REPO}/actions/workflows/consolidation.yml/runs"
DEFAULT_LABELS = ("ready-for-agent", "review:pass", "retro:done")


def write_tree(root: Path, files: dict[str, str]) -> Path:
    """Write ``files`` (path to text) below ``root`` and return it."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@dataclass
class FakeRepo:
    """One repository's GitHub state for a gate run; ``client()`` routes it.

    Every closed pull request gets its label events, changed files and
    comments, empty unless given here by number, and a ``closed_at`` (its
    merge time, else the floor) unless it has one.
    """

    runs_this_week: int = 0
    open_pulls: list[dict] = field(default_factory=list)
    closed_pulls: list[dict] = field(default_factory=lambda: [api_pull(1, merged_at=after(1))])
    labels: tuple[str, ...] = DEFAULT_LABELS
    label_events: dict[int, list[tuple[str, datetime]]] = field(default_factory=dict)
    pull_files: dict[int, list[str]] = field(default_factory=dict)
    comments: dict[int, list[dict]] = field(default_factory=dict)
    floor: datetime | None = FLOOR
    extra: dict[str, object] = field(default_factory=dict)

    def client(self) -> RoutedClient:
        routes: dict[str, object] = {
            RUNS_PATH: {"total_count": self.runs_this_week, "workflow_runs": []},
            f"/repos/{REPO}/pulls?state=open": self.open_pulls,
            f"/repos/{REPO}/pulls?state=closed": [
                {"closed_at": pull["merged_at"] or iso(FLOOR), **pull} for pull in self.closed_pulls
            ],
            f"/repos/{REPO}/labels": [{"name": name} for name in self.labels],
            # Issues updated since the watermark, for triage overrides; none by default.
            f"/repos/{REPO}/issues": [],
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
        routes.update(self.extra)
        return RoutedClient(routes, floor=self.floor)
