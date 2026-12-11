#!/usr/bin/env python3
"""Review stage 1: check the REQ-nnn entries of a requirements file or Pflichtenheft.

Reads the German or English field labels of assets/requirements.md. Stdlib only; Python 3.9+.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import NamedTuple

# Exit 2 is argparse's own usage error.
EXIT_OK, EXIT_FINDINGS, EXIT_IO, EXIT_WORD_LIST, EXIT_NO_ENTRIES = 0, 1, 3, 4, 5
VAGUE_WORDS = Path(__file__).resolve().parent.parent / "assets" / "vague_words.json"
# An agent's harness cuts long output silently; 50 short lines stay far below that.
SHOWN = 50

# In the template's order, so missing-field findings come in the order the fields appear.
FIELDS = {
    "kind": ("Art", "Kind"),
    "statement": ("Anforderung", "Statement"),
    "acceptance": ("Akzeptanz", "Acceptance"),
    "rationale": ("Begründung", "Rationale"),
    "source": ("Quelle", "Source"),
    "status": ("Status", "Status"),
    "priority": ("Priorität", "Priority"),
    "depends_on": ("Hängt ab von", "Depends on"),
}
REQUIRED = [key for key in FIELDS if key != "depends_on"]
# A requirements file written on the short path says so in a line of its own; it keeps
# these fields. A Pflichtenheft is a contract document and always needs every field.
PFLICHTENHEFT = "pflichtenheft.md"
SHORT_PATH = re.compile(r"^(?:Weg: kurz|Path: short)[ \t]*$", re.MULTILINE)
REQUIRED_SHORT = ["statement", "acceptance", "source", "status"]
LABEL_KEYS = {label: key for key, labels in FIELDS.items() for label in labels}
GERMAN_ONLY = {de for de, en in FIELDS.values() if de != en}

HEADING = re.compile(r"^#{1,6}\s")
# A story drafted for an epic appends a number to the epic's ID: REQ-005.1.
ENTRY_HEADING = re.compile(r"^#{1,6}\s+(REQ-\d+(?:\.\d+)?)\b")
FIELD_LINE = re.compile(r"^- ([^:]+):(.*)$")
CONTINUATION = re.compile(r"^\s+\S")
ASSUMPTION_LINE = re.compile(r"^\s*[-*]\s+(A-\d+)\b", re.MULTILINE)
CONFIRMED = re.compile(r"^(?:bestätigt|confirmed)\b", re.IGNORECASE)
NAME_AND_DATE = re.compile(r"\(\s*[^,()\s][^,()]*,\s*\d{4}-\d{2}-\d{2}\s*\)$")
QUALITY = re.compile(r"^(?:qualität|quality)\b", re.IGNORECASE)
# A digit followed by a unit: a percent sign or a word ("1 s", "95 %", "3 Fehlversuche").
MEASURED = re.compile(r"\d\s?(?:%|[^\W\d_])")
# Digits that name something instead of measuring it, removed before MEASURED looks.
DESIGNATION = re.compile(
    r"""
    \b(?:REQ|A|CR)-\d+(?:\.\d+)?\b                         # REQ-002, REQ-005.1, A-001
    | \b(?:ISO|IEC|IEEE|DIN|EN)(?:[\s/]+(?:ISO|IEC|IEEE|DIN|EN))*
      \s*\d+(?:[-:.]\d+|\s\d{3}(?!\d))*                     # DIN EN ISO 9241-110, EN 301 549
    | (?:§+|\bArt\.|\bArti(?:cle|kel)\b)\s*\d+\w*
      (?:\s+(?:Abs\.|Satz|Nr\.)\s*\d+\w*)*                  # § 201 Abs. 1, Art. 32
    | \b\d{4}-\d{2}-\d{2}\b                                 # 2026-12-01
    """,
    re.VERBOSE,
)
BINDING_MODAL = re.compile(r"\b(?:muss|shall)\b", re.IGNORECASE)

HELP_EPILOG = """\
Findings go to stdout, at most 50, one per line, tab-separated: requirement ID,
rule, detail. Rules: missing-field, duplicate-id, confirmation-incomplete,
quality-unmeasured, vague-word, several-binding-modals, unknown-dependency.
A-nnn dependencies resolve against A-nnn list items in FILE and its README.md.
"Path: short" / "Weg: kurz" (not in pflichtenheft.md): statement, acceptance, source, status.

examples, run from the skill directory:
  python3 scripts/check_requirements.py ~/project/docs/requirements/requirements.md
  python3 scripts/check_requirements.py --offset 50 ~/project/docs/requirements/pflichtenheft.md

