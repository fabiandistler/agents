"""Run check_requirements.py as a subprocess on the fixtures; never import it."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("check_requirements.py")
FIXTURES = Path(__file__).with_name("fixtures")


def check(*args, script=SCRIPT):
    return subprocess.run(  # noqa: S603 -- test invokes its own script with argv, no shell.
        [sys.executable, str(script), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_clean_file_has_no_findings():
    run = check(FIXTURES / "clean.md")
    assert (run.returncode, run.stdout) == (0, ""), run.stderr


@pytest.mark.parametrize(
    ("fixture", "findings"),
    [
        (
            "missing_field.md",
            ["REQ-001\tmissing-field\tRationale", "REQ-001\tmissing-field\tSource"],
        ),
        ("duplicate_id.md", ["REQ-001\tduplicate-id\tline 11"]),
        (
            "confirmation.md",
            [
                "REQ-001\tconfirmation-incomplete\tStatus needs (name, YYYY-MM-DD)",
                "REQ-002\tconfirmation-incomplete\tStatus needs (name, YYYY-MM-DD)",
            ],
        ),
        (
            "quality.md",
            ["REQ-001\tquality-unmeasured\tAnforderung", "REQ-001\tquality-unmeasured\tAkzeptanz"],
        ),
        (
            "modals.md",
            [
                "REQ-001\tseveral-binding-modals\tAnforderung",
                "REQ-002\tseveral-binding-modals\tStatement",
            ],
        ),
        (
            "vague_words.md",
            [
                "REQ-001\tvague-word\tAnforderung: benutzerfreundliche",
                "REQ-001\tvague-word\tAkzeptanz: easy",
                "REQ-001\tvague-word\tAkzeptanz: schnell",
            ],
        ),
        (
            "dependencies.md",
            ["REQ-001\tunknown-dependency\tREQ-009", "REQ-001\tunknown-dependency\tA-009"],
        ),
    ],
)
def test_each_rule_reports_its_findings(fixture, findings, assert_exit_cause):
    stdout, stderr = assert_exit_cause(check(FIXTURES / fixture), 1)
    assert stdout.splitlines() == findings
    assert stderr == f"findings: {len(findings)}\n"


def test_a_pflichtenheft_is_checked_like_a_requirements_file(assert_exit_cause):
    # Entries sit in the outline's chapters; A-002 is listed only in its own appendix.
    stdout, stderr = assert_exit_cause(check(FIXTURES / "pflichtenheft.md"), 1)

    assert stdout.splitlines() == ["REQ-002\tmissing-field\tAkzeptanz"]
    assert stderr == "findings: 1\n"


def test_assumptions_without_a_readme_next_to_the_file_are_unknown(tmp_path, assert_exit_cause):
    requirements = shutil.copy(FIXTURES / "clean.md", tmp_path / "requirements.md")

    stdout, _ = assert_exit_cause(check(requirements), 1)

    assert stdout == "REQ-001\tunknown-dependency\tA-001 (no README.md next to the file)\n"


def test_help_is_short_and_names_the_exit_codes():
    run = check("--help")
    assert run.returncode == 0, run.stderr
    assert len(run.stdout.splitlines()) <= 25
    assert "exit codes" in run.stdout


@pytest.mark.parametrize(
    ("args", "code", "cause"),
    [
        ([], 2, "the following arguments are required: FILE"),
        ([FIXTURES / "missing.md"], 3, "error: cannot read missing.md"),
        ([FIXTURES / "README.md"], 5, "error: no REQ-nnn entry headings in README.md"),
    ],
)
def test_each_exit_code_names_its_cause(args, code, cause, assert_exit_cause):
    _, stderr = assert_exit_cause(check(*args), code)
    assert cause in stderr


def test_a_malformed_vague_word_list_names_its_cause(tmp_path, assert_exit_cause):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "assets").mkdir()
    script = Path(shutil.copy(SCRIPT, tmp_path / "scripts"))
    (tmp_path / "assets" / "vague_words.json").write_text('{"words": ["fast"]}', encoding="utf-8")

    stdout, stderr = assert_exit_cause(check(FIXTURES / "clean.md", script=script), 4)

    assert stderr.startswith("error: vague_words.json: ")
    assert stdout == ""
