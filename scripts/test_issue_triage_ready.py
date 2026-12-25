"""Tests for the triage setting ready-for-agent under the caller's daily cap (ADR-0039)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import issue_triage
import issue_triage_ready
import pr_cli
import pytest
from issue_triage_policy import DAILY_CAP_VARIABLE, daily_cap
from pr_github_client import FetchError, Response
from test_issue_triage import (
    ISSUE_PATH,
    REPO,
    TOKEN,
    FakeClient,
    api_issue,
    assessed,
    unavailable,
    write_inputs,
)

EVENTS_PATH = f"/repos/{REPO}/issues/events"
QUEUE_PATH = f"/repos/{REPO}/actions/workflows/implementer-queue.yml/dispatches"
COMMENT = ("POST", f"{ISSUE_PATH}/comments")
SET_LABEL = [
    COMMENT,
    ("DELETE", f"{ISSUE_PATH}/labels/needs-triage"),
    ("POST", f"{ISSUE_PATH}/labels"),
    ("POST", QUEUE_PATH),
]
READY = json.dumps(
    {"category": "enhancement", "state": "ready-for-agent", "summary": "Clear.", "brief": "Do it."}
)


# One clock reading for all events: a second that passes between two of them would swap their order.
NOW = datetime.now(timezone.utc)


def ago(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def labeled(issue: int, hours: float = 1, login="github-actions[bot]", label="ready-for-agent"):
    return {
        "event": "labeled",
        "label": {"name": label},
        "actor": {"login": login},
        "issue": {"number": issue},
        "created_at": ago(hours),
    }


class CapClient(FakeClient):
    """Adds the repository's issue events by page and a late label change."""

    def __init__(self, pages=((),), later_labels=None, fail_count=False, fail_dispatch=False):
        super().__init__(api_issue())
        self.pages, self.later_labels = [list(page) for page in pages], later_labels
        self.fail_count, self.fail_dispatch = fail_count, fail_dispatch
        self.event_pages: list[int] = []
        self.issue_reads = 0

    def get(self, path, params=None, accept=None):
        if path == EVENTS_PATH:
            if self.fail_count:
                raise FetchError(f"GitHub API returned 502 for {path}", status=502)
            page = (params or {}).get("page", 1)
            self.event_pages.append(page)
            items = self.pages[page - 1] if page <= len(self.pages) else []
            return Response(200, json.dumps(items).encode())
        if path == f"/repos/{REPO}":
            return Response(200, json.dumps({"default_branch": "main"}).encode())
        if path == ISSUE_PATH:
            self.issue_reads += 1
            # Read 1 is assess, read 2 publish; a later read sees the change.
            if self.later_labels is not None and self.issue_reads > 2:
                return Response(200, json.dumps(api_issue(labels=self.later_labels)).encode())
        return super().get(path, params, accept)

    def post(self, path, payload=None):
        if path == QUEUE_PATH and self.fail_dispatch:
            raise FetchError(f"GitHub API returned 403 for {path}", status=403)
        return super().post(path, payload)


def publish(tmp_path, monkeypatch, client, cap="3", result=None, write=True) -> int:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv(DAILY_CAP_VARIABLE, raising=False)
    if cap is not None:
        monkeypatch.setenv(DAILY_CAP_VARIABLE, cap)
    context = assessed(client)
    if result is None:
        result = issue_triage.triage(context, tmp_path, lambda _r: READY, TOKEN)
    argv = write_inputs(tmp_path, context, result)
    return issue_triage.main([*argv, "--write"] if write else argv, client=client)


def calls(client: FakeClient) -> list[tuple[str, str]]:
    return [(method, path) for method, path, _ in client.writes]


@pytest.mark.parametrize(
    ("value", "cap"),
    [("3", 3), (" 1 ", 1), (None, None), ("", None), ("0", None), ("abc", None)]
    + [("-1", None), ("1.5", None), ("\u0663", None)],
)
def test_only_a_positive_integer_turns_the_cap_on(value, cap):
    assert daily_cap(value) == cap


@pytest.mark.parametrize("cap", [None, "0", "abc"])
def test_without_a_positive_cap_the_bot_only_recommends(tmp_path, monkeypatch, cap):
    client = CapClient()
    assert publish(tmp_path, monkeypatch, client, cap=cap) == pr_cli.EXIT_OK
    assert calls(client) == [COMMENT]
    assert "only the maintainer sets `ready-for-agent`" in client.writes[0][2]["body"]
    assert client.event_pages == []


