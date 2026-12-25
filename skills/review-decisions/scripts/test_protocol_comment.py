"""Tests for the protocol.py comment command: combined text and JSON.

Run from the repo root with: uv run --with pytest pytest skills/review-decisions/scripts/
"""

import json
from pathlib import Path

from protocol_testkit import ANSWERED, protocol, run


def test_comment_combines_the_change_drafts_in_card_order(tmp_path):
    path = tmp_path / "p.md"
    path.write_text(ANSWERED)

    proc = run("comment", str(path))

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == (
        "1. `src/config.py:12`: keep `timeout` in seconds; the new\n"
        "   `timeout_ms` key breaks existing config files.\n"
        "2. `tests/test_app.py:8`: restore the deleted retry test.\n"
        "\n"
        "This comment covers review decisions only; no defect review was done.\n"
    )


def test_comment_rejects_a_change_without_a_draft(tmp_path):
    path = protocol(tmp_path, ["- Answer: ok", "- Answer: change", "- Answer: ok"])

    proc = run("comment", str(path))

    assert proc.returncode == 3
    assert "card 2" in proc.stderr
    assert proc.stdout == ""


def test_comment_reports_when_no_card_asks_for_a_change(tmp_path, assert_exit_cause):
    path = protocol(tmp_path, ["- Answer: ok", "- Answer: later", "- Answer: ok"])

    stdout, stderr = assert_exit_cause(run("comment", str(path)), 5)

    assert "no card is answered change" in stderr
    assert stdout == ""


def test_comment_leaves_out_a_draft_whose_answer_changed_to_ok(tmp_path):
    path = protocol(
        tmp_path,
        [
            "- Answer: change\n- Draft comment: `a.py:1`: rename the flag.",
            "- Draft comment: `src/app.py:2`: drop the new key.\n- Answer: ok",
            "- Answer: ok",
        ],
    )

    proc = run("comment", str(path))

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines()[0] == "1. `a.py:1`: rename the flag."
    assert "drop the new key" not in proc.stdout


def anchored(tmp_path: Path, drafts: list[tuple[str, int, str]]) -> Path:
    """Write a closed protocol with one anchored `change` card per (path, line, draft)."""
    sections = []
    for number, (path, line, draft) in enumerate(drafts, start=1):
        first, *rest = draft.splitlines()
        sections.append(
            f"## Card {number} of {len(drafts)}\n\n"
            f"- Location: `{path}:{line}`\n"
            f"- Anchor: {json.dumps({'path': path, 'line': line})}\n"
            "- Answer: change\n"
            f"- Draft comment: {first}\n" + "".join(f"  {more}\n" for more in rest)
        )
    protocol_file = tmp_path / "p.md"
    protocol_file.write_text(
        "# Review decisions protocol\n\n"
        + "\n".join(sections)
        + "\nReview decisions settled, no defect review.\n"
    )
    return protocol_file


def test_comment_json_turns_a_repeated_anchor_with_topic_into_a_bold_heading(tmp_path):
    path = anchored(
        tmp_path,
        [
            ("src/config.py", 12, "`src/config.py:12` (timeout unit): keep `timeout` in seconds."),
            ("src/app.py", 40, "`src/app.py:40 (retry)`\nRestore the retry loop.\nIt was removed."),
            ("src/app.py", 41, "src/app.py:41 (flag name)"),
        ],
    )

    proc = run("comment", str(path), "--json")

    assert proc.returncode == 0, proc.stderr
    assert [entry["body"] for entry in json.loads(proc.stdout)["comments"]] == [
        "**timeout unit**\n\nkeep `timeout` in seconds.",
        "**retry**\n\nRestore the retry loop.\nIt was removed.",
        "**flag name**",
    ]


def test_comment_json_drops_a_repeated_anchor_without_topic(tmp_path):
    path = anchored(
        tmp_path,
        [
            (
                "src/config.py",
                12,
                "`src/config.py:12`: keep `timeout` in seconds;\nthe new key breaks.",
            ),
            ("src/app.py", 40, "src/app.py:40\n\nRestore the retry loop."),
        ],
    )

    proc = run("comment", str(path), "--json")

    assert proc.returncode == 0, proc.stderr
    assert [entry["body"] for entry in json.loads(proc.stdout)["comments"]] == [
        "keep `timeout` in seconds;\nthe new key breaks.",
        "Restore the retry loop.",
    ]


def test_comment_json_drops_a_repeated_anchor_written_as_a_range(tmp_path):
    path = anchored(
        tmp_path,
        [
            ("src/app.py", 4, "src/app.py:4-9: Timeout fehlt"),
            ("src/app.py", 4, "`src/app.py:4-9`: Timeout fehlt"),
            ("src/app.py", 4, "src/app.py:4-9 (timeout): Timeout fehlt"),
        ],
    )

    proc = run("comment", str(path), "--json")

    assert proc.returncode == 0, proc.stderr
    assert [entry["body"] for entry in json.loads(proc.stdout)["comments"]] == [
        "Timeout fehlt",
        "Timeout fehlt",
        "**timeout**\n\nTimeout fehlt",
    ]


def test_comment_json_keeps_a_draft_that_does_not_open_with_its_anchor(tmp_path):
    drafts = [
        ("src/app.py", 4, "src/app.py:40 (other line): rename the flag."),
        ("src/app.py", 4, "src/app.py:40-49: rename the flag."),
        ("src/app.py", 5, "Rename the flag; see src/app.py:5."),
        ("src/app.py", 6, "`src/app.py:6`"),
    ]
    path = anchored(tmp_path, drafts)

    proc = run("comment", str(path), "--json")

    assert proc.returncode == 0, proc.stderr
    assert [entry["body"] for entry in json.loads(proc.stdout)["comments"]] == [
        draft for _, _, draft in drafts
    ]


def test_comment_json_keeps_the_footer_apart_from_an_empty_summary(tmp_path):
    path = anchored(tmp_path, [("src/app.py", 4, "Rename the flag.")])

    proc = run("comment", str(path), "--json")

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {
        "comments": [{"path": "src/app.py", "line": 4, "body": "Rename the flag."}],
        "summary": None,
        "footer": "This comment covers review decisions only; no defect review was done.",
    }


def test_plain_comment_keeps_the_anchor_in_the_draft(tmp_path):
    path = anchored(tmp_path, [("src/app.py", 4, "`src/app.py:4` (flag): rename it.")])

    proc = run("comment", str(path))

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("1. `src/app.py:4` (flag): rename it.\n")
