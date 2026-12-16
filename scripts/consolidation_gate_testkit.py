"""Shared fixtures for the Consolidation gate's tests: a checkout and its GitHub state.

Built on the Retro gate's ``retro_gate_testkit.gate_github``.
"""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from factory_github_fake import FakeGitHub
from factory_handoff import CONSOLIDATION_WORKFLOW, workflow_path
from retro_gate_testkit import (
    FLOOR,
    REPO,
    Branch,
    after,
    api_pull,
    comment,
    gate_github,
    iso,
    label_event,
)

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


@dataclass
class FakeRepo:
    """One repository's GitHub state for a gate run; ``client()`` builds it.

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

    def client(self) -> FakeGitHub:
        closed = [
            {"closed_at": pull["merged_at"] or iso(FLOOR), **pull} for pull in self.closed_pulls
        ]
        fake = gate_github(
            closed,
            self.open_pulls,
            self.comments,
            floor=self.floor,
            workflow=workflow_path(CONSOLIDATION_WORKFLOW),
        )
        # Beside the pull requests' labels: GitHub puts only existing labels on one.
        fake.labels.update({name: {"name": name} for name in self.labels})
        fake.runs[CONSOLIDATION_WORKFLOW] = [
            {"id": RUN_ID + n, "conclusion": "success", "created_at": f"{WEEK_START}T08:00:00Z"}
            for n in range(len(self.runs_this_week))
        ]
        for n, model_job in enumerate(self.runs_this_week):
            jobs = [{"name": "consolidation / gate", "conclusion": "success"}]
            if model_job is not None:
                jobs.append({"name": "consolidation / consolidation", "conclusion": model_job})
            fake.jobs[RUN_ID + n] = jobs
        for number, events in self.label_events.items():
            fake.events[number] = [label_event(name, at) for name, at in events]
        for number, names in self.pull_files.items():
            fake.pull_files[number] = [{"filename": name} for name in names]
        fake.pull_commits.update(self.commits)
        return fake
