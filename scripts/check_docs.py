#!/usr/bin/env python3
"""Verify the hand-maintained skill catalogue, command list, CLI flags and glossary overview.

Run from repo root:
    python3 scripts/check_docs.py    # exit 1 on any drift

The "when to use" catalogue is written by hand in README.md
(`## Skill catalogue`), rows like `| `skills/<name>/` | … |`. AGENTS.md
only points there and to `skills.json` (#924).

The rows are intentionally phrased differently from the auto-generated
`skills.json` summaries, so this guard does not touch the prose. It only
checks that the table covers exactly the current skill set, each skill under
the section of its category — catching the common mistake of adding,
renaming, or removing a skill and forgetting the table.

The command list in docs/usage.md (`## Command skills`), lines like
`- `/<category>:<name>``, gets the same check both ways: every command skill
has a line, and every line names a command skill.

The `install.sh` flags get two checks against `./install.sh --help`, the
source of truth the README names:

- the README Configuration table (`## Configuration`, rows like
  `| `--flag…` | … |`) has exactly one row per option the help lists
  (`--help` aside), both ways;
- every `install.sh` and `check_all.sh` invocation in the docs a reader
  follows (README.md, AGENTS.md, GLOSSARY.md, MAINTENANCE.md and docs/**/*.md,
  minus the dated records in docs/adr/ and docs/wiki/ and eval fixtures) uses
  only flags the script's help lists, and every check named after
  `check_all.sh --only` or `--skip` is one `check_all.sh --list` prints and
  follows a space, not `=`, which check_all.sh rejects. An invocation is the
  rest of its line, up to a backtick, `#`, `|` or `)`. A help or list command
  that exits non-zero is one error with its stderr;
- every literal value of an `install.sh` flag in those docs is one the script
  accepts: a value `--help` enumerates (`--target=`, `--env=`), or a
  catalogue category or `all` for each name in `--category=`.

Every `python3 scripts/<name>.py` command in the same docs names a script that
exists, and each of its flags appears quoted in that script's source.

The overview in GLOSSARY.md lists, after each link to a topic file under
docs/glossary/ (`See [x.md](docs/glossary/x.md): Term, Term.`), the terms that
file defines. Each list names exactly the `## ` headings of its file, in any
order, and every topic file has a list.

The current skill set and each skill's category come from `skills.json` via
`catalogue.py`, not from crawling `skills/`, so a stale manifest makes this
check answer from stale metadata. Run `python3 scripts/build_manifest.py`
first; CI gates it with `build_manifest.py --check` before this check runs.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from catalogue import CATEGORIES, SkillEntry, load_catalogue

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"
USAGE = REPO_ROOT / "docs" / "usage.md"

README_ROW = re.compile(r"^\| `skills/([a-z0-9-]+)/` \| (.*) \|$")
# Category sections look like: ### Architecture & design (`architecture`)
SECTION_HEADING = re.compile(r"^### .+ \(`([a-z0-9-]+)`\)$")
# Command list lines look like: - `/workflow:release-pr`
COMMAND_LINE = re.compile(r"^- `(/[a-z0-9-]+:[a-z0-9-]+)`$")
# Configuration table rows look like: | `--env=coding\|chat\|all` | `all` | … |
FLAG_ROW = re.compile(r"^\| `(--[a-z][a-z-]*)")
# A help option line: two-space indent, then the flag column.
HELP_OPTION = re.compile(r"^  (-[a-z], )?(--[a-z][a-z-]*)")
FLAG = re.compile(r"(?<![\w-])--?[a-z][a-z-]*")
INVOCATION = re.compile(r"(?<![\w-])(install\.sh|check_all\.sh)\b([^`#|)\n]*)")
CHECK_SELECTION = re.compile(r"--(?:only|skip) ([a-z0-9,-]+)")
# check_all.sh parses only the space form; `--only=docs` exits 2.
SELECTION_EQUALS = re.compile(r"(--(?:only|skip))=")
# A value list in --help, such as `--env=coding|chat|all`.
HELP_VALUES = re.compile(r"(--[a-z][a-z-]*)=([a-z]+(?:\|[a-z]+)+)")
# A literal value in the docs; placeholders such as `--target=...` or
# `--category=<name>` do not match.
FLAG_VALUE = re.compile(r"(?<![\w-])(--[a-z][a-z-]*)=([a-z][a-z0-9,-]*)")
# --help says `--category=NAME[,NAME...]`; install.sh checks each name against
# its own copy of catalogue.CATEGORIES and also accepts `all`.
CATEGORY_VALUES = {*CATEGORIES, "all"}
PYTHON_SCRIPT = re.compile(r"(?<![\w./-])python3 (scripts/[a-z0-9_]+\.py)\b([^`#|)\n]*)")
# AGENTS.md shows how a skill calls its own bundled script; the path is
# relative to the installed skill, not to this repo.
SKILL_RELATIVE_EXAMPLES = {"scripts/tool.py"}
DOC_ROOT_FILES = ("README.md", "AGENTS.md", "GLOSSARY.md", "MAINTENANCE.md")
# Records keep the flags of their day; fixtures are sample inputs.
DATED_DOC_PARTS = ("docs/adr/", "docs/wiki/", "/fixtures/")
# An overview term list: the topic-file link, a colon, comma-separated terms
# up to the full stop that ends the paragraph.
GLOSSARY_TERM_LIST = re.compile(r"\]\(docs/glossary/([a-z0-9-]+\.md)\): (.+)\.$")
TOPIC_HEADING = re.compile(r"^## (.+)$", re.MULTILINE)


def parse_table(path: Path, pattern: re.Pattern[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Return (skill -> description, skill -> category of enclosing section)."""
    rows: dict[str, str] = {}
    sections: dict[str, str] = {}
    current = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        h = SECTION_HEADING.match(line)
        if h:
            current = h.group(1)
            continue
        m = pattern.match(line)
        if m:
            rows[m.group(1)] = m.group(2).strip()
            sections[m.group(1)] = current
    return rows, sections