def test_under_the_cap_the_bot_sets_the_label(tmp_path, monkeypatch, capsys):
    # Issue 11 twice counts once; a person's label, an old one and another label not at all.
    today = [labeled(11), labeled(11, 2), labeled(12, login="fabiandistler"), labeled(13, 25)]
    client = CapClient([[*today, labeled(14, label="needs-info")]])
    assert publish(tmp_path, monkeypatch, client, cap="2") == pr_cli.EXIT_OK
    assert calls(client) == SET_LABEL
    assert client.writes[2][2] == {"labels": ["ready-for-agent"]}
    assert client.writes[3][2] == {"ref": "main", "inputs": {"dry_run": "false"}}
    assert "The bot set `ready-for-agent`" in client.writes[0][2]["body"]
    planned = json.loads(capsys.readouterr().out)
    assert planned["ready_for_agent"] == {"outcome": "set", "cap": 2, "labeled_today": 1}
    assert planned["queue_dispatch"] == "started"


def test_a_failed_queue_dispatch_keeps_the_label_and_only_warns(tmp_path, monkeypatch, capsys):
    client = CapClient(fail_dispatch=True)
    assert publish(tmp_path, monkeypatch, client) == pr_cli.EXIT_OK
    assert calls(client) == SET_LABEL[:-1]
    captured = capsys.readouterr()
    assert json.loads(captured.out)["queue_dispatch"] == "failed"
    assert "implementer-queue.yml failed" in captured.err
    assert "hourly run" in captured.err


@pytest.mark.parametrize("fail_dispatch", [False, True], ids=["dispatched", "dispatch-failed"])
def test_the_comment_promises_no_dispatch_it_posts_before(tmp_path, monkeypatch, fail_dispatch):
    # The comment is posted before the queue dispatch (#1615), so it must hold either way.
    client = CapClient(fail_dispatch=fail_dispatch)
    assert publish(tmp_path, monkeypatch, client) == pr_cli.EXIT_OK
    body = client.writes[0][2]["body"]
    assert (
        "The bot set `ready-for-agent` under this repository's daily cap of 3:"
        " the implementer queue picks up the issue, at the latest with its next hourly run."
        " Removing the label stops it."
    ) in body
    assert "started" not in body


def test_a_dry_run_dispatches_nothing(tmp_path, monkeypatch, capsys):
    client = CapClient()
    assert publish(tmp_path, monkeypatch, client, write=False) == pr_cli.EXIT_OK
    assert client.writes == []
    planned = json.loads(capsys.readouterr().out)
    assert planned["add"] == ["ready-for-agent"]
    assert "queue_dispatch" not in planned


def test_at_the_cap_the_issue_keeps_needs_triage_and_the_comment_says_so(tmp_path, monkeypatch):
    client = CapClient([[labeled(11), labeled(12, 23)]])
    assert publish(tmp_path, monkeypatch, client, cap="2") == pr_cli.EXIT_OK
    assert calls(client) == [COMMENT]
    body = client.writes[0][2]["body"]
    assert "daily cap of 2 `ready-for-agent` labels is reached" in body
    assert "The maintainer can set `ready-for-agent`." in body


@pytest.mark.parametrize(
    ("pages", "fail"),
    [
        (((),), True),
        (([{**labeled(11), "created_at": None}],), False),
        (([labeled(11, 5), labeled(12, 1)],), False),  # oldest first: the window cannot end
        (([{**labeled(11), "issue": {"number": "11"}}],), False),
    ],
    ids=["502", "no-time", "oldest-first", "no-number"],
)
def test_a_failed_count_sets_no_label(tmp_path, monkeypatch, pages, fail):
    client = CapClient(pages, fail_count=fail)
    assert publish(tmp_path, monkeypatch, client) == pr_cli.EXIT_OK
    assert calls(client) == [COMMENT]
    assert "could not count today's `ready-for-agent` labels" in client.writes[0][2]["body"]


def test_the_count_reads_newest_first_pages_only_until_the_window_ends():
    people = [labeled(100 + n, login="fabiandistler") for n in range(100)]
    older = [labeled(200 + n, 30, login="fabiandistler") for n in range(99)]
    client = CapClient([people, [labeled(11, 2), *older], [labeled(12)]])
    assert issue_triage_ready.labeled_today(client, REPO, NOW) == 1
    assert client.event_pages == [1, 2]


def test_an_unavailable_triage_sets_no_label(tmp_path, monkeypatch):
    client = CapClient()
    assert publish(tmp_path, monkeypatch, client, result=unavailable()) == pr_cli.EXIT_OK
    assert calls(client) == [COMMENT]
    assert client.event_pages == []


def test_needs_triage_removed_before_the_write_sets_no_label(tmp_path, monkeypatch, capsys):
    client = CapClient(later_labels=())
    assert publish(tmp_path, monkeypatch, client) == pr_cli.EXIT_OK
    assert client.writes == []
    assert "needs-triage" in json.loads(capsys.readouterr().out)["skip_reason"]
