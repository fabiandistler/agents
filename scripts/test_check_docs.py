"""AGENTS.md stays under the split target; README.md holds the catalogue (#924)."""

from pathlib import Path

import check_docs

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "AGENTS.md"
# scripts/hooks/check-file-tokens.sh names 4000 tokens (bytes / 4) as the split target.
SPLIT_TARGET_BYTES = 4000 * 4


def test_agents_md_is_under_the_split_target():
    assert len(AGENTS.read_bytes()) <= SPLIT_TARGET_BYTES


def test_agents_md_keeps_the_sections_checks_cite():
    text = AGENTS.read_text(encoding="utf-8")
    for heading in ("## Conventions for skill authors\n", "## Scripts an agent runs\n"):
        assert heading in text


def test_agents_md_points_to_the_catalogue_instead_of_copying_it():
    text = AGENTS.read_text(encoding="utf-8")
    assert "](skills/" not in text.split("## Skill catalogue", 1)[1].split("\n## ", 1)[0]
    assert "skills.json" in text
    assert "README.md" in text


def test_check_docs_passes_on_the_repository(capsys):
    assert check_docs.main() == 0
    assert "catalogue in sync" in capsys.readouterr().out


def test_check_docs_reports_a_missing_readme_row(tmp_path, monkeypatch, capsys):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    trimmed = "\n".join(
        line for line in readme.splitlines() if not line.startswith("| `skills/tldr/` |")
    )
    assert trimmed != readme
    stale = tmp_path / "README.md"
    stale.write_text(trimmed, encoding="utf-8")
    monkeypatch.setattr(check_docs, "README", stale)

    assert check_docs.main() == 1
    assert "README.md: missing rows for: tldr" in capsys.readouterr().err


def test_check_docs_reports_a_missing_command_line(tmp_path, monkeypatch, capsys):
    usage = (ROOT / "docs" / "usage.md").read_text(encoding="utf-8")
    trimmed = usage.replace("- `/communication:tldr`\n", "")
    assert trimmed != usage
    stale = tmp_path / "usage.md"
    stale.write_text(trimmed, encoding="utf-8")
    monkeypatch.setattr(check_docs, "USAGE", stale)

    assert check_docs.main() == 1
    assert "docs/usage.md: missing command lines for: /communication:tldr" in (
        capsys.readouterr().err
    )


def test_check_docs_reports_a_command_line_for_an_auto_skill(tmp_path, monkeypatch, capsys):
    usage = (ROOT / "docs" / "usage.md").read_text(encoding="utf-8")
    widened = usage.replace(
        "- `/communication:tldr`\n", "- `/communication:tldr`\n- `/communication:red-team`\n"
    )
    assert widened != usage
    stale = tmp_path / "usage.md"
    stale.write_text(widened, encoding="utf-8")
    monkeypatch.setattr(check_docs, "USAGE", stale)

    assert check_docs.main() == 1
    assert "docs/usage.md: lines for skills that are not commands: /communication:red-team" in (
        capsys.readouterr().err
    )


def test_check_docs_reports_a_row_under_the_wrong_category(tmp_path, monkeypatch, capsys):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    lines = readme.splitlines()
    row = next(line for line in lines if line.startswith("| `skills/tldr/` |"))
    lines.remove(row)
    heading = next(i for i, line in enumerate(lines) if line.endswith("(`personal`)"))
    lines.insert(heading + 1, row)
    moved = tmp_path / "README.md"
    moved.write_text("\n".join(lines), encoding="utf-8")
    monkeypatch.setattr(check_docs, "README", moved)

    assert check_docs.main() == 1
    assert "tldr listed under section `personal`" in capsys.readouterr().err


def test_check_docs_reports_a_configuration_row_drift(tmp_path, monkeypatch, capsys):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    trimmed = "\n".join(
        line for line in readme.splitlines() if not line.startswith("| `--git-hook`")
    )
    renamed = trimmed.replace("| `--dry-run` |", "| `--preview` |")
    assert renamed != readme
    stale = tmp_path / "README.md"
    stale.write_text(renamed, encoding="utf-8")
    monkeypatch.setattr(check_docs, "README", stale)

    assert check_docs.main() == 1
    err = capsys.readouterr().err
    assert "Configuration has no row for: --dry-run, --git-hook" in err
    assert "rows for flags install.sh --help does not list: --preview" in err


def test_invocations_with_unknown_flags_or_checks_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    doc_text = (
        "```sh\n"
        "./install.sh --target=all --instructions --dry-run  # --not-a-flag in a comment\n"
        "./install.sh --target=codex --categories=ai-ml\n"
        "scripts/check_all.sh --only docs,plugins,doc-linx --tail 0\n"
        "```\n"
        "Run `install.sh --help` | `scripts/check_all.sh --skip prek`.\n"
    )
    flags = {
        "install.sh": {"--target", "--instructions", "--dry-run", "--help"},
        "check_all.sh": {"--only", "--skip", "--tail"},
    }
    path = tmp_path / "example.md"
    path.write_text(doc_text, encoding="utf-8")

    errors = check_docs.invocation_errors([path], flags, {"docs", "plugins", "prek"})

    assert errors == [
        "example.md:3: install.sh has no flag --categories",
        "example.md:4: check_all.sh has no check doc-linx",
    ]


