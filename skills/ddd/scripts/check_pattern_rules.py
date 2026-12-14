#!/usr/bin/env python3
"""Check the ddd pattern rules blocks in a project's root AGENTS.md.

usage: check_pattern_rules.py [-h] REPO_PATH

Reads REPO_PATH/AGENTS.md (read-only) and checks each block between
<!-- BEGIN ddd:<context-slug> --> and <!-- END ddd:<context-slug> -->:
the markers are balanced and use a kebab-case slug, the block has an
"Applies to:" line, and its ADR link (a Markdown link into an adr/
directory) points to an existing file, relative to REPO_PATH.
It does not compare the block text with references/pattern-rules.md.

Exit codes:
  0  no findings (also when AGENTS.md is missing or has no blocks)
  1  findings, one per line on stdout: AGENTS.md:<line>: <finding>
  2  usage error: REPO_PATH is not a directory

examples:
  python3 scripts/check_pattern_rules.py .
  python3 scripts/check_pattern_rules.py ~/dev/billing-service
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MARKER = re.compile(r"<!--\s*(BEGIN|END)\s+ddd:(\S*)\s*-->")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
APPLIES_TO = re.compile(r"^\s*(?:[-*+]\s+)?[*_]*Applies to:")
LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")


def _adr_target(block_lines: list[str]) -> str | None:
    """Return the first link target in the block that lies in an adr/ directory."""
    for line in block_lines:
        for target in LINK_TARGET.findall(line):
            path = target.split("#", 1)[0]
            if "://" in path or not path:
                continue
            if "adr" in (part.lower() for part in Path(path).parts[:-1]):
                return path
    return None


def _check_block(repo: Path, slug: str, begin_line: int, block_lines: list[str]) -> list[str]:
    findings = []
    where = f"AGENTS.md:{begin_line}: ddd:{slug}"
    if not any(APPLIES_TO.match(line) for line in block_lines):
        findings.append(f"{where}: block has no 'Applies to:' line")
    adr = _adr_target(block_lines)
    if adr is None:
        findings.append(f"{where}: block has no link to an ADR under an adr/ directory")
    elif not (repo / adr).is_file():
        findings.append(f"{where}: ADR link does not resolve to a file: {adr}")
    return findings


def find_problems(repo: Path) -> list[str]:
    """Return one finding per problem in REPO/AGENTS.md's ddd blocks."""
    agents_md = repo / "AGENTS.md"
    if not agents_md.is_file():
        return []
    lines = agents_md.read_text(encoding="utf-8").splitlines()
    findings: list[str] = []
    open_block: tuple[str, int] | None = None
    block_lines: list[str] = []
    for number, line in enumerate(lines, start=1):
        marker = MARKER.search(line)
        if marker is None:
            if open_block is not None:
                block_lines.append(line)
            continue
        kind, slug = marker.groups()
        if not SLUG.match(slug):
            findings.append(f"AGENTS.md:{number}: {kind} marker slug is not kebab-case")
            continue
        if kind == "BEGIN":
            if open_block is not None:
                findings.append(
                    f"AGENTS.md:{open_block[1]}: BEGIN ddd:{open_block[0]} "
                    f"has no END before the next BEGIN on line {number}"
                )
            open_block, block_lines = (slug, number), []
            continue
        if open_block is None:
            findings.append(f"AGENTS.md:{number}: END ddd:{slug} has no matching BEGIN")
        elif open_block[0] != slug:
            findings.append(
                f"AGENTS.md:{open_block[1]}: BEGIN ddd:{open_block[0]} "
                f"is closed by END ddd:{slug} on line {number}"
            )
            open_block = None
        else:
            findings.extend(_check_block(repo, slug, open_block[1], block_lines))
            open_block = None
    if open_block is not None:
        findings.append(f"AGENTS.md:{open_block[1]}: BEGIN ddd:{open_block[0]} has no matching END")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n", 2)[0],
        epilog="exit codes: 0 no findings, 1 findings on stdout, 2 usage error",
    )
    parser.add_argument("repo_path", metavar="REPO_PATH", type=Path)
    args = parser.parse_args(argv)
    if not args.repo_path.is_dir():
        print(f"error: REPO_PATH is not a directory: {args.repo_path}", file=sys.stderr)
        return 2
    findings = find_problems(args.repo_path)
    for finding in findings:
        print(finding)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
