"""Tests for the unavailable triage: its normalized reason and its one notice (#1429)."""

from __future__ import annotations

from pathlib import Path

import issue_triage
import pr_cli
import pytest
from issue_triage_policy import COMMENT_MARKER
from test_issue_triage import (
    ISSUE_PATH,
    REPO,
    TOKEN,
    TRIAGED,
    UNAVAILABLE_MARKER,
    FakeClient,
    api_issue,
    assessed,
    triaged,
    unavailable,
    write_inputs,
)

RUN_URL = "https://github.com/fabiandistler/agents/actions/runs/49125892311"
NOTICE_ID = 77


def api_notice(author: str = "github-actions[bot]") -> dict:
    return {
        "id": NOTICE_ID,
        "user": {"login": author},
        "body": f"{UNAVAILABLE_MARKER}\nTriage unavailable: `CLI failure`.",
        "created_at": TRIAGED,
    }


@pytest.mark.parametrize(
    ("subtype", "api_status", "reason"),
    [
        ("error_max_turns", None, "subtype=error_max_turns"),
        (None, 429, "api_error_status=429"),
        # The SDK reports an API error after a completed turn as subtype success.
        ("success", 529, "api_error_status=529"),
        ("error_during_execution", 500, "subtype=error_during_execution api_error_status=500"),
        ("error <!-- forged -->", None, "CLI failure"),
    ],
)
def test_an_unavailable_triage_records_only_the_normalized_reason(
    tmp_path, subtype, api_status, reason
):
    context = assessed(FakeClient(api_issue()))

    def failing(_request):
        # The message carries the CLI's free text; only subtype and status may leave.
        raise issue_triage.ProviderError("Overloaded, see issue text", api_status, subtype=subtype)

    assert issue_triage.triage(context, tmp_path, failing, TOKEN) == unavailable(reason)


def publish_written(tmp_path: Path, client: FakeClient, result: dict) -> int:
    argv = write_inputs(tmp_path, assessed(client), result)
    return issue_triage.main([*argv, "--run-url", RUN_URL, "--write"], client=client)


def test_an_unavailable_triage_posts_a_notice_and_keeps_the_labels(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    client = FakeClient(api_issue())
    assert publish_written(tmp_path, client, unavailable()) == pr_cli.EXIT_OK
    assert [(method, path) for method, path, _ in client.writes] == [
        ("POST", f"{ISSUE_PATH}/comments")
    ]
    body = client.writes[0][2]["body"]
    assert body.startswith(UNAVAILABLE_MARKER)
    assert f"Triage unavailable: `subtype=error_max_turns`, {RUN_URL}" in body
    assert COMMENT_MARKER not in body
    assert all(text not in body for text in (api_issue()["title"], api_issue()["body"]))


def test_a_second_unavailable_triage_edits_the_notice_instead_of_adding_one(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    client = FakeClient(api_issue(), [api_notice()])
    result = unavailable("api_error_status=429")
    assert publish_written(tmp_path, client, result) == pr_cli.EXIT_OK
    assert [(method, path) for method, path, _ in client.writes] == [
        ("PATCH", f"/repos/{REPO}/issues/comments/{NOTICE_ID}")
    ]
    assert "Triage unavailable: `api_error_status=429`" in client.writes[0][2]["body"]


def test_a_person_quoting_the_notice_marker_does_not_stop_the_notice(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    client = FakeClient(api_issue(), [api_notice(author="fabiandistler")])
    assert publish_written(tmp_path, client, unavailable()) == pr_cli.EXIT_OK
    assert [(method, path) for method, path, _ in client.writes] == [
        ("POST", f"{ISSUE_PATH}/comments")
    ]


def test_the_notice_does_not_count_towards_the_automatic_triages():
    context = assessed(FakeClient(api_issue(), [api_notice()]))
    assert (context["eligible"], context["bot_triages"]) == (True, 0)


def test_a_successful_triage_after_a_notice_still_posts_its_comment(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    client = FakeClient(api_issue(), [api_notice()])
    argv = write_inputs(tmp_path, *triaged(client, tmp_path))
    assert issue_triage.main([*argv, "--write"], client=client) == pr_cli.EXIT_OK
    method, path, payload = client.writes[0]
    assert (method, path) == ("POST", f"{ISSUE_PATH}/comments")
    assert payload["body"].startswith(COMMENT_MARKER)


@pytest.mark.parametrize("reason", [None, 429, "subtype=<b>x</b>", "Overloaded @someone"])
def test_an_unavailable_artifact_without_a_well_formed_reason_is_bad_input(
    tmp_path, monkeypatch, reason
):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    client = FakeClient(api_issue())
    assert publish_written(tmp_path, client, unavailable(reason)) == pr_cli.EXIT_BAD_INPUT
    assert client.writes == []
