"""Tests for protocol.py through its command line.

Run from the repo root with: uv run --with pytest pytest skills/review-decisions/scripts/
"""

import json
import subprocess
from pathlib import Path

from protocol_testkit import ANSWERED, protocol, run


def git(*args) -> str:
    proc = subprocess.run(  # noqa: S603 -- fixture Git commands use argv; no shell.
        ["git", *args],  # noqa: S607 -- Git intentionally resolves from PATH.
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def git_repo(path: Path) -> Path:
    path.mkdir()
    git("init", "-q", "-b", "feature/x", str(path))
    return path


def state_env(tmp_path: Path) -> dict:
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp_path / "home"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
    }


def test_path_lies_outside_the_repo_and_leaves_the_working_tree_clean(tmp_path):
    repo = git_repo(tmp_path / "demo")

    proc = run("path", "--repo", str(repo), env=state_env(tmp_path))

    assert proc.returncode == 0, proc.stderr
    printed = Path(proc.stdout.strip())
    assert printed.is_absolute()
    assert printed.parent == tmp_path / "state" / "review-decisions" / "demo"
    assert printed.name.startswith("feature-x-") and printed.suffix == ".md"
    assert printed.parent.is_dir()
    assert git("-C", str(repo), "status", "--porcelain", "--ignored") == ""


def test_path_refuses_a_state_directory_inside_the_repo(tmp_path, assert_exit_cause):
    repo = git_repo(tmp_path / "demo")
    env = state_env(tmp_path)
    env["XDG_STATE_HOME"] = str(repo / ".state")

    proc = run("path", "--repo", str(repo), env=env)

    _, stderr = assert_exit_cause(proc, 4)
    assert "state directory lies inside the repository" in stderr
    assert not (repo / ".state").exists()


def test_path_rejects_a_directory_that_is_not_a_repo(tmp_path, assert_exit_cause):
    plain = tmp_path / "plain"
    plain.mkdir()

    proc = run("path", "--repo", str(plain), env=state_env(tmp_path))

    _, stderr = assert_exit_cause(proc, 2)
    assert "--repo is not inside a git repository" in stderr


def test_resume_starts_at_the_first_card_without_an_answer(tmp_path):
    path = protocol(tmp_path, ["- Answer: ok", "- Answer: later", "- Answer:"])

    proc = run("resume", str(path))

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"cards": 3, "next": 3, "later": [2], "closed": False}


def test_resume_counts_a_card_with_only_an_open_question_as_undecided(tmp_path):
    path = protocol(tmp_path, ["- Answer: change", "- Question: why not a flag?", "- Answer: ok"])

    proc = run("resume", str(path))

    assert json.loads(proc.stdout)["next"] == 2


def test_resume_reports_a_closed_protocol(tmp_path):
    path = protocol(tmp_path, ["- Answer: ok", "- Answer: change", "- Answer: ok"], closing=True)

    proc = run("resume", str(path))

    assert json.loads(proc.stdout) == {"cards": 3, "next": None, "later": [], "closed": True}


def test_resume_never_picks_a_card_made_moot_by_an_early_stop(tmp_path):
    moot = "- Not reviewed: moot after card 1"
    path = protocol(tmp_path, ["- Answer: change", moot, moot])

    proc = run("resume", str(path))

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["next"] is None


def test_resume_rejects_an_unknown_answer(tmp_path, assert_exit_cause):
    path = protocol(tmp_path, ["- Answer: ok", "- Answer: maybe", "- Answer:"])

    _, stderr = assert_exit_cause(run("resume", str(path)), 3)

    assert "card 2" in stderr


def test_resume_rejects_a_missing_protocol(tmp_path):
    proc = run("resume", str(tmp_path / "missing.md"))

    assert proc.returncode == 2


def initialize(tmp_path: Path, cards: list[dict]) -> Path:
    repo = git_repo(tmp_path / "demo")
    git(
        "-C",
        str(repo),
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "--allow-empty",
        "-qm",
        "Start",
    )
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"cards": cards, "files": ["docs.md", "src.py"]}))
    command = run(
        "init",
        "--repo",
        str(repo),
        "--base",
        "main",
        "--cards",
        str(queue),
        "--header-line",
        "inputs: inputs.json",
        env=state_env(tmp_path),
    )
    assert command.returncode == 0, command.stderr
    path = Path(command.stdout.strip())
    assert f"- Head: {git('-C', str(repo), 'rev-parse', 'HEAD').strip()}" in path.read_text()
    return path