def report(label: str, skills: set[str], rows: dict[str, str]) -> list[str]:
    errors = []
    listed = set(rows)
    missing = skills - listed
    unknown = listed - skills
    if missing:
        errors.append(f"{label}: missing rows for: {', '.join(sorted(missing))}")
    if unknown:
        errors.append(f"{label}: rows for unknown skills: {', '.join(sorted(unknown))}")
    return errors


def command_list_errors(catalogued: list[SkillEntry]) -> list[str]:
    """Compare the Claude command names in docs/usage.md with the command skills."""
    commands = {f"/{entry.category}:{entry.name}" for entry in catalogued if entry.is_command}
    listed = {
        match[1]
        for line in USAGE.read_text(encoding="utf-8").splitlines()
        if (match := COMMAND_LINE.match(line))
    }
    errors = []
    if missing := commands - listed:
        errors.append(f"docs/usage.md: missing command lines for: {', '.join(sorted(missing))}")
    if unknown := listed - commands:
        errors.append(
            "docs/usage.md: lines for skills that are not commands: " + ", ".join(sorted(unknown))
        )
    return errors


def script_output(*command: str) -> str:
    """Stdout of a repository script run with bash, from the repo root."""
    return subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell.
        ["bash", *command],  # noqa: S607 -- Bash resolves from PATH.
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def help_flags(help_text: str) -> set[str]:
    """Every flag in the option column of a script's --help text (-h included)."""
    flags: set[str] = set()
    for line in help_text.splitlines():
        if match := HELP_OPTION.match(line):
            flags.update(f for f in (match.group(1), match.group(2)) if f)
    return {flag.rstrip(", ") for flag in flags}


