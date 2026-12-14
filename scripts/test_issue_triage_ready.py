"""Tests for the triage's own ready-for-agent label under the daily cap (ADR-0039)."""

from __future__ import annotations

import itertools
import json
from datetime import datetime, timedelta, timezone

import issue_triage
import pr_cli
import pytest
from pr_github_client import FetchError, Response
from test_issue_triage import (
    ISSUE_PATH,
    REPO,
    FakeClient,
    api_issue,
    triaged,
    write_inputs,
)

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
EVENTS_PATH = f"/repos/{REPO}/issues/events"
QUEUE_DISPATCH = f"/repos/{REPO}/actions/workflows/implementer-queue.yml/dispatches"
EVENT_IDS = itertools.count(1)
AGENT_ANSWER = json.dumps(
    {
        "category": "enhancement",
        "state": "ready-for-agent",
        "summary": "Clear and testable.",
        "brief": "## Agent Brief\n\n**Summary:** do it",
    }
)


def repo_event(
    hours_ago: float,
    label: str = "ready-for-agent",
    login: str = "github-actions[bot]",
    event: str = "labeled",
) -> dict:
    at = (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "id": next(EVENT_IDS),
        "event": event,
        "label": {"name": label},
        "actor": {"login": login},
        "created_at": at,
    }


class RepoClient(FakeClient):
    """Adds the repository, its issue events and the workflow dispatch."""

    def __init__(self, issue: dict, repo_events: list[dict], fail_dispatch: bool = False):
        super().__init__(issue)
        self.repo_events = repo_events
        self.fail_repo_events = False
        self.fail_dispatch = fail_dispatch
        self.event_pages: list[int] = []

    def get(self, path, params=None, accept=None):
        if path == EVENTS_PATH:
            if self.fail_repo_events:
                raise FetchError(f"GitHub API returned 502 for {path}", status=502)
            page = (params or {}).get("page", 1)
            self.event_pages.append(page)
            size = (params or {}).get("per_page", 100)
            items = self.repo_events[(page - 1) * size : page * size]
            return Response(200, json.dumps(items).encode())
        if path == f"/repos/{REPO}":
            return Response(200, json.dumps({"default_branch": "main"}).encode())
        return super().get(path, params, accept)

    def post(self, path, payload=None):
        if path == QUEUE_DISPATCH and self.fail_dispatch:
            raise FetchError(f"GitHub API returned 403 for {path}", status=403)
        return super().post(path, payload)


def publish_agent(tmp_path, monkeypatch, client: RepoClient, cap: str | None = "3") -> dict:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    if cap is None:
        monkeypatch.delenv("TRIAGE_READY_FOR_AGENT_DAILY_CAP", raising=False)
    else:
        monkeypatch.setenv("TRIAGE_READY_FOR_AGENT_DAILY_CAP", cap)
    context, result = triaged(client, tmp_path, AGENT_ANSWER)
    argv = write_inputs(tmp_path, context, result)
    parsed = issue_triage._parse([*argv, "--write"])
    assert parsed is not None
    options = parsed[1]
    return issue_triage.publish(options, client, now=NOW)


def writes(client: FakeClient) -> list[tuple[str, str]]:
    return [(method, path) for method, path, _ in client.writes]


def test_without_the_cap_ready_for_agent_stays_a_recommendation(tmp_path, monkeypatch):
    client = RepoClient(api_issue(), [])
    for cap in (None, "0", "lots"):
        client.writes.clear()
        published = publish_agent(tmp_path, monkeypatch, client, cap)
        assert published["ready_for_agent"] == "off"
        assert writes(client) == [("POST", f"{ISSUE_PATH}/comments")]
    assert client.event_pages == []


def test_below_the_cap_the_bot_sets_ready_for_agent_and_starts_the_queue(tmp_path, monkeypatch):
    others = [repo_event(1, label="needs-info"), repo_event(2, login="fabiandistler")]
    client = RepoClient(api_issue(), [repo_event(0.5), *others, repo_event(23), repo_event(25)])
    published = publish_agent(tmp_path, monkeypatch, client)
    assert (published["ready_for_agent"], published["queue_dispatch"]) == ("set", "started")
    assert writes(client) == [
        ("POST", f"{ISSUE_PATH}/comments"),
        ("DELETE", f"{ISSUE_PATH}/labels/needs-triage"),
        ("POST", f"{ISSUE_PATH}/labels"),
        ("POST", QUEUE_DISPATCH),
    ]
    assert "(3 of the daily cap of 3)" in client.writes[0][2]["body"]
    assert client.writes[2][2] == {"labels": ["ready-for-agent"]}
    assert client.writes[3][2] == {"ref": "main", "inputs": {"dry_run": "false"}}


