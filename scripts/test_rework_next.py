"""A Rework run that leaves its pull request unfixed puts it on the maintainer's list."""

from __future__ import annotations

import json

import pytest
import rework_gate
from factory_github_fake import FakeGitHub
from pr_github_client import FetchError
from rework_testkit import (
    HEAD,
    OTHER_HEAD,
    OWN_RUN,
    PR,
    REPO,
    github,
    marker,
    pull,
    rest_comment,
)

LABEL = f"POST /repos/{REPO}/issues/{PR}/labels"


def run_next(
    fake: FakeGitHub, monkeypatch, capsys, *options: str, code: int = rework_gate.EXIT_OK
) -> dict:
    """The next job of a run that reworked PR; what it printed."""
    monkeypatch.setattr(rework_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setenv("GITHUB_RUN_ID", str(OWN_RUN))
    argv = ["next", "--repo", REPO, "--pr", str(PR), "--ref", "main", *options]
    assert rework_gate.main(argv) == code
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize(
    ("rounds", "state", "unfixed"),
    [
        ([HEAD], {}, True),  # the run failed, or declined every finding
        ([OTHER_HEAD, HEAD], {}, True),
        ([OTHER_HEAD], {}, False),  # it pushed
        ([HEAD], {"state": "closed"}, False),
        ([HEAD], {"draft": True}, False),
        ([], {}, False),
    ],
    ids=["no push", "no push in round 2", "after a push", "closed", "draft", "no round"],
)
def test_a_round_without_a_push_asks_for_a_person(monkeypatch, capsys, rounds, state, unfixed):
    markers = [rest_comment(marker(number, head)) for number, head in enumerate(rounds, start=1)]
    fake = github({**pull(), **state}, markers)

    assert run_next(fake, monkeypatch, capsys)["needs_review"] is unfixed
    assert fake.writes() == [], "a run without --write only plans"
    assert run_next(fake, monkeypatch, capsys, "--write")["needs_review"] is unfixed
    assert fake.writes() == ([LABEL] if unfixed else [])
    assert ("needs-review" in fake.issues[PR]["labels"]) is unfixed


def test_a_label_that_fails_does_not_hold_up_the_queue(monkeypatch, capsys):
    fake = github(pull(), [rest_comment(marker(1, HEAD))])
    fake.failures[LABEL] = FetchError("boom", status=502)
    started: list[int] = []
    monkeypatch.setattr(
        rework_gate, "start_next", lambda client, repo, run, ref, write: started.append(run) or {}
    )

    run_next(fake, monkeypatch, capsys, "--write", code=rework_gate.EXIT_FAILED)

    assert started == [OWN_RUN]