exit codes: 0 no findings, 1 findings (count on stderr), 2 usage error,
  3 FILE or its README.md unreadable, or --output unwritable,
  4 assets/vague_words.json missing or malformed, 5 no REQ-nnn entry headings in FILE"""


class Language(Enum):
    """A label language; its value is the label's position in FIELDS."""

    GERMAN = 0
    ENGLISH = 1


class Finding(NamedTuple):
    req_id: str
    rule: str
    detail: str


class UnreadableFile(Exception):
    """FILE or the README next to it cannot be read as UTF-8 text."""


class WordListError(ValueError):
    """assets/vague_words.json is missing, unreadable or malformed."""


@dataclass
class Entry:
    req_id: str
    line: int
    fields: dict[str, str] = field(default_factory=dict)
    # Findings quote the entry's own label, which differs per entry in a mixed-language file.
    labels: dict[str, str] = field(default_factory=dict)


def main() -> int:
    args = build_parser().parse_args()
    try:
        vague = load_vague_words(VAGUE_WORDS)
    except WordListError as exc:
        sys.stderr.write(f"error: {VAGUE_WORDS.name}: {exc}\n")
        return EXIT_WORD_LIST
    try:
        text = read_utf8(args.file)
        entries, language = parse_entries(text)
        assumptions, readme_missing = known_assumptions(args.file, text)
    except UnreadableFile as exc:
        sys.stderr.write(f"error: {exc}\n")
        return EXIT_IO
    if not entries:
        sys.stderr.write(f"error: no REQ-nnn entry headings in {args.file.name}\n")
        return EXIT_NO_ENTRIES
    short_path = args.file.name != PFLICHTENHEFT and SHORT_PATH.search(text)
    required = REQUIRED_SHORT if short_path else REQUIRED
    required_labels = {key: FIELDS[key][language.value] for key in required}
    findings = check_entries(entries, required_labels, vague, assumptions, readme_missing)
    return report(findings, args.offset, args.output)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check the requirement entries of a requirements file or Pflichtenheft.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("file", type=Path, metavar="FILE", help="the requirements file")
    parser.add_argument(
        "--offset", type=offset, default=0, metavar="N", help="skip the first N findings"
    )
    parser.add_argument(
        "--output", type=Path, metavar="FILE", help="write every finding to FILE, not stdout"
    )
    return parser


def report(findings: list[Finding], skipped: int, output: Path | None) -> int:
    """Write the findings after the skipped ones, and their count on stderr."""
    lines = ["\t".join(finding) + "\n" for finding in findings[skipped:]]
    if output is None:
        shown = lines[:SHOWN]
        sys.stdout.write("".join(shown))
        note = page_note(len(findings), skipped, len(shown))
    else:
        try:
            output.write_text("".join(lines), encoding="utf-8")
        except OSError as exc:
            sys.stderr.write(f"error: cannot write {output}: {exc}\n")
            return EXIT_IO
        note = f", written to {output}"
    if not findings:
        return EXIT_OK
    sys.stderr.write(f"findings: {len(findings)}{note}\n")
    return EXIT_FINDINGS


def check_entries(
    entries: list[Entry],
    required_labels: dict[str, str],
    vague: re.Pattern[str],
    assumptions: set[str],
    readme_missing: bool,
) -> list[Finding]:
    """Run every rule on every entry, in file order."""
    known = {entry.req_id for entry in entries} | assumptions
    findings: list[Finding] = []
    seen: set[str] = set()
    for entry in entries:
        if entry.req_id in seen:
            findings.append(Finding(entry.req_id, "duplicate-id", f"line {entry.line}"))
        seen.add(entry.req_id)
        findings.extend(missing_fields(entry, required_labels))
        findings.extend(incomplete_confirmation(entry))
        findings.extend(unmeasured_quality(entry))
        findings.extend(several_binding_modals(entry))
        findings.extend(vague_words(entry, vague))
        findings.extend(unknown_dependencies(entry, known, readme_missing))
    return findings


def parse_entries(text: str) -> tuple[list[Entry], Language]:
    """Split the text into entries by their REQ heading; return them and the label language."""
    entries: list[Entry] = []
    entry: Entry | None = None
    key: str | None = None
    language = Language.ENGLISH
    for number, line in enumerate(text.splitlines(), start=1):
        if HEADING.match(line):
            heading = ENTRY_HEADING.match(line)
            entry = Entry(heading.group(1), number) if heading else None
            entries.extend([entry] if entry else [])
            key = None
            continue
        field_line = FIELD_LINE.match(line)
        if entry and field_line and field_line.group(1) in LABEL_KEYS:
            key = LABEL_KEYS[field_line.group(1)]
            entry.fields[key] = field_line.group(2).strip()
            entry.labels[key] = field_line.group(1)
            language = Language.GERMAN if field_line.group(1) in GERMAN_ONLY else language
        elif entry and key and CONTINUATION.match(line):
            entry.fields[key] += "\n" + line.strip()
        else:
            key = None
    return entries, language


