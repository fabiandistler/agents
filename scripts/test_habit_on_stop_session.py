"""Tests for the once-per-session guides of scripts/habit_on_stop.py."""

from __future__ import annotations

import os

import habit_on_stop
import pytest
from habit_on_stop_testkit import mapper_smells, run_hook, stop_event
from new_smells_testkit import MANY_PARAMETERS, complex_function, git

pytestmark = pytest.mark.usefixtures("state_home")


def test_a_second_stop_of_the_session_lists_only_smell_and_location(repo, mapper):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    first = run_hook(repo)
    mapper.unlink()

    second = run_hook(repo)

    assert f"GUIDE for {repo}" in first.stderr
    assert second.returncode == habit_on_stop.EXIT_COACH
    assert "GUIDE" not in second.stderr
    assert "- too-many-parameters: new.py:1 (bill)" in second.stderr
    assert not mapper.exists()


def test_a_finding_that_first_appears_later_still_gets_its_guide(repo, mapper):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    run_hook(repo)
    (repo / "other.py").write_text(complex_function(11), encoding="utf-8")

    second = run_hook(repo)

    assert f"GUIDE for {repo}" in second.stderr
    assert list(mapper_smells(mapper)) == ["high-complexity"]
    assert "- too-many-parameters: new.py:1 (bill)" in second.stderr


def test_a_shown_finding_stays_shown_when_its_line_moves(repo, mapper):
    new = repo / "new.py"
    new.write_text(MANY_PARAMETERS, encoding="utf-8")
    run_hook(repo)
    new.write_text("import os\n\n\n" + MANY_PARAMETERS, encoding="utf-8")
    mapper.unlink()

    second = run_hook(repo)

    assert "GUIDE" not in second.stderr
    assert "- too-many-parameters: new.py:4 (bill)" in second.stderr
    assert not mapper.exists()


def test_a_fixed_finding_is_dropped_from_the_list(repo, mapper):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    run_hook(repo)
    (repo / "new.py").write_text("VALUE = 1\n", encoding="utf-8")

    completed = run_hook(repo)

    assert (completed.returncode, completed.stderr) == (0, "")


def test_a_different_session_gets_the_guide_again(repo, mapper):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    run_hook(repo, stop_event("session-1"))

    other = run_hook(repo, stop_event("session-2"))

    assert f"GUIDE for {repo}" in other.stderr


def test_the_session_state_stays_outside_the_repository(repo, mapper, state_home):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")

    run_hook(repo)

    assert (state_home / "habit-on-stop" / "session-1.json").is_file()
    assert "habit-on-stop" not in git(repo, "status", "--porcelain", "--ignored")


def test_findings_the_mapper_lets_pass_are_not_remembered_as_shown(repo, mapper, monkeypatch):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    monkeypatch.setenv("STUB_MAPPER_EXIT", "0")
    run_hook(repo)
    monkeypatch.setenv("STUB_MAPPER_EXIT", "1")

    second = run_hook(repo)

    assert f"GUIDE for {repo}" in second.stderr


def test_an_unusable_state_location_is_a_hook_error(repo, mapper, state_home, assert_exit_cause):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    state_home.write_text("a file where the directory should be\n", encoding="utf-8")

    _, stderr = assert_exit_cause(run_hook(repo), habit_on_stop.EXIT_COACH)

    assert "habit-on-stop: cannot read the session state" in stderr
    assert not mapper.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes into read-only directories")
def test_a_read_only_state_location_is_a_hook_error(repo, mapper, state_home, assert_exit_cause):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    (state_home / "habit-on-stop").mkdir(parents=True)
    (state_home / "habit-on-stop").chmod(0o500)

    _, stderr = assert_exit_cause(run_hook(repo), habit_on_stop.EXIT_COACH)

    assert "habit-on-stop: the session state directory is not writable" in stderr
    assert not mapper.exists()


@pytest.mark.parametrize(
    "content",
    ["{not json", "5", "{}", "[1]", '[["PLR0913", "new.py"]]', '[["PLR0913", "new.py", 3]]'],
)
def test_a_corrupt_state_file_is_a_hook_error(repo, mapper, state_home, assert_exit_cause, content):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    (state_home / "habit-on-stop").mkdir(parents=True)
    (state_home / "habit-on-stop" / "session-1.json").write_text(content, encoding="utf-8")

    _, stderr = assert_exit_cause(run_hook(repo), habit_on_stop.EXIT_COACH)

    assert "habit-on-stop: cannot read the session state" in stderr


@pytest.mark.parametrize("session_id", [None, "", "../escape", 7])
def test_a_missing_or_unusable_session_id_is_a_hook_error(
    repo, mapper, assert_exit_cause, session_id
):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    event = {"hook_event_name": "Stop", "stop_hook_active": False}
    if session_id is not None:
        event["session_id"] = session_id

    _, stderr = assert_exit_cause(run_hook(repo, event), habit_on_stop.EXIT_COACH)

    assert "habit-on-stop: the hook input has no usable session_id" in stderr


def test_saving_the_state_leaves_no_partial_file_behind(repo, mapper, state_home):
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")

    run_hook(repo)

    assert [path.name for path in (state_home / "habit-on-stop").iterdir()] == ["session-1.json"]