def test_write_protocol_and_render_both_comment_formats(tmp_path):
    path = initialize(
        tmp_path,
        [
            {
                "location": "src.py:4",
                "location_path": "src.py",
                "location_line": 4,
                "location_verified": True,
                "location_changed": True,
                "chosen": "Use a cache.",
            },
            {
                "location": "src.py:7",
                "location_path": "src.py",
                "location_line": 7,
                "location_verified": True,
                "location_changed": False,
            },
            {
                "location": "docs.md:900",
                "location_path": "docs.md",
                "location_line": 900,
                "location_verified": False,
                "location_reason": "line outside every hunk",
            },
        ],
    )
    path_arg = str(path)
    draft = "Keep the key.\n\n  Retain the original default."
    for args in (
        ("answer", path_arg, "--card", "1", "--question", "Why cache?", "--reply", "Read cost."),
        ("answer", path_arg, "--card", "1", "later"),
        ("answer", path_arg, "--card", "2", "ok"),
        ("answer", path_arg, "--card", "3", "change", "--draft", "Document this."),
        ("answer", path_arg, "--card", "1", "change", "--draft", draft),
        ("answer", path_arg, "--card", "1", "change", "--draft", draft),
        ("close", path_arg),
    ):
        proc = run(*args)
        assert proc.returncode == 0, proc.stderr

    assert json.loads(run("resume", path_arg).stdout) == {
        "cards": 3,
        "next": None,
        "later": [],
        "closed": True,
    }
    text = path.read_text()
    assert "<!-- files\n- docs.md\n- src.py\n-->" in text
    assert "<!-- anchor: " in text
    assert "- Anchor:" not in text
    assert "- Question: Why cache?\n- Reply: Read cost." in text
    assert text.count("- Draft comment: Keep the key.") == 1
    assert text.splitlines()[-1] == "Review decisions settled, no defect review."
    plain = run("comment", path_arg)
    assert plain.returncode == 0, plain.stderr
    assert plain.stdout.startswith(
        "1. Keep the key.\n   \n     Retain the original default.\n2. Document this."
    )
    structured = run("comment", path_arg, "--json")
    assert structured.returncode == 0, structured.stderr
    assert json.loads(structured.stdout) == {
        "comments": [{"path": "src.py", "line": 4, "body": draft}],
        "summary": "1. Document this.\n",
        "footer": "This comment covers review decisions only; no defect review was done.",
    }


def test_answer_requires_draft_and_refuses_a_different_final_answer(tmp_path):
    path = initialize(tmp_path, [{"location": "-"}])
    assert run("answer", str(path), "--card", "1", "change").returncode == 3
    assert run("answer", str(path), "--card", "1", "ok").returncode == 0
    saved = path.read_bytes()
    assert run("answer", str(path), "--card", "1", "change", "--draft", "Fix.").returncode == 3
    assert path.read_bytes() == saved
    assert run("comment", str(path), "--json").returncode == 5


def test_answer_after_card_rejects_an_unknown_answer_and_extra_arguments(tmp_path):
    path = initialize(tmp_path, [{"location": "-"}])
    saved = path.read_bytes()
    unknown = run("answer", str(path), "--card", "1", "maybe")
    assert unknown.returncode == 1
    assert "invalid choice" in unknown.stderr
    assert run("answer", str(path), "--card", "1", "ok", "extra").returncode == 1
    assert path.read_bytes() == saved


def test_answer_repairs_a_legacy_change_without_a_draft(tmp_path):
    path = protocol(tmp_path, ["- Answer: change", "- Answer: ok", "- Answer: ok"], closing=True)
    updated = run("answer", str(path), "--card", "1", "change", "--draft", "Keep the key.")
    assert updated.returncode == 0, updated.stderr
    assert path.read_text().count("- Answer: change") == 1
    assert json.loads(run("resume", str(path)).stdout)["closed"] is True
    structured = json.loads(run("comment", str(path), "--json").stdout)
    assert structured["comments"] == []
    assert structured["summary"].startswith("1. Keep the key.")


def test_close_requires_open_cards_to_be_settled_or_marked_moot(tmp_path):
    path = initialize(tmp_path, [{"location": "-"}, {"location": "src.py"}])
    assert run("answer", str(path), "--card", "1", "later").returncode == 0
    assert run("close", str(path)).returncode == 3
    assert run("close", str(path), "--moot-remaining").returncode == 0
    assert path.read_text().count("- Not reviewed: moot") == 2
    assert json.loads(run("resume", str(path)).stdout) == {
        "cards": 2,
        "next": None,
        "later": [],
        "closed": True,
    }


def test_add_card_updates_files_and_is_safe_to_retry(tmp_path):
    path = initialize(tmp_path, [{"location": "src.py"}])
    added = tmp_path / "card.json"
    added.write_text(json.dumps({"location": "docs.md", "location_path": "docs.md"}))
    args = (
        "add-card",
        str(path),
        "--card-json",
        str(added),
        "--file-line",
        "docs.md: queued: requested",
    )
    assert run(*args).returncode == 0
    saved = path.read_text()
    assert "<!-- card 1 of 2 -->" in saved
    assert "<!-- card 2 of 2 -->" in saved
    assert "- docs.md: queued: requested" in saved
    assert "- docs.md\n" not in saved
    assert run(*args).returncode == 0
    assert path.read_text() == saved