def known_assumptions(path: Path, text: str) -> tuple[set[str], bool]:
    """Return the A-nnn IDs listed in the file and in the README next to it.

    The file's own list is a Pflichtenheft's assumptions chapter. The flag is True when
    there is no README, so an unknown A-nnn can say why.
    """
    listed = set(ASSUMPTION_LINE.findall(text))
    readme = path.parent / "README.md"
    if not readme.is_file():
        return listed, True
    return listed | set(ASSUMPTION_LINE.findall(read_utf8(readme))), False


def offset(value: str) -> int:
    if not value.isdigit():
        raise argparse.ArgumentTypeError("must be 0 or more")
    return int(value)


def page_note(total: int, skipped: int, shown: int) -> str:
    """Say which findings stdout holds, and how to get the rest."""
    if skipped == 0 and shown == total:
        return ""
    note = f", shown {skipped + 1}-{skipped + shown}" if shown else f", none after {skipped}"
    if skipped + shown < total:
        note += f"; --offset {skipped + shown} or --output FILE for the rest"
    return note


def read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise UnreadableFile(f"cannot read {path.name}: {exc}") from exc


def missing_fields(entry: Entry, required_labels: dict[str, str]) -> Iterator[Finding]:
    """Name each required field the entry lacks, by its label in the file's language."""
    for key, label in required_labels.items():
        if not entry.fields.get(key):
            yield Finding(entry.req_id, "missing-field", label)


def incomplete_confirmation(entry: Entry) -> Iterator[Finding]:
    status = entry.fields.get("status", "")
    if CONFIRMED.match(status) and not NAME_AND_DATE.search(status):
        yield Finding(entry.req_id, "confirmation-incomplete", "Status needs (name, YYYY-MM-DD)")


def unmeasured_quality(entry: Entry) -> Iterator[Finding]:
    if not QUALITY.match(entry.fields.get("kind", "")):
        return
    for key in ("statement", "acceptance"):
        text = entry.fields.get(key)
        if text and not MEASURED.search(DESIGNATION.sub(" ", text)):
            yield Finding(entry.req_id, "quality-unmeasured", entry.labels[key])


def several_binding_modals(entry: Entry) -> Iterator[Finding]:
    if len(BINDING_MODAL.findall(entry.fields.get("statement", ""))) > 1:
        yield Finding(entry.req_id, "several-binding-modals", entry.labels["statement"])


def vague_words(entry: Entry, vague: re.Pattern[str]) -> Iterator[Finding]:
    for key in ("statement", "acceptance"):
        reported: set[str] = set()
        for match in vague.finditer(entry.fields.get(key, "")):
            if match.group(0).casefold() not in reported:
                reported.add(match.group(0).casefold())
                yield Finding(entry.req_id, "vague-word", f"{entry.labels[key]}: {match.group(0)}")


def unknown_dependencies(entry: Entry, known: set[str], readme_missing: bool) -> Iterator[Finding]:
    targets = (target.strip() for target in entry.fields.get("depends_on", "").split(","))
    for target in targets:
        if target and target not in known:
            no_readme = readme_missing and target.startswith("A-")
            note = " (no README.md next to the file)" if no_readme else ""
            yield Finding(entry.req_id, "unknown-dependency", target + note)


def load_vague_words(path: Path) -> re.Pattern[str]:
    """Compile every list in the data file into one case-insensitive pattern."""
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WordListError(f"cannot read: {exc}") from exc
    words = spec.get("words") if isinstance(spec, dict) else None
    if not isinstance(words, dict) or not words or not all(map(is_word_list, words.values())):
        raise WordListError("'words' must map each language to a non-empty list of words")
    patterns = {word_pattern(word) for word_list in words.values() for word in word_list}
    return re.compile("|".join(sorted(patterns, key=len, reverse=True)), re.IGNORECASE)


def is_word_list(word_list: object) -> bool:
    if not isinstance(word_list, list) or not word_list:
        return False
    return all(isinstance(word, str) and word.strip() for word in word_list)


def word_pattern(word: str) -> str:
    """Match the word or phrase whole; a trailing * also matches longer words."""
    body = r"\s+".join(re.escape(part) for part in word.removesuffix("*").split())
    tail = r"\w*" if word.endswith("*") else ""
    return rf"(?<!\w){body}{tail}(?!\w)"


if __name__ == "__main__":
    sys.exit(main())