def test_help_flags_reads_the_option_column():
    help_text = (
        "Usage:\n  ./install.sh --target=AGENT [options]\n\nOptions:\n"
        "  --target=AGENT   Agent\n  --output FILE|--output=FILE  Write\n"
        "  -h, --help       Show this help\n\nExamples:\n  ./install.sh --target=all\n"
    )
    assert check_docs.help_flags(help_text) == {"--target", "--output", "-h", "--help"}


def test_check_all_selection_with_an_equals_sign_fails(tmp_path, monkeypatch):
    # check_all.sh parses only `--only docs`; `--only=docs` exits 2 with "unknown argument".
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    path = tmp_path / "example.md"
    path.write_text(
        "scripts/check_all.sh --only=docs --skip=prek --skip-passed\n", encoding="utf-8"
    )
    flags = {"install.sh": set(), "check_all.sh": {"--only", "--skip", "--skip-passed"}}

    errors = check_docs.invocation_errors([path], flags, {"docs", "prek"})

    assert errors == [
        "example.md:1: check_all.sh takes --only CHECKS, not --only=",
        "example.md:1: check_all.sh takes --skip CHECKS, not --skip=",
    ]


def test_a_failing_help_command_is_reported_with_its_stderr(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    (tmp_path / "install.sh").write_text("echo 'missing helper' >&2\nexit 3\n", encoding="utf-8")

    assert check_docs.cli_errors() == ["install.sh --help exited 3: missing helper"]


def test_install_flag_values_the_script_rejects_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    path = tmp_path / "example.md"
    path.write_text(
        "./install.sh --target=codex --env=coding --category=architecture,all\n"
        "./install.sh --target=claude-code --env=desktop --category=ai-ml,design\n"
        "./install.sh --target=... --category=<name>  # placeholders pass\n",
        encoding="utf-8",
    )
    values = check_docs.help_values(
        "Usage:\n  ./install.sh --target=claude|codex|opencode|all|detected [options]\n"
        "Options:\n  --env=coding|chat|all        Filter skills\n"
    )

    errors = check_docs.install_value_errors([path], values)

    assert errors == [
        "example.md:2: install.sh --target= takes no value claude-code",
        "example.md:2: install.sh --env= takes no value desktop",
        "example.md:2: install.sh --category= takes no value design",
    ]


def test_python_script_commands_need_the_script_and_its_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "build_site.py").write_text(
        'parser.add_argument("--output")\nparser.add_argument("--dry-run")\n', encoding="utf-8"
    )
    path = tmp_path / "example.md"
    path.write_text(
        "Run `python3 scripts/build_site.py --output _site --dry-run`.\n"
        "Run `python3 scripts/build_site.py --out _site`.\n"
        "Run `python3 scripts/build_sites.py`.\n"
        "A skill calls `python3 scripts/tool.py <repo-path>`.\n",
        encoding="utf-8",
    )

    errors = check_docs.python_script_errors([path])

    assert errors == [
        "example.md:2: scripts/build_site.py has no flag --out",
        "example.md:3: no script scripts/build_sites.py",
    ]


GLOSSARY_OVERVIEW = """# Glossary

<a id="skill"></a>

## Skills and distribution

How skills reach a runtime. See [skills.md](docs/glossary/skills.md): Skill,
Manifest (`skills.json`), Check / CI gate.

## Software factory

See [factory.md](docs/glossary/factory.md): Forge, Run.
"""


def write_glossary(root, overview, topics):
    (root / "GLOSSARY.md").write_text(overview, encoding="utf-8")
    (root / "docs" / "glossary").mkdir(parents=True)
    for name, headings in topics.items():
        body = "".join(f"\n## {heading}\n\nText.\n" for heading in headings)
        (root / "docs" / "glossary" / name).write_text(f"# Topic\n{body}", encoding="utf-8")


def test_glossary_overview_matching_the_topic_headings_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    write_glossary(
        tmp_path,
        GLOSSARY_OVERVIEW,
        {
            "skills.md": ["Skill", "Manifest (`skills.json`)", "Check / CI gate"],
            "factory.md": ["Run", "Forge"],
        },
    )

    assert check_docs.glossary_overview_errors() == []


def test_glossary_overview_drift_from_the_topic_headings_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    write_glossary(
        tmp_path,
        GLOSSARY_OVERVIEW,
        {
            "skills.md": ["Skill", "Manifest (`skills.json`)", "Check / CI gate", "Refresh"],
            "factory.md": ["Forge"],
        },
    )

    assert check_docs.glossary_overview_errors() == [
        "GLOSSARY.md: the factory.md list names terms with no heading there: Run",
        "GLOSSARY.md: the skills.md list lacks the headings: Refresh",
    ]


def test_a_topic_file_without_an_overview_list_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "REPO_ROOT", tmp_path)
    write_glossary(
        tmp_path,
        GLOSSARY_OVERVIEW,
        {
            "skills.md": ["Skill", "Manifest (`skills.json`)", "Check / CI gate"],
            "factory.md": ["Forge", "Run"],
            "extra.md": ["Thing"],
        },
    )

    assert check_docs.glossary_overview_errors() == [
        "GLOSSARY.md: no term list links docs/glossary/extra.md"
    ]