def test_init_shows_the_overview_and_hides_machine_data(tmp_path):
    path = initialize(tmp_path, [{"location": "src.py:4", "criterion": "Retry --> default"}])
    text = path.read_text()
    assert "<!-- inputs\n- inputs: inputs.json\n-->" in text
    assert (
        "<!-- classifier notes\n- Location: src.py:4\n- Criterion: Retry -- > default\n-->" in text
    )
    assert "- Input:" not in text


def test_init_writes_the_overview_as_shown(tmp_path):
    repo = git_repo(tmp_path / "demo")
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"cards": [{"location": "-"}]}))
    proc = run(
        "init",
        "--repo",
        str(repo),
        "--base",
        "main",
        "--cards",
        str(queue),
        "--overview",
        "### Überblick · 1 Karte\n\n- Das Issue fehlt.",
        env=state_env(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr
    text = Path(proc.stdout.strip()).read_text()
    assert "\n### Überblick · 1 Karte\n\n- Das Issue fehlt.\n\n<!-- card 1 of 1 -->" in text


SHOWN = "### Karte 1 von 2 · Verhalten\n**Neue Option startet bei null**\n\n- Antwort: offen"


def test_show_puts_the_card_text_above_the_hidden_notes_and_replaces_it(tmp_path):
    path = initialize(
        tmp_path,
        [
            {
                "location": "src.py:4",
                "location_path": "src.py",
                "location_line": 4,
                "location_verified": True,
                "location_changed": True,
            },
            {"location": "src.py:9"},
        ],
    )
    for text in ("first draft of the card", SHOWN, SHOWN):
        proc = run("show", str(path), "--card", "1", "--text", text)
        assert proc.returncode == 0, proc.stderr
    assert run("answer", str(path), "--card", "1", "change", "--draft", "Use 3.").returncode == 0
    saved = path.read_text()
    assert "first draft" not in saved
    assert saved.count(SHOWN) == 1
    assert f"<!-- card 1 of 2 -->\n\n{SHOWN}\n\n<!-- anchor: " in saved
    assert "-->\n- Answer: change\n- Draft comment: Use 3." in saved
    assert json.loads(run("comment", str(path), "--json").stdout)["comments"] == [
        {"path": "src.py", "line": 4, "body": "Use 3."}
    ]
    assert json.loads(run("resume", str(path)).stdout)["next"] == 2


def test_add_card_stays_safe_to_retry_after_the_card_was_shown(tmp_path):
    path = initialize(tmp_path, [{"location": "src.py"}])
    added = tmp_path / "card.json"
    added.write_text(json.dumps({"location": "docs.md", "location_path": "docs.md"}))
    args = ("add-card", str(path), "--card-json", str(added), "--file-line", "docs.md: queued: x")
    assert run(*args).returncode == 0
    assert run("show", str(path), "--card", "2", "--text", SHOWN).returncode == 0
    saved = path.read_text()
    assert run(*args).returncode == 0
    assert path.read_text() == saved


def test_show_rejects_a_comment_an_unknown_card_and_a_legacy_protocol(tmp_path, assert_exit_cause):
    path = initialize(tmp_path, [{"location": "-"}])
    _, stderr = assert_exit_cause(run("show", str(path), "--card", "1", "--text", "<!-- x -->"), 3)
    assert "must not contain an HTML comment" in stderr
    _, stderr = assert_exit_cause(run("show", str(path), "--card", "2", "--text", SHOWN), 3)
    assert "card 2: no open card" in stderr
    legacy = protocol(tmp_path, ["- Answer:", "- Answer:", "- Answer:"])
    _, stderr = assert_exit_cause(run("show", str(legacy), "--card", "1", "--text", SHOWN), 3)
    assert "predates shown card text" in stderr


def test_post_record_preserves_closing_line_and_is_safe_to_retry(tmp_path):
    path = tmp_path / "p.md"
    path.write_text(ANSWERED)
    url = "https://github.com/example/my-app/pull/1#pullrequestreview-2"

    for _ in range(2):
        proc = run("record-post", str(path), "--target", url)
        assert proc.returncode == 0, proc.stderr

    lines = path.read_text().splitlines()
    posted = [line for line in lines if line.startswith("- Posted:")]
    assert len(posted) == 1
    assert posted[0].endswith(url)
    assert lines[-1] == "Review decisions settled, no defect review."
    assert json.loads(run("resume", str(path)).stdout)["closed"] is True