def help_values(help_text: str) -> dict[str, set[str]]:
    """The values a script's --help enumerates per flag, as in `--env=coding|chat|all`."""
    values: dict[str, set[str]] = {}
    for flag, alternatives in HELP_VALUES.findall(help_text):
        values.setdefault(flag, set()).update(alternatives.split("|"))
    return values


def configuration_table_errors(install_flags: set[str]) -> list[str]:
    """Compare the README Configuration rows with the options of install.sh --help."""
    section = README.read_text(encoding="utf-8").split("\n## Configuration\n", 1)[-1]
    section = section.split("\n## ", 1)[0]
    rows = {m.group(1) for line in section.splitlines() if (m := FLAG_ROW.match(line))}
    options = {flag for flag in install_flags if flag.startswith("--")} - {"--help"}
    errors = []
    if missing := options - rows:
        errors.append(f"README.md: Configuration has no row for: {', '.join(sorted(missing))}")
    if unknown := rows - options:
        errors.append(
            "README.md: Configuration rows for flags install.sh --help does not list: "
            + ", ".join(sorted(unknown))
        )
    return errors


def doc_files() -> list[Path]:
    listed = subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell.
        ["git", "-C", str(REPO_ROOT), "ls-files", "--", *DOC_ROOT_FILES, "docs/*.md"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return [
        REPO_ROOT / name
        for name in sorted(listed)
        if not any(part in f"/{name}" for part in DATED_DOC_PARTS)
    ]


def selection_errors(where: str, rest: str, checks: set[str]) -> list[str]:
    """`--only`/`--skip` in one check_all.sh invocation: the space form, known checks."""
    errors = [
        f"{where}: check_all.sh takes {flag} CHECKS, not {flag}="
        for flag in SELECTION_EQUALS.findall(rest)
    ]
    for selection in CHECK_SELECTION.findall(rest):
        errors += [
            f"{where}: check_all.sh has no check {name}"
            for name in selection.split(",")
            if name and name not in checks
        ]
    return errors


def invocation_errors(docs: list[Path], flags: dict[str, set[str]], checks: set[str]) -> list[str]:
    """Flags and check names in documented invocations that the scripts do not accept."""
    errors = []
    for path in docs:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for match in INVOCATION.finditer(line):
                script, rest = match.group(1), match.group(2)
                where = f"{path.relative_to(REPO_ROOT)}:{number}"
                for flag in FLAG.findall(rest):
                    if flag not in flags[script]:
                        errors.append(f"{where}: {script} has no flag {flag}")
                if script == "check_all.sh":
                    errors += selection_errors(where, rest, checks)
    return errors


def install_value_errors(docs: list[Path], values: dict[str, set[str]]) -> list[str]:
    """Literal values of install.sh flags in the docs that install.sh rejects."""
    errors = []
    for path in docs:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for match in INVOCATION.finditer(line):
                if match.group(1) != "install.sh":
                    continue
                where = f"{path.relative_to(REPO_ROOT)}:{number}"
                for flag, value in FLAG_VALUE.findall(match.group(2)):
                    if flag == "--category":
                        allowed, given = CATEGORY_VALUES, value.split(",")
                    elif flag in values:
                        allowed, given = values[flag], [value]
                    else:
                        continue
                    errors += [
                        f"{where}: install.sh {flag}= takes no value {name}"
                        for name in given
                        if name and name not in allowed
                    ]
    return errors


def python_script_errors(docs: list[Path]) -> list[str]:
    """`python3 scripts/<name>.py` commands whose script or flags do not exist.

    A flag counts as defined when the script's source holds it as a quoted
    string, as argparse's add_argument does; running each script's --help would
    run the scripts that have none.
    """
    errors = []
    for path in docs:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for match in PYTHON_SCRIPT.finditer(line):
                script, rest = match.group(1), match.group(2)
                if script in SKILL_RELATIVE_EXAMPLES:
                    continue
                where = f"{path.relative_to(REPO_ROOT)}:{number}"
                source = REPO_ROOT / script
                if not source.is_file():
                    errors.append(f"{where}: no script {script}")
                    continue
                text = source.read_text(encoding="utf-8")
                errors += [
                    f"{where}: {script} has no flag {flag}"
                    for flag in FLAG.findall(rest)
                    if f'"{flag}"' not in text and f"'{flag}'" not in text
                ]
    return errors


def glossary_overview_errors() -> list[str]:
    """Term lists in GLOSSARY.md that differ from the `## ` headings of their topic file."""
    overview = (REPO_ROOT / "GLOSSARY.md").read_text(encoding="utf-8")
    listed = {
        match[1]: set(match[2].split(", "))
        for paragraph in overview.split("\n\n")
        if (match := GLOSSARY_TERM_LIST.search(" ".join(paragraph.split())))
    }
    errors = []
    for topic in sorted((REPO_ROOT / "docs" / "glossary").glob("*.md")):
        if topic.name not in listed:
            errors.append(f"GLOSSARY.md: no term list links docs/glossary/{topic.name}")
            continue
        headings = set(TOPIC_HEADING.findall(topic.read_text(encoding="utf-8")))
        if missing := headings - listed[topic.name]:
            errors.append(
                f"GLOSSARY.md: the {topic.name} list lacks the headings: "
                + ", ".join(sorted(missing))
            )
        if unknown := listed[topic.name] - headings:
            errors.append(
                f"GLOSSARY.md: the {topic.name} list names terms with no heading there: "
                + ", ".join(sorted(unknown))
            )
    return errors


def cli_errors() -> list[str]:
    try:
        install_help = script_output("install.sh", "--help")
        install_flags = help_flags(install_help)
        flags = {
            "install.sh": install_flags,
            "check_all.sh": help_flags(script_output("scripts/check_all.sh", "--help")),
        }
        checks = {
            line.split("\t", 1)[0]
            for line in script_output("scripts/check_all.sh", "--list").splitlines()
        }
    except subprocess.CalledProcessError as failed:
        command = " ".join(failed.cmd[1:])
        return [f"{command} exited {failed.returncode}: {failed.stderr.strip()}"]
    docs = doc_files()
    return (
        configuration_table_errors(install_flags)
        + invocation_errors(docs, flags, checks)
        + install_value_errors(docs, help_values(install_help))
        + python_script_errors(docs)
    )


def main() -> int:
    # Router skills (activation: router) are per-category infrastructure, not a
    # distinct capability, so they carry no "when to use" catalogue row; their
    # members are listed individually as usual.
    catalogued = [entry for entry in load_catalogue() if not entry.is_router]
    skills = {entry.name for entry in catalogued}
    categories = {entry.name: entry.category for entry in catalogued}
    readme, readme_sections = parse_table(README, README_ROW)

    errors = report("README.md", skills, readme)
    for name, section in sorted(readme_sections.items()):
        want = categories.get(name)
        if want is not None and section != want:
            errors.append(
                f"README.md: {name} listed under section `{section or '(none)'}` "
                f"but its SKILL.md says category: {want}"
            )
    errors += command_list_errors(catalogued)
    errors += cli_errors()
    errors += glossary_overview_errors()

    if errors:
        sys.stderr.write("docs drift detected:\n")
        for e in errors:
            sys.stderr.write(f"  - {e}\n")
        sys.stderr.write(
            "\nUpdate the table in README.md (## Skill catalogue) so it lists "
            "every skill under the section of its category, and the list in "
            "docs/usage.md (## Command skills) so it names every command skill. "
            "For a flag or check name, match the docs to the script's --help and "
            "check_all.sh --list, and give each install.sh option one README "
            "Configuration row. Keep each GLOSSARY.md term list equal to the ## "
            "headings of its docs/glossary/ file.\n"
        )
        return 1

    print(f"catalogue in sync ({len(skills)} skills)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
