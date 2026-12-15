"""The Conflict merge gate's live skips, cap and order, and `decide --write`.

Over the routed fake API: sessions, Rework, try and hand-off markers (only
the workflow bot's count), at most three fixes lowest number first, the try
marker posted before the list is printed, and a dry run that writes nothing.
"""

from __future__ import annotations

import json
from datetime import timedelta

import conflict_merge_gate
import conflict_merge_policy as policy
import pr_github_client
import pytest
from conflict_merge_gate_fake import (
    BOT,
    CONFLICTED,
    HEAD,
    MAIN,
    NOW,
    PR,
    REPO,
    REPO_PATH,
    FakeGitHub,
    cli,
    comment,
    comments_path,
    conflicted,
    decisions,
    head_of,
    json_response,
    pull,
    run_plan,
    try_marker,
)


def test_a_conflicted_pull_request_without_markers_is_a_fix_with_its_branch_and_head():
    report = run_plan(conflicted(PR))
    assert decisions(report) == {PR: (policy.FIX, "GitHub reports a merge conflict")}
    assert report["fixes"] == [{"number": PR, "branch": f"agent/issue-{PR}", "head_sha": HEAD}]
    assert report["main_sha"] == MAIN


@pytest.mark.parametrize(
    ("age", "decision"),
    [
        (timedelta(minutes=10), policy.SKIP),
        (timedelta(minutes=59), policy.SKIP),
        (timedelta(minutes=60), policy.FIX),
        (timedelta(hours=4), policy.FIX),
    ],
)
def test_a_claude_branch_waits_until_its_head_commit_is_60_minutes_old(age, decision):
    fake = conflicted(PR, branch="claude/session-{n}")
    fake.committed = NOW - age
    found, reason = decisions(run_plan(fake))[PR]
    assert found == decision
    if decision == policy.SKIP:
        assert "under 60 minutes" in reason
    assert f"{REPO_PATH}/git/commits/{HEAD}" in fake.calls


@pytest.mark.parametrize("branch", ["agent/issue-{n}", "maintenance/weekly-{n}"])
def test_the_session_rule_is_only_for_claude_branches(branch):
    fake = conflicted(PR, branch=branch)
    fake.committed = NOW - timedelta(minutes=1)
    assert decisions(run_plan(fake))[PR][0] == policy.FIX
    assert not any("/git/commits/" in call for call in fake.calls)


def rework_round(
    head: str = HEAD, *, author: str = BOT, age: timedelta = timedelta(hours=5)
) -> dict:
    return comment(f"<!-- rework-round:1 head:{head} -->", author=author, age=age)


@pytest.mark.parametrize(
    ("comments", "decision"),
    [
        ([rework_round(age=timedelta(minutes=74))], policy.SKIP),
        ([rework_round(age=timedelta(minutes=75))], policy.FIX),
        ([rework_round(head="b" * 40, age=timedelta(minutes=5))], policy.FIX),
        ([rework_round(author="fabiandistler", age=timedelta(minutes=5))], policy.FIX),
    ],
    ids=["fresh-round", "old-round", "round-for-another-head", "round-by-a-person"],
)
def test_a_fresh_bot_rework_round_for_the_live_head_skips_an_agent_pull_request(comments, decision):
    fake = conflicted(PR)
    fake.comments[PR] = comments
    found, reason = decisions(run_plan(fake))[PR]
    assert found == decision
    if decision == policy.SKIP:
        assert reason == "a Rework round for the live head may still be running"


@pytest.mark.parametrize(
    ("comments", "decision"),
    [
        ([comment(f"<!-- rework-queued head:{HEAD} -->")], policy.SKIP),
        ([comment(f"<!-- rework-queued head:{HEAD} -->", author="fabiandistler")], policy.FIX),
        ([comment(f"<!-- rework-queued head:{'b' * 40} -->")], policy.FIX),
        (
            [comment(f"<!-- rework-queued head:{HEAD} -->"), rework_round(age=timedelta(hours=3))],
            policy.FIX,
        ),
    ],
    ids=["queued", "queued-by-a-person", "queued-another-head", "queued-then-old-round"],
)
def test_a_waiting_bot_rework_queue_marker_for_the_live_head_skips(comments, decision):
    fake = conflicted(PR)
    fake.comments[PR] = comments
    found, reason = decisions(run_plan(fake))[PR]
    assert found == decision
    if decision == policy.SKIP:
        assert reason == "a Rework run for the live head is queued"


