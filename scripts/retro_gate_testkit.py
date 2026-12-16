"""Shared fixtures for the Retro gate's tests: pull requests, comments and their GitHub state."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from factory_github_fake import FakeGitHub
from factory_handoff import REWORK_ROUND, format_marker
from factory_handoff import WORKFLOW_BOT_LOGIN as COMMENT_AUTHOR
from retro_counter import RETRO_DONE, RETRO_WORKFLOW

REPO = "fabiandistler/agents"
FLOOR = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Branch:
    """A pull request's head: a branch of a repository, this one unless a fork."""

    ref: str
    repo: str = REPO

    def payload(self) -> dict:
        return {"ref": self.ref, "repo": {"full_name": self.repo}}


def api_pull(
    number: int,
    *,
    merged_at: datetime | None,
    head: Branch | None = None,
    labels: tuple[str, ...] = (),
    body: str = "Closes #1",
) -> dict:
    """A pull request as GitHub lists it; the head defaults to `agent/issue-<number + 1000>`."""
    return {
        "number": number,
        "merged_at": iso(merged_at) if merged_at else None,
        "head": (head or Branch(f"agent/issue-{number + 1000}")).payload(),
        "labels": [{"name": label} for label in labels],
        "body": body,
        "user": {"login": "claude[bot]"},
    }


def after(hours: int) -> datetime:
    return FLOOR + timedelta(hours=hours)


def comment(body: str, login: str, association: str = "NONE") -> dict:
    return {"body": body, "user": {"login": login}, "author_association": association}


def round_marker(round_: int) -> str:
    return format_marker(REWORK_ROUND, round=round_, head=f"{round_:040x}")


def rework(round_: int, login: str = COMMENT_AUTHOR) -> dict:
    return comment(f"{round_marker(round_)}\nRework round {round_}.", login)


def label_event(name: str, at: datetime, event: str = "labeled") -> dict:
    return {"event": event, "label": {"name": name}, "created_at": iso(at)}


def gate_github(
    pulls: list[dict],
    open_pulls: list[dict] | None = None,
    comments: dict[int, list[dict]] | None = None,
    labelled_at: dict[int, datetime] | None = None,
    floor: datetime | None = FLOOR,
    workflow: str = RETRO_WORKFLOW,
) -> FakeGitHub:
    """GitHub with closed ``pulls`` and ``open_pulls``, and the ``comments`` by number.

    ``labelled_at`` maps a pull request to when it was given `retro:done`.
    ``floor`` is the time of the commit that added ``workflow``; None for none.
    Every pull request is also an issue, as on GitHub, so a label can be put on it.
    """
    fake = FakeGitHub(repo=REPO)
    if floor is not None:
        fake.commits[workflow] = [{"commit": {"committer": {"date": iso(floor)}}}]
    for state, listed in (("closed", pulls), ("open", open_pulls or [])):
        for pull in listed:
            fake.pulls[pull["number"]] = {"state": state, **pull}
            fake.add_issue(pull["number"], tuple(label["name"] for label in pull["labels"]))
            # Its issue has its state, as on GitHub.
            fake.issues[pull["number"]]["state"] = state
    fake.comments.update({number: list(c) for number, c in (comments or {}).items()})
    for number, at in (labelled_at or {}).items():
        fake.events[number] = [label_event(RETRO_DONE, at)]
    return fake


def ten_after_floor(**labels_by_number) -> list[dict]:
    return [
        api_pull(n, merged_at=after(n), labels=labels_by_number.get(f"pr{n}", ()))
        for n in range(1, 11)
    ]
