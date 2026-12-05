#!/usr/bin/env python3
"""Flag relative links and anchors in the repository docs that point at nothing.

Run from repo root:
    python3 scripts/check_doc_links.py    # exit 1 when a broken link remains

The docs link to each other instead of restating a fact, so a renamed page or
heading leaves a link that lands nowhere, and GitHub renders it without
complaint. This gate reads the tracked Markdown a reader browses: README.md,
AGENTS.md, GLOSSARY.md, MAINTENANCE.md and docs/**/*.md, minus eval fixtures
(sample inputs, not docs). For every inline Markdown link outside code:

- a relative target must exist, resolved from the linking file as GitHub
  resolves it;
- a `#anchor` on a Markdown target (or a bare `#anchor` on the page itself)
  must match a heading there, slugged as GitHub slugs it, or an explicit
  `<a id="…">` / `<a name="…">` alias.

URLs with a scheme are not fetched, and root-relative targets (`/x`) are
skipped: GitHub resolves them against the repository, the homepage against
the site. Anchors on non-Markdown targets (`file.py#L10`) are not checked.
skills/** has its own gate, check_skill_paths.py. Stdlib-only, matching the
other scripts/check_*.py gates.
"""

from __future__ import annotations

import re
import subprocess
import sys
from functools import cache
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parent.parent

USAGE = """usage: check_doc_links.py [--root DIR] [--help]

Flag relative Markdown links and #anchors in README.md, AGENTS.md, GLOSSARY.md,
MAINTENANCE.md and docs/**/*.md that do not resolve.

  --root DIR  repository root to scan (default: this script's repo)
  --help      show this message

examples:
  python3 scripts/check_doc_links.py
  python3 scripts/check_doc_links.py --root /path/to/checkout

exit: 0 every link resolves | 1 broken links found | 2 usage error
"""

DIRECTION = (
    "point the link at the page's current path and heading; when you rename a "
    'heading that others link to, keep the old anchor as <a id="old-anchor"></a> '
    "above the new heading"
)

ROOT_DOCS = ("README.md", "AGENTS.md", "GLOSSARY.md", "MAINTENANCE.md")
EXCLUDED_PART = "fixtures"

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)+?\1")
INLINE_LINK = re.compile(r"\]\((?P<target><[^>]*>|[^)\s]+)(?:\s+\"[^\"]*\")?\)")
LINK_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(?P<text>.*?)\s*#*\s*$")
EXPLICIT_ANCHOR = re.compile(r"<a\s+(?:id|name)=\"([^\"]+)\"", re.IGNORECASE)
HTML_TAG = re.compile(r"<[^>]+>")
MARKDOWN_LINK_TEXT = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
# GitHub keeps letters, digits, `_`, `-` and spaces, then turns spaces into `-`.
NOT_SLUG = re.compile(r"[^\w\- ]")


def doc_files(root: Path) -> list[Path]:
    """The tracked Markdown this gate reads, relative to `root`."""
    listed = subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell.
        ["git", "-C", str(root), "ls-files", "--", *ROOT_DOCS, "docs/*.md"],  # noqa: S607 -- Git resolves from PATH.
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return [
        root / name
        for name in sorted(listed)
        if EXCLUDED_PART not in Path(name).parts and (root / name).is_file()
    ]


def prose_lines(text: str, *, blank_code_spans: bool = True) -> list[tuple[int, str]]:
    """Numbered lines outside fenced code, with code spans blanked unless asked not to."""
    lines: list[tuple[int, str]] = []
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        opened = FENCE.match(line)
        if fence:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = ""
            continue
        if opened:
            fence = opened.group(1)
            continue
        lines.append((number, CODE_SPAN.sub("``", line) if blank_code_spans else line))
    return lines


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading's text."""
    text = MARKDOWN_LINK_TEXT.sub(r"\1", heading)
    text = HTML_TAG.sub("", text).replace("`", "").strip().lower()
    return NOT_SLUG.sub("", text).replace(" ", "-")


@cache
def anchors(path: Path) -> frozenset[str]:
    """Heading slugs (with GitHub's -1, -2 suffixes) and explicit aliases of a page."""
    found: set[str] = set()
    seen: dict[str, int] = {}
    # Headings keep their code spans: GitHub slugs the text inside them.
    for _, line in prose_lines(path.read_text(encoding="utf-8"), blank_code_spans=False):
        # An alias shown as code, such as `<a id="old-anchor"></a>`, is not one.
        found.update(EXPLICIT_ANCHOR.findall(CODE_SPAN.sub("``", line)))
        heading = HEADING.match(line)
        if not heading:
            continue
        base = slug(heading.group("text"))
        count = seen.get(base, 0)
        seen[base] = count + 1
        found.add(base if count == 0 else f"{base}-{count}")
    return frozenset(found)


def broken_links(path: Path) -> list[tuple[int, str]]:
    """(line number, target) for each relative link in `path` that does not resolve."""
    broken: list[tuple[int, str]] = []
    for number, line in prose_lines(path.read_text(encoding="utf-8")):
        for match in INLINE_LINK.finditer(line):
            target = match.group("target").strip("<>")
            if LINK_SCHEME.match(target) or target.startswith("/"):
                continue
            file_part, _, anchor = target.partition("#")
            linked = (path.parent / unquote(file_part)).resolve() if file_part else path
            if not linked.exists() or (
                anchor
                and linked.suffix == ".md"
                and linked.is_file()
                and unquote(anchor).lower() not in anchors(linked)
            ):
                broken.append((number, target))
    return broken


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        sys.stdout.write(USAGE)
        return 0
    root = REPO_ROOT
    if args[:1] == ["--root"] and len(args) == 2:
        root = Path(args[1]).resolve()
    elif args:
        sys.stderr.write(f"unknown argument: {' '.join(args)}\n{USAGE}")
        return 2
    files = doc_files(root)
    violations = [
        f"{path.relative_to(root)}:{number}: {target}"
        for path in files
        for number, target in broken_links(path)
    ]
    if violations:
        sys.stderr.write(f"broken doc links: {len(violations)} in {len(files)} docs\n")
        for violation in violations:
            sys.stderr.write(f"  - {violation}\n")
        sys.stderr.write(f"\nFix: {DIRECTION}.\n")
        return 1
    print(f"doc links ok ({len(files)} docs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