def test_at_the_cap_the_issue_keeps_needs_triage_and_the_comment_says_so(tmp_path, monkeypatch):
    client = RepoClient(api_issue(), [repo_event(1), repo_event(5), repo_event(20)])
    published = publish_agent(tmp_path, monkeypatch, client)
    assert (published["ready_for_agent"], published["queue_dispatch"]) == ("capped", None)
    assert writes(client) == [("POST", f"{ISSUE_PATH}/comments")]
    assert "daily cap of 3 `ready-for-agent` labels is reached" in client.writes[0][2]["body"]


@pytest.mark.parametrize("failure", ["fetch", "order"])
def test_a_failed_count_fails_closed(tmp_path, monkeypatch, capsys, failure: str):
    client = RepoClient(api_issue(), [repo_event(5), repo_event(1)])
    client.fail_repo_events = failure == "fetch"
    published = publish_agent(tmp_path, monkeypatch, client)
    assert published["ready_for_agent"] == "count-failed"
    assert writes(client) == [("POST", f"{ISSUE_PATH}/comments")]
    assert "could not count" in client.writes[0][2]["body"]
    assert "could not count" in capsys.readouterr().err


def test_the_count_stops_at_the_first_page_past_the_window(tmp_path, monkeypatch):
    recent = [repo_event(1 + index / 100, label="risk:low") for index in range(100)]
    old = [repo_event(30 + index / 100) for index in range(100)]
    client = RepoClient(api_issue(), [*recent, repo_event(10), *old[:99], *old])
    assert publish_agent(tmp_path, monkeypatch, client)["ready_for_agent"] == "set"
    assert client.event_pages == [1, 2]


def test_an_event_repeated_across_pages_is_counted_once(tmp_path, monkeypatch):
    # A new event between the two fetches shifts the list: page 2 repeats page 1's last item.
    recent = [repo_event(1 + index / 100, label="risk:low") for index in range(98)]
    boundary = [repo_event(2), repo_event(3)]
    old = [repo_event(30 + index / 100) for index in range(99)]
    client = RepoClient(api_issue(), [*recent, *boundary, boundary[1], *old])
    assert publish_agent(tmp_path, monkeypatch, client)["ready_for_agent"] == "set"
    assert client.event_pages == [1, 2]


def test_an_issue_without_needs_triage_gets_no_ready_for_agent(tmp_path, monkeypatch):
    client = RepoClient(api_issue(labels=()), [])
    published = publish_agent(tmp_path, monkeypatch, client)
    assert published["ready_for_agent"] == "not-waiting"
    assert writes(client) == [("POST", f"{ISSUE_PATH}/comments"), ("POST", f"{ISSUE_PATH}/labels")]
    assert client.writes[1][2] == {"labels": ["needs-triage"]}


def test_a_failed_queue_dispatch_keeps_the_label_and_the_run_green(tmp_path, monkeypatch, capsys):
    client = RepoClient(api_issue(), [], fail_dispatch=True)
    published = publish_agent(tmp_path, monkeypatch, client)
    assert (published["ready_for_agent"], published["queue_dispatch"]) == ("set", "failed")
    assert ("POST", f"{ISSUE_PATH}/labels") in writes(client)
    assert "hourly run picks the issue up" in capsys.readouterr().err


def test_a_dry_run_plans_the_label_without_writing_or_dispatching(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TRIAGE_READY_FOR_AGENT_DAILY_CAP", "3")
    client = RepoClient(api_issue(), [])
    argv = write_inputs(tmp_path, *triaged(client, tmp_path, AGENT_ANSWER))
    assert issue_triage.main(argv, client=client) == pr_cli.EXIT_OK
    planned = json.loads(capsys.readouterr().out)
    assert (planned["add"], planned["ready_for_agent"]) == (["ready-for-agent"], "set")
    assert client.writes == []
