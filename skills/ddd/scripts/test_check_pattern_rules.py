import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("check_pattern_rules.py")

ADR = "docs/adr/0001-billing-pattern.md"


def run_checker(*args):
    return subprocess.run(  # noqa: S603 -- test invokes its own script with argv, no shell.
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def block(slug="billing", applies_to=True, adr=ADR):
    lines = [f"<!-- BEGIN ddd:{slug} -->"]
    if applies_to:
        lines.append("Applies to: `R/billing/**`")
    if adr is not None:
        lines.append(f"Pattern: Domain Model ([ADR]({adr})).")
    lines += ["", "- **Name code after the ubiquitous language.**", f"<!-- END ddd:{slug} -->"]
    return "\n".join(lines)


def make_repo(tmp_path, agents_md, adrs=(ADR,)):
    for adr in adrs:
        (tmp_path / adr).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / adr).write_text("# ADR\n")
    if agents_md is not None:
        (tmp_path / "AGENTS.md").write_text(agents_md)
    return tmp_path


def test_clean_block_has_no_findings(tmp_path):
    repo = make_repo(tmp_path, "# Agents\n\n" + block() + "\n\n" + block("invoicing") + "\n")
    proc = run_checker(repo)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_agents_md_without_blocks_has_no_findings(tmp_path):
    repo = make_repo(tmp_path, "# Agents\n\nNo DDD here.\n")
    proc = run_checker(repo)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_missing_agents_md_has_no_findings(tmp_path):
    proc = run_checker(make_repo(tmp_path, None))
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_begin_without_end_is_reported(tmp_path):
    text = block().rsplit("\n", 1)[0]
    proc = run_checker(make_repo(tmp_path, text + "\n"))
    assert proc.returncode == 1
    assert proc.stdout == "AGENTS.md:1: BEGIN ddd:billing has no matching END\n"


def test_end_without_begin_is_reported(tmp_path):
    proc = run_checker(make_repo(tmp_path, "# Agents\n<!-- END ddd:billing -->\n"))
    assert proc.returncode == 1
    assert proc.stdout == "AGENTS.md:2: END ddd:billing has no matching BEGIN\n"


def test_mismatched_end_slug_is_reported(tmp_path):
    text = block().replace("END ddd:billing", "END ddd:invoicing")
    proc = run_checker(make_repo(tmp_path, text + "\n"))
    assert proc.returncode == 1
    assert "BEGIN ddd:billing is closed by END ddd:invoicing" in proc.stdout


def test_nested_begin_is_reported(tmp_path):
    text = block().rsplit("\n", 1)[0] + "\n" + block("invoicing")
    proc = run_checker(make_repo(tmp_path, text + "\n"))
    assert proc.returncode == 1
    assert proc.stdout.startswith("AGENTS.md:1: BEGIN ddd:billing has no END before the next BEGIN")


def test_non_kebab_case_slug_is_reported(tmp_path):
    proc = run_checker(make_repo(tmp_path, block("Billing_Context") + "\n"))
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == [
        "AGENTS.md:1: BEGIN marker slug is not kebab-case",
        "AGENTS.md:6: END marker slug is not kebab-case",
    ]


def test_block_without_applies_to_is_reported(tmp_path):
    proc = run_checker(make_repo(tmp_path, block(applies_to=False) + "\n"))
    assert proc.returncode == 1
    assert proc.stdout == "AGENTS.md:1: ddd:billing: block has no 'Applies to:' line\n"


def test_bold_applies_to_line_counts(tmp_path):
    text = block().replace("Applies to:", "**Applies to:**")
    proc = run_checker(make_repo(tmp_path, text + "\n"))
    assert proc.returncode == 0


def test_dangling_adr_link_is_reported(tmp_path):
    repo = make_repo(tmp_path, block(adr="docs/adr/0002-missing.md") + "\n")
    proc = run_checker(repo)
    assert proc.returncode == 1
    assert proc.stdout == (
        "AGENTS.md:1: ddd:billing: ADR link does not resolve to a file: docs/adr/0002-missing.md\n"
    )


def test_block_without_adr_link_is_reported(tmp_path):
    proc = run_checker(make_repo(tmp_path, block(adr=None) + "\n"))
    assert proc.returncode == 1
    assert "block has no link to an ADR" in proc.stdout


def test_adr_link_with_anchor_resolves(tmp_path):
    proc = run_checker(make_repo(tmp_path, block(adr=ADR + "#decision") + "\n"))
    assert proc.returncode == 0


def test_findings_are_one_per_line(tmp_path):
    text = block(applies_to=False, adr="docs/adr/9999-gone.md")
    proc = run_checker(make_repo(tmp_path, text + "\n"))
    assert proc.returncode == 1
    assert len(proc.stdout.splitlines()) == 2


def test_repo_path_not_a_directory_is_2(tmp_path, assert_exit_cause):
    proc = run_checker(tmp_path / "missing")
    stdout, stderr = assert_exit_cause(proc, 2)
    assert stdout == ""
    assert "REPO_PATH is not a directory" in stderr


def test_help_documents_exit_codes():
    proc = run_checker("--help")
    assert proc.returncode == 0
    assert "exit codes" in proc.stdout
