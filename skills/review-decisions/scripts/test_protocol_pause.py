"""Tests for the checkpoint pause of protocol.py through its command line.

Run from the repo root with: uv run --with pytest pytest skills/review-decisions/scripts/
"""

import json
from pathlib import Path

from protocol_testkit import git, initialize, protocol, run

DEFERRED = "- Not reviewed: deferred at checkpoint pause after category 2 of 5"


def queue(tmp_path: Path, categories: list[str]) -> Path:
    """A protocol with one card per category, in the order given."""
    cards = [
        {"location": f"src/app.py:{number}", "category": category, "criterion": "a choice"}
        for number, category in enumerate(categories, 1)
    ]
    return initialize(tmp_path, cards)


def answer(path: Path, number: int, *args: str):
    proc = run("answer", str(path), "--card", str(number), *args)
    assert proc.returncode == 0, proc.stderr


def card_section(text: str, number: int) -> str:
    start = text.index(f"<!-- card {number} of ")
    end = text.find("<!-- card ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def paused_after_public_surface(tmp_path: Path) -> Path:
    path = queue(tmp_path, ["Deviation", "Public surface", "Behaviour", "Tests"])
    answer(path, 1, "ok")
    answer(path, 2, "change", "--draft", "Keep the old flag.")
    proc = run("pause", str(path), "--after", "2")
    assert proc.returncode == 0, proc.stderr
    return path


def test_pause_defers_the_unanswered_cards_of_later_categories(tmp_path):
    path = paused_after_public_surface(tmp_path)

    text = path.read_text()
    assert DEFERRED not in card_section(text, 1) + card_section(text, 2)
    assert DEFERRED in card_section(text, 3)
    assert DEFERRED in card_section(text, 4)
    assert text.endswith("\n\nReview paused after category 2 of 5 (public surface).\n")


def test_show_and_answer_refuse_a_deferred_card(tmp_path, assert_exit_cause):
    path = paused_after_public_surface(tmp_path)
    before = path.read_text()

    shown = run("show", str(path), "--card", "3", "--text", "Card 3")
    answered = run("answer", str(path), "--card", "3", "ok")

    for proc in (shown, answered):
        _, stderr = assert_exit_cause(proc, 3)
        assert "card 3: deferred at the checkpoint pause; resume the protocol first" in stderr
    assert path.read_text() == before


def test_resume_reopens_the_deferred_cards_and_continues_with_the_first(tmp_path):
    path = paused_after_public_surface(tmp_path)

    head = git("-C", str(tmp_path / "demo"), "rev-parse", "HEAD").strip()

    proc = run("resume", str(path), "--head", head)

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {
        "cards": 4,
        "next": 3,
        "later": [],
        "closed": False,
        "paused_after": 2,
        "reopened": [3, 4],
        "action": "continue",
    }
    text = path.read_text()
    assert "Review paused after" not in text
    assert DEFERRED in card_section(text, 3)
    assert "- Reopened: resumed after the checkpoint pause" in card_section(text, 3)
    answer(path, 3, "ok")
    assert json.loads(run("resume", str(path)).stdout)["next"] == 4


def test_pause_again_after_the_same_category_changes_nothing(tmp_path):
    path = paused_after_public_surface(tmp_path)
    before = path.read_text()

    proc = run("pause", str(path), "--after", "2")

    assert proc.returncode == 0, proc.stderr
    assert path.read_text() == before


def test_a_paused_protocol_refuses_other_edits_until_resumed(tmp_path, assert_exit_cause):
    path = paused_after_public_surface(tmp_path)
    before = path.read_text()
    card = tmp_path / "card.json"
    card.write_text(json.dumps({"location": "b.py:1", "location_path": "b.py"}))

    for proc in (
        run("answer", str(path), "--card", "1", "--question", "Why?", "--reply", "No reason."),
        run("close", str(path), "--moot-remaining"),
        run("add-card", str(path), "--card-json", str(card), "--file-line", "b.py: new"),
        run("pause", str(path), "--after", "3"),
    ):
        _, stderr = assert_exit_cause(proc, 3)
        assert "protocol is paused; resume it first" in stderr
    assert path.read_text() == before


def test_pause_refuses_a_category_number_outside_1_to_4(tmp_path, assert_exit_cause):
    path = queue(tmp_path, ["Public surface", "Tests"])

    for after in ("0", "5"):
        _, stderr = assert_exit_cause(run("pause", str(path), "--after", after), 3)
        assert "--after must be a category number from 1 to 4" in stderr


def test_pause_refuses_an_unanswered_card_in_a_finished_category(tmp_path, assert_exit_cause):
    path = queue(tmp_path, ["Public surface", "Behavior", "Tests"])
    answer(path, 2, "change", "--draft", "Keep the retry.")

    _, stderr = assert_exit_cause(run("pause", str(path), "--after", "4"), 3)

    assert "card 1: unanswered in a finished category" in stderr
    assert "Review paused" not in path.read_text()


def test_pause_keeps_a_later_card_of_a_finished_category_and_reads_behavior(tmp_path):
    path = queue(tmp_path, ["Public surface", "Behavior", "Tests"])
    answer(path, 1, "later")
    answer(path, 2, "change", "--draft", "Keep the retry.")

    proc = run("pause", str(path), "--after", "4")

    assert proc.returncode == 0, proc.stderr
    text = path.read_text()
    assert "- Not reviewed: deferred" not in card_section(text, 1) + card_section(text, 2)
    assert "- Not reviewed: deferred" in card_section(text, 3)
    assert text.endswith("Review paused after category 4 of 5 (behaviour).\n")


def test_pause_refuses_when_no_later_category_has_an_open_card(tmp_path, assert_exit_cause):
    path = queue(tmp_path, ["Deviation", "Public surface"])
    answer(path, 1, "ok")
    answer(path, 2, "change", "--draft", "Keep the old flag.")

    _, stderr = assert_exit_cause(run("pause", str(path), "--after", "2"), 3)

    assert "no open card in a later category; close the protocol instead" in stderr


def test_pause_refuses_a_closed_protocol(tmp_path, assert_exit_cause):
    path = queue(tmp_path, ["Public surface", "Tests"])
    answer(path, 1, "change", "--draft", "Keep the old flag.")
    assert run("close", str(path), "--moot-remaining").returncode == 0

    _, stderr = assert_exit_cause(run("pause", str(path), "--after", "2"), 3)

    assert "protocol is already closed" in stderr


def test_pause_refuses_a_protocol_without_decision_categories(tmp_path, assert_exit_cause):
    path = protocol(tmp_path, ["- Answer: change\n- Draft comment: Fix it.", "- Answer:", ""])

    _, stderr = assert_exit_cause(run("pause", str(path), "--after", "1"), 3)

    assert "card 2: no decision category recorded" in stderr


def test_an_older_protocol_still_resumes_and_closes_as_before(tmp_path):
    path = protocol(tmp_path, ["- Answer: ok", "- Answer: change\n- Draft comment: Fix it.", ""])
    before = path.read_text()

    resumed = run("resume", str(path))

    assert json.loads(resumed.stdout) == {"cards": 3, "next": 3, "later": [], "closed": False}
    assert path.read_text() == before
    assert run("answer", str(path), "--card", "3", "ok").returncode == 0
    assert run("close", str(path)).returncode == 0
    assert path.read_text().endswith("\nReview decisions settled, no defect review.\n")