def test_rework_markers_do_not_hold_back_a_claude_or_maintenance_pull_request():
    for branch in ("claude/x-{n}", "maintenance/x-{n}"):
        fake = conflicted(PR, branch=branch)
        fake.comments[PR] = [
            rework_round(age=timedelta(minutes=1)),
            comment(f"<!-- rework-queued head:{HEAD} -->"),
        ]
        assert decisions(run_plan(fake))[PR][0] == policy.FIX


@pytest.mark.parametrize(
    ("comments", "decision"),
    [
        ([comment(try_marker())], policy.SKIP),
        ([comment(try_marker(head="b" * 40))], policy.SKIP),
        ([comment(try_marker(), author="fabiandistler")], policy.FIX),
        ([comment(try_marker(main_sha="d" * 40))], policy.FIX),
    ],
    ids=["same-main", "same-main-older-head", "by-a-person", "older-main"],
)
def test_a_bot_try_marker_for_this_main_commit_spends_the_try(comments, decision):
    fake = conflicted(PR)
    fake.comments[PR] = comments
    found, reason = decisions(run_plan(fake))[PR]
    assert found == decision
    if decision == policy.SKIP:
        assert reason == "this main commit already had its try"


def test_a_new_main_commit_after_a_try_gets_a_new_try():
    fake = conflicted(PR)
    fake.comments[PR] = [comment(try_marker(main_sha="d" * 40))]
    report = run_plan(fake, main_sha="e" * 40, write=True)
    assert decisions(report)[PR][0] == policy.FIX
    assert try_marker(main_sha="e" * 40) in fake.writes[0][1]["body"]


@pytest.mark.parametrize(
    ("comments", "decision"),
    [
        ([comment(f"<!-- conflict-merge-handoff head:{HEAD} -->")], policy.SKIP),
        ([comment(f"<!-- conflict-merge-handoff head:{HEAD} -->", author="x")], policy.FIX),
        ([comment(f"<!-- conflict-merge-handoff head:{'b' * 40} -->")], policy.FIX),
    ],
    ids=["live-head", "by-a-person", "new-head-re-arms"],
)
def test_a_bot_handoff_marker_for_the_live_head_blocks_until_a_new_head(comments, decision):
    fake = conflicted(PR)
    fake.comments[PR] = comments
    found, reason = decisions(run_plan(fake, main_sha="e" * 40))[PR]
    assert found == decision
    if decision == policy.SKIP:
        assert reason == "a conflict merge hand-off names the live head"


def test_the_live_head_is_the_single_reads_not_the_lists():
    fake = conflicted(PR)
    fake.reads[PR] = [{**CONFLICTED, "head": head_of(f"agent/issue-{PR}", "b" * 40)}]
    fake.comments[PR] = [comment(f"<!-- conflict-merge-handoff head:{HEAD} -->")]
    report = run_plan(fake)
    assert report["fixes"] == [{"number": PR, "branch": f"agent/issue-{PR}", "head_sha": "b" * 40}]


def test_markers_are_read_only_for_conflicted_pull_requests():
    fake = FakeGitHub(pulls=[pull(3), pull(4)], reads={3: [CONFLICTED]})
    run_plan(fake)
    assert comments_path(3) in fake.calls and comments_path(4) not in fake.calls


def test_at_most_three_fixes_lowest_number_first():
    fake = conflicted(9, 2, 7, 4, 5)
    report = run_plan(fake, write=True)
    assert [fix["number"] for fix in report["fixes"]] == [2, 4, 5]
    assert (
        decisions(report)[7]
        == decisions(report)[9]
        == (
            policy.SKIP,
            "the cap of 3 fixes per main commit is reached",
        )
    )
    assert [path for path, _ in fake.writes] == [comments_path(n) for n in (2, 4, 5)]


