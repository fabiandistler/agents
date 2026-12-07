"""Tests for review rounds of protocol.py through its command line: resume with
the live head and init with the previous round's protocol. Resume on the same
head is tested with the pause in test_protocol_pause.py.

Run from the repo root with: uv run --with pytest pytest skills/review-decisions/scripts/
"""

import json
from pathlib import Path

from protocol_testkit import git, protocol, run, state_env
from test_protocol_pause import card_section, paused_after_public_surface

SUPERSEDED = "- Not reviewed: superseded by the next review round in "


def head(tmp_path: Path) -> str:
    return git("-C", str(tmp_path / "demo"), "rev-parse", "HEAD").strip()


def new_commit(tmp_path: Path) -> str:
    repo = str(tmp_path / "demo")
    git(
        "-C", repo, "-c", "user.name=Test", "-c", "user.email=test@example.com",
        "commit", "--allow-empty", "-qm", "Address the review",
    )  # fmt: skip
    return head(tmp_path)


def next_round(tmp_path: Path, previous: Path):
    """Init a new round on the demo repository with `previous` as the previous round."""
    return run(
        "init", "--repo", str(tmp_path / "demo"), "--base", "main",
        "--cards", str(tmp_path / "queue.json"), "--previous", str(previous),
        env=state_env(tmp_path / "round-2"),
    )  # fmt: skip


def test_resume_on_a_new_head_asks_for_a_new_round_and_keeps_the_pause(tmp_path):
    path = paused_after_public_surface(tmp_path)
    before = path.read_text()

    proc = run("resume", str(path), "--head", new_commit(tmp_path))

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {
        "cards": 4,
        "next": None,
        "later": [],
        "closed": False,
        "paused_after": 2,
        "action": "new round",
    }
    assert path.read_text() == before


def test_resume_without_a_recorded_head_asks_for_a_new_round(tmp_path):
    path = paused_after_public_surface(tmp_path)
    live = head(tmp_path)
    path.write_text(path.read_text().replace(f"- Head: {live}\n", ""))
    before = path.read_text()

    proc = run("resume", str(path), "--head", live)

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["action"] == "new round"
    assert path.read_text() == before


def test_resume_of_a_paused_protocol_needs_the_live_head(tmp_path, assert_exit_cause):
    path = paused_after_public_surface(tmp_path)
    before = path.read_text()

    _, stderr = assert_exit_cause(run("resume", str(path)), 3)

    assert "a paused protocol needs --head with the live head commit" in stderr
    assert path.read_text() == before


def test_resume_refuses_a_head_that_is_not_a_full_commit_sha(tmp_path, assert_exit_cause):
    path = paused_after_public_surface(tmp_path)
    before = path.read_text()

    _, stderr = assert_exit_cause(run("resume", str(path), "--head", head(tmp_path)[:7]), 1)

    assert "--head: must be a full 40-character commit SHA" in stderr
    assert path.read_text() == before


def test_resume_of_an_open_protocol_ignores_the_head(tmp_path):
    path = protocol(tmp_path, ["- Answer: ok", "", ""])

    proc = run("resume", str(path), "--head", "0123abc" * 5 + "01234")

    assert json.loads(proc.stdout) == {"cards": 3, "next": 2, "later": [], "closed": False}


def test_init_with_a_previous_round_links_it_and_closes_it_as_superseded(tmp_path):
    previous = paused_after_public_surface(tmp_path)
    new_commit(tmp_path)

    proc = next_round(tmp_path, previous)

    assert proc.returncode == 0, proc.stderr
    path = Path(proc.stdout.strip())
    header = path.read_text().split("<!-- card 1 ", 1)[0]
    assert f"- Head: {head(tmp_path)}\n- Previous round: {previous.resolve()}\n" in header
    old = previous.read_text()
    assert old.endswith("\n\nReview decisions settled, no defect review.\n")
    assert "Review paused after" not in old
    assert SUPERSEDED not in card_section(old, 1) + card_section(old, 2)
    for number in (3, 4):
        assert f"{SUPERSEDED}{path}\n" in card_section(old, number)
    resumed = json.loads(run("resume", str(previous), "--head", head(tmp_path)).stdout)
    assert resumed == {"cards": 4, "next": None, "later": [], "closed": True}


def test_init_refuses_a_previous_protocol_that_is_not_paused(tmp_path, assert_exit_cause):
    previous = paused_after_public_surface(tmp_path)
    assert run("resume", str(previous), "--head", head(tmp_path)).returncode == 0
    before = previous.read_text()

    _, stderr = assert_exit_cause(next_round(tmp_path, previous), 3)

    assert "--previous must name a paused protocol" in stderr
    assert previous.read_text() == before
    assert not (tmp_path / "round-2" / "state").exists()


def test_init_refuses_a_missing_previous_protocol(tmp_path, assert_exit_cause):
    paused_after_public_surface(tmp_path)

    _, stderr = assert_exit_cause(next_round(tmp_path, tmp_path / "missing.md"), 2)

    assert "previous protocol file not found" in stderr


def test_show_on_a_superseded_protocol_reports_it_closed(tmp_path, assert_exit_cause):
    previous = paused_after_public_surface(tmp_path)
    new_commit(tmp_path)
    assert next_round(tmp_path, previous).returncode == 0

    _, stderr = assert_exit_cause(run("show", str(previous), "--card", "3", "--text", "x"), 3)

    assert "protocol is already closed" in stderr


def test_resume_reads_a_pause_written_with_another_category_total(tmp_path):
    path = paused_after_public_surface(tmp_path)
    path.write_text(path.read_text().replace("after category 2 of 5", "after category 2 of 6"))

    proc = run("resume", str(path), "--head", head(tmp_path))

    assert json.loads(proc.stdout)["action"] == "continue"
