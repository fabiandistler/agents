"""Run check_requirements.py as a subprocess on the fixtures; never import it."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("check_requirements.py")
FIXTURES = Path(__file__).with_name("fixtures")
TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "requirements.md"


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
            [
                "REQ-001\tquality-unmeasured\tAnforderung",
                "REQ-001\tquality-unmeasured\tAkzeptanz",
                # Digits of IDs, standards, laws and dates are no measured value.
                "REQ-003\tquality-unmeasured\tStatement",
                "REQ-003\tquality-unmeasured\tAcceptance",
            ],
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


@pytest.mark.parametrize("variant", ["German", "English"])
def test_an_entry_with_the_template_labels_has_every_field(variant, tmp_path):
    section = TEMPLATE.read_text(encoding="utf-8").split(f"## {variant}\n", 1)[1]
    block = section.split("```markdown\n", 1)[1].split("```", 1)[0]
    labels = re.findall(r"^- ([^:]+):", block, re.MULTILINE)
    requirements = tmp_path / "requirements.md"
    fields = "".join(f"- {label}: x\n" for label in labels)
    requirements.write_text(f"### REQ-001 Template\n\n{fields}", encoding="utf-8")

    run = check(requirements)

    # "x" is no known ID, so the optional dependency label shows up as read, too.
    assert run.stdout == "REQ-001\tunknown-dependency\tx\n"


def test_the_short_path_requires_only_statement_acceptance_source_and_status(
    tmp_path, assert_exit_cause
):
    stdout, _ = assert_exit_cause(check(FIXTURES / "short_path.md"), 1)
    # REQ-001 lacks kind, rationale and priority and passes; REQ-002 lacks a source.
    assert stdout.splitlines() == ["REQ-002\tmissing-field\tSource"]
    full_path = tmp_path / "requirements.md"
    full_path.write_text(
        (FIXTURES / "short_path.md").read_text(encoding="utf-8").replace("Path: short\n", ""),
        encoding="utf-8",
    )
    stdout, _ = assert_exit_cause(check(full_path), 1)
    assert "REQ-001\tmissing-field\tKind" in stdout.splitlines()


def test_the_german_short_path_marker_is_read_too(tmp_path):
    german = tmp_path / "requirements.md"
    german.write_text(
        "# Anforderungen: Export\n\nWeg: kurz\n\n### REQ-001 CSV-Export\n\n"
        "- Anforderung: Als Buchhalterin möchte ich die Rechnungsliste als CSV exportieren.\n"
        "- Akzeptanz: Gegeben seien 12 Rechnungen, wenn ich exportiere, "
        "dann hat die Datei 12 Zeilen.\n"
        "- Quelle: Sam Ortiz, Chat, 2026-12-10\n"
        "- Status: vorgeschlagen\n",
        encoding="utf-8",
    )
    run = check(german)
    assert (run.returncode, run.stdout) == (0, ""), run.stderr


def test_a_pflichtenheft_is_checked_like_a_requirements_file(assert_exit_cause):
    # Entries sit in the outline's chapters; A-002 is listed only in its own appendix.
    stdout, stderr = assert_exit_cause(check(FIXTURES / "pflichtenheft.md"), 1)

    assert stdout.splitlines() == ["REQ-002\tmissing-field\tAkzeptanz"]
    assert stderr == "findings: 1\n"


def test_a_pflichtenheft_ignores_the_short_path_marker(tmp_path, assert_exit_cause):
    text = (FIXTURES / "pflichtenheft.md").read_text(encoding="utf-8")
    title, rest = text.split("\n", 1)
    # REQ-001 loses its kind, which the short path would let pass.
    rest = rest.replace("- Art: funktional\n", "", 1)
    marked = tmp_path / "pflichtenheft.md"
    marked.write_text(f"{title}\n\nWeg: kurz\n{rest}", encoding="utf-8")

    stdout, _ = assert_exit_cause(check(marked), 1)

    assert "REQ-001\tmissing-field\tArt" in stdout.splitlines()


def test_stories_of_an_epic_are_checked_at_a_path_outside_the_repository(tmp_path):
    # Each story's ID is its epic's ID plus a number; no README lies next to the file.
    stories = shutil.copy(FIXTURES / "stories.md", tmp_path / "stories.md")

    run = check(stories)

    assert (run.returncode, run.stdout) == (0, ""), run.stderr


def test_assumptions_without_a_readme_next_to_the_file_are_unknown(tmp_path, assert_exit_cause):
    requirements = shutil.copy(FIXTURES / "clean.md", tmp_path / "requirements.md")

    stdout, _ = assert_exit_cause(check(requirements), 1)

    assert stdout == "REQ-001\tunknown-dependency\tA-001 (no README.md next to the file)\n"


def empty_entries(tmp_path):
    """Write eight entries without fields: 56 missing-field findings, more than one page."""
    requirements = tmp_path / "requirements.md"
    requirements.write_text("".join(f"### REQ-{n:03} Empty\n\n" for n in range(1, 9)), "utf-8")
    return requirements


def test_the_findings_on_stdout_are_bounded_and_the_offset_shows_the_rest(
    tmp_path, assert_exit_cause
):
    requirements = empty_entries(tmp_path)

    first, first_note = assert_exit_cause(check(requirements), 1)
    rest, rest_note = assert_exit_cause(check(requirements, "--offset", 50), 1)

    assert len(first.splitlines()) == 50
    assert first_note == "findings: 56, shown 1-50; --offset 50 or --output FILE for the rest\n"
    assert rest.splitlines() == [
        f"REQ-008\tmissing-field\t{label}"
        for label in ("Statement", "Acceptance", "Rationale", "Source", "Status", "Priority")
    ]
    assert rest_note == "findings: 56, shown 51-56\n"


def test_output_writes_every_finding_to_the_file(tmp_path, assert_exit_cause):
    requirements = empty_entries(tmp_path)
    report = tmp_path / "findings.tsv"

    stdout, stderr = assert_exit_cause(check(requirements, "--output", report), 1)

    assert stdout == ""
    assert stderr == f"findings: 56, written to {report}\n"
    lines = report.read_text(encoding="utf-8").splitlines()
    assert (len(lines), lines[0]) == (56, "REQ-001\tmissing-field\tKind")


def test_an_unwritable_output_names_its_cause(tmp_path, assert_exit_cause):
    report = tmp_path / "missing" / "findings.tsv"

    _, stderr = assert_exit_cause(check(FIXTURES / "clean.md", "--output", report), 3)

    assert stderr.startswith(f"error: cannot write {report}")


def test_help_is_short_and_names_the_exit_codes():
    run = check("--help")
    assert run.returncode == 0, run.stderr
    assert len(run.stdout.splitlines()) <= 25
    assert "exit codes" in run.stdout


@pytest.mark.parametrize(
    ("args", "code", "cause"),
    [
        ([], 2, "the following arguments are required: FILE"),
        (["--offset", "-1", FIXTURES / "clean.md"], 2, "--offset: must be 0 or more"),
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