def test_skipped_pull_requests_do_not_count_toward_the_cap():
    fake = conflicted(1, 2, 3, 4)
    fake.comments[1] = [comment(try_marker())]
    report = run_plan(fake)
    assert [fix["number"] for fix in report["fixes"]] == [2, 3, 4]


def test_decide_write_posts_one_try_marker_per_fix_with_the_main_and_head():
    fake = conflicted(3, 4)
    run_plan(fake, write=True)
    assert [path for path, _ in fake.writes] == [comments_path(3), comments_path(4)]
    for _, payload in fake.writes:
        body = payload["body"]
        assert body.startswith(try_marker() + "\n> *This was generated by AI.*")


def test_a_written_try_marker_spends_the_try_for_the_next_gate():
    fake = conflicted(PR)
    run_plan(fake, write=True)
    fake.comments[PR] = [comment(fake.writes[0][1]["body"])]
    assert run_plan(fake, write=True)["fixes"] == []
    assert len(fake.writes) == 1


def test_a_dry_run_writes_nothing():
    fake = conflicted(3, 4)
    report = run_plan(fake, write=False)
    assert len(report["fixes"]) == 2
    assert fake.writes == [] and not any(call.startswith("POST") for call in fake.calls)


def test_cli_decide_write_posts_the_try_markers_before_it_prints_the_list(monkeypatch, capsys):
    fake = conflicted(PR)
    printed_at_post: list[str] = []
    real_post = fake.post

    def post(path, payload=None):
        printed_at_post.append(capsys.readouterr().out)
        return real_post(path, payload)

    monkeypatch.setattr(fake, "post", post)
    code = cli(monkeypatch, fake, ["decide", "--repo", REPO, "--main", MAIN, "--write"])
    assert code == conflict_merge_gate.EXIT_OK
    assert printed_at_post == [""]
    report = json.loads(capsys.readouterr().out)
    assert report["fixes"] == [{"number": PR, "branch": f"agent/issue-{PR}", "head_sha": HEAD}]
    assert [path for path, _ in fake.writes] == [comments_path(PR)]


@pytest.mark.parametrize("arguments", [["plan"], ["decide"], ["decide", "--main", MAIN]])
def test_cli_without_write_writes_nothing(monkeypatch, capsys, arguments):
    fake = conflicted(PR)
    code = cli(monkeypatch, fake, [*arguments, "--repo", REPO])
    assert code == conflict_merge_gate.EXIT_OK
    assert json.loads(capsys.readouterr().out)["fixes"][0]["number"] == PR
    assert fake.writes == []


def test_cli_a_failed_try_marker_post_prints_no_list(monkeypatch, assert_exit_cause):
    fake = conflicted(PR)
    failing = comments_path(PR)

    def post(path, payload=None):
        raise pr_github_client.FetchError(f"GitHub API returned 403 for POST {path}", status=403)

    monkeypatch.setattr(fake, "post", post)
    code = cli(monkeypatch, fake, ["decide", "--repo", REPO, "--write"])
    stdout, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert json.loads(stdout) == {
        "action": "failed",
        "reason": f"GitHub API returned 403 for POST {failing}",
    }
    assert f"403 for POST {failing}" in stderr


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        (f"{REPO_PATH}/git/commits/{HEAD}", {"committer": {"date": "yesterday"}}),
        (comments_path(PR), [{"body": "x", "user": {"login": BOT}, "created_at": None}]),
    ],
)
def test_cli_fails_on_a_malformed_time_naming_the_call(
    monkeypatch, assert_exit_cause, path, payload
):
    fake = conflicted(PR, branch="claude/x-{n}")
    real_get = fake.get

    def get(request_path, params=None, accept=None):
        if request_path == path:
            return json_response(payload if (params or {}).get("page", 1) == 1 else [])
        return real_get(request_path, params, accept)

    monkeypatch.setattr(fake, "get", get)
    code = cli(monkeypatch, fake, ["plan", "--repo", REPO])
    _, stderr = assert_exit_cause(code, conflict_merge_gate.EXIT_FAILED)
    assert f"malformed time for GET {path}" in stderr
