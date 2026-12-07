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
        run("close", str(path), "--moot-remaining"),
        run("add-card", str(path), "--card-json", str(card), "--file-line", "b.py: new"),
        run("pause", str(path), "--after", "3"),
    ):
        _, stderr = assert_exit_cause(proc, 3)
        assert "protocol is paused; resume it first" in stderr
    assert path.read_text() == before


def test_a_paused_protocol_still_takes_answers_on_cards_not_deferred(tmp_path):
    # The last card is not deferred, so its new entries would land after the paused line.
    path = queue(tmp_path, ["Deviation", "Tests", "Public surface"])
    answer(path, 1, "ok")
    answer(path, 3, "change", "--draft", "Keep the old flag.")
    assert run("pause", str(path), "--after", "2").returncode == 0
    # A card answered change without a draft, as references/resume.md repairs it.
    path.write_text(path.read_text().replace("- Draft comment: Keep the old flag.\n", ""))
    assert run("comment", str(path)).returncode == 3

    shown = run("show", str(path), "--card", "3", "--text", "Card 3 again")
    drafted = run("answer", str(path), "--card", "3", "change", "--draft", "Keep the old flag.")

    for proc in (shown, drafted):
        assert proc.returncode == 0, proc.stderr
    text = path.read_text()
    assert text.endswith(
        "- Draft comment: Keep the old flag.\n\n"
        "Review paused after category 2 of 5 (public surface).\n"
    )
    assert "Card 3 again" in card_section(text, 3)
    comment = run("comment", str(path))
    assert comment.returncode == 0, comment.stderr
    assert comment.stdout.startswith("1. Keep the old flag.\n")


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


PAUSED_NOTE = (
    "Review paused after category 2 of 5 (public surface); categories 3 to 5 "
    "(schema and data, behaviour, tests) are not yet reviewed."
)
FOOTER = "This comment covers review decisions only; no defect review was done."


def test_comment_from_a_paused_protocol_says_which_categories_are_unreviewed(tmp_path):
    path = paused_after_public_surface(tmp_path)

    plain = run("comment", str(path))
    review = run("comment", str(path), "--json")

    assert plain.returncode == 0, plain.stderr
    assert plain.stdout == f"1. Keep the old flag.\n\n{PAUSED_NOTE}\n{FOOTER}\n"
    assert review.returncode == 0, review.stderr
    assert json.loads(review.stdout) == {
        "comments": [],
        "summary": "1. Keep the old flag.\n",
        "footer": f"{PAUSED_NOTE}\n{FOOTER}",
    }


def test_comment_after_a_pause_before_tests_names_the_one_unreviewed_category(tmp_path):
    path = queue(tmp_path, ["Behaviour", "Tests"])
    answer(path, 1, "change", "--draft", "Keep the retry.")
    assert run("pause", str(path), "--after", "4").returncode == 0

    proc = run("comment", str(path))

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines()[-2] == (
        "Review paused after category 4 of 5 (behaviour); category 5 (tests) is not yet reviewed."
    )


def test_comment_from_a_paused_protocol_without_a_change(tmp_path, assert_exit_cause):
    path = queue(tmp_path, ["Public surface", "Tests"])
    answer(path, 1, "ok")
    assert run("pause", str(path), "--after", "2").returncode == 0

    stdout, stderr = assert_exit_cause(run("comment", str(path)), 5)

    assert "no card is answered change; there is nothing to comment" in stderr
    assert stdout == ""


def test_record_post_on_a_paused_protocol_keeps_it_paused(tmp_path):
    path = paused_after_public_surface(tmp_path)
    url = "https://github.com/o/r/pull/1#issuecomment-1"

    first = run("record-post", str(path), "--target", url)
    after_first = path.read_text()
    again = run("record-post", str(path), "--target", url)

    assert first.returncode == 0, first.stderr
    assert again.returncode == 0, again.stderr
    assert path.read_text() == after_first
    assert after_first.count(f" {url}\n") == 1
    assert after_first.endswith(
        f" {url}\n\nReview paused after category 2 of 5 (public surface).\n"
    )
    head = git("-C", str(tmp_path / "demo"), "rev-parse", "HEAD").strip()
    assert json.loads(run("resume", str(path), "--head", head).stdout)["next"] == 3
    answer(path, 3, "ok")
    answer(path, 4, "ok")
    assert run("close", str(path)).returncode == 0
    assert path.read_text().count(f" {url}\n") == 1


def test_record_post_refuses_an_open_protocol(tmp_path, assert_exit_cause):
    path = queue(tmp_path, ["Public surface", "Tests"])
    answer(path, 1, "change", "--draft", "Keep the old flag.")
    before = path.read_text()

    proc = run("record-post", str(path), "--target", "https://github.com/o/r/pull/1")

    _, stderr = assert_exit_cause(proc, 3)
    assert "close or pause the protocol before recording a post" in stderr
    assert path.read_text() == before
