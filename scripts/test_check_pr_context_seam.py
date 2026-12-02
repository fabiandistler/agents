"""Tests for the pr_context seam gate.

Each rule gets a fixture tree under tmp_path/scripts with one violation, run
through the entry point with --root. The real repository must pass.
"""

from pathlib import Path

import check_pr_context_seam

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"fetch_context": "entry point", "comment_entry": "helper"}


def write(root: Path, name: str, text: str) -> None:
    path = root / "scripts" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_gate(root: Path, monkeypatch, allowlist: dict | None = None) -> int:
    monkeypatch.setattr(
        check_pr_context_seam, "FETCHER_ALLOWLIST", ALLOWED if allowlist is None else allowlist
    )
    return check_pr_context_seam.main(["--root", str(root)])


def clean_tree(root: Path) -> None:
    write(root, "pr_github.py", "DIFF_LIMIT = 1\ndef fetch_context(): ...\n")
    write(root, "pr_context.py", "from pr_github_client import REPO_PATTERN\n")
    write(root, "pr_risk.py", "from pr_github import fetch_context\nimport pr_context\n")
    write(root, "retro_gate.py", "from pr_github import comment_entry\n")


def test_clean_tree_passes(tmp_path, monkeypatch, capsys):
    clean_tree(tmp_path)

    code = run_gate(tmp_path, monkeypatch)

    assert code == 0
    assert "ok" in capsys.readouterr().out


def test_name_imported_from_fetcher_outside_allowlist_fails(
    tmp_path, monkeypatch, assert_exit_cause
):
    clean_tree(tmp_path)
    write(tmp_path, "pr_review.py", "from pr_github import DIFF_LIMIT, fetch_context\n")

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 1)

    assert "pr_review imports DIFF_LIMIT from pr_github" in err
    assert "pr_review imports fetch_context" not in err


def test_module_attribute_use_is_an_import_of_that_name(tmp_path, monkeypatch, assert_exit_cause):
    clean_tree(tmp_path)
    write(
        tmp_path,
        "pr_publish.py",
        "import pr_github as fetcher\nfetcher.fetch_context()\nfetcher.DIFF_LIMIT\n",
    )

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 1)

    assert "pr_publish imports DIFF_LIMIT from pr_github" in err
    assert "pr_publish imports fetch_context" not in err


def test_module_object_passed_around_is_flagged(tmp_path, monkeypatch, assert_exit_cause):
    clean_tree(tmp_path)
    write(tmp_path, "pr_publish.py", "import pr_github\nuse(pr_github)\n")

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 1)

    assert "pr_publish imports <module object> from pr_github" in err


def test_star_import_from_fetcher_fails(tmp_path, monkeypatch, assert_exit_cause):
    clean_tree(tmp_path)
    write(tmp_path, "pr_apply.py", "from pr_github import *\n")

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 1)

    assert "pr_apply imports * from pr_github" in err


def test_function_local_import_is_found(tmp_path, monkeypatch, assert_exit_cause):
    clean_tree(tmp_path)
    write(tmp_path, "pr_skip.py", "def run():\n    from pr_github import DIFF_LIMIT\n")

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 1)

    assert "pr_skip imports DIFF_LIMIT from pr_github" in err


def test_fetchers_own_tests_are_not_importers(tmp_path, monkeypatch):
    clean_tree(tmp_path)
    write(tmp_path, "test_pr_github_client.py", "from pr_github import main, GitHubClient\n")

    assert run_gate(tmp_path, monkeypatch) == 0


def test_fetcher_importing_itself_is_not_flagged(tmp_path, monkeypatch):
    clean_tree(tmp_path)
    write(tmp_path, "pr_github.py", "import pr_github\npr_github.DIFF_LIMIT\n")

    assert run_gate(tmp_path, monkeypatch) == 0


def test_pr_context_importing_a_pipeline_step_fails(tmp_path, monkeypatch, assert_exit_cause):
    clean_tree(tmp_path)
    write(
        tmp_path,
        "pr_context.py",
        "from pr_github_client import REPO_PATTERN\n"
        "import pr_github\n"
        "from pr_plan import build\n"
        "import pr_review\n"
        "from pr_review_response import VERDICTS\n"
        "from pr_risk import classify\n"
        "from pr_apply import apply\n"
        "from pr_publish import publish\n",
    )

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 1)

    for step in (
        "pr_github",
        "pr_plan",
        "pr_review",
        "pr_review_response",
        "pr_risk",
        "pr_apply",
        "pr_publish",
    ):
        assert f"pr_context imports {step}" in err, step
    assert "pr_github_client" not in err


def test_stale_allowlist_entry_fails(tmp_path, monkeypatch, assert_exit_cause):
    clean_tree(tmp_path)

    code = run_gate(tmp_path, monkeypatch, {**ALLOWED, "author_login": "helper"})
    _, err = assert_exit_cause(code, 1)

    assert "author_login: stale allowlist entry" in err


def test_failure_names_modules_and_names_not_file_contents(
    tmp_path, monkeypatch, assert_exit_cause
):
    clean_tree(tmp_path)
    write(tmp_path, "pr_review.py", "from pr_github import DIFF_LIMIT  # SECRET-BODY\n")

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 1)

    assert "SECRET-BODY" not in err


def test_unparseable_module_is_a_read_error(tmp_path, monkeypatch, assert_exit_cause):
    clean_tree(tmp_path)
    write(tmp_path, "pr_review.py", "def broken(:\n")

    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 3)

    assert "pr_review" in err
    assert "def broken" not in err


def test_missing_scripts_directory_is_a_read_error(tmp_path, monkeypatch, assert_exit_cause):
    _, err = assert_exit_cause(run_gate(tmp_path, monkeypatch), 3)

    assert "scripts" in err


def test_unknown_argument_is_a_usage_error(assert_exit_cause):
    _, err = assert_exit_cause(check_pr_context_seam.main(["--bogus"]), 2)

    assert "usage:" in err


def test_help_exits_zero(capsys):
    assert check_pr_context_seam.main(["--help"]) == 0
    assert "exit:" in capsys.readouterr().out


def test_repository_passes(capsys):
    code = check_pr_context_seam.main(["--root", str(REPO_ROOT)])

    assert code == 0, capsys.readouterr().err
