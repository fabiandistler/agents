#!/usr/bin/env python3
"""Keep every published docs URL working: no page or anchor may leave the URL list.

Run from repo root:
    python3 scripts/check_doc_urls.py          # exit 1 when the list and the docs differ
    python3 scripts/check_doc_urls.py --write  # add new URLs to docs/urls.txt

Links into the docs come from outside the repository too: the site, other
repositories, old answers. check_doc_links.py only sees the links inside it, so
a renamed heading breaks every outside link without a failing check. This gate
commits the list of every page and every heading anchor in docs/urls.txt, so a
rename shows up as a diff in review, and compares it with the docs:

- a page or anchor in the list that the docs no longer have fails: keep the old
  page as a stub that links to the new one, or keep the old anchor as
  `<a id="old-anchor"></a>` above its new heading (or its nearest parent
  heading, when the section is gone);
- a page or anchor the list lacks fails until `--write` adds it. `--write`
  never drops a URL, so regenerating cannot hide one that left the docs;
  removing a line from the list is a hand edit a reviewer sees.

It reads the pages and anchors the way check_doc_links.py does, minus the
directories in UNLISTED (only docs/wiki/, for good). Stdlib-only, matching the other
scripts/check_*.py gates.
"""

from __future__ import annotations

import sys
from pathlib import Path

from check_doc_links import anchors, doc_files

REPO_ROOT = Path(__file__).resolve().parent.parent
URL_LIST = Path("docs") / "urls.txt"
HEADER = (
    "# Every published page and page#anchor;"
    " `python3 scripts/check_doc_urls.py --write` adds new ones."
)
# docs/wiki/ stays out for good: it is a historical log ("nothing here describes the
# present"), so a broken link to an old wiki anchor costs less than a --write step in
# every chief-of-staff session that adds a page. ADRs are listed (#1339).
UNLISTED = ("docs/wiki/",)

USAGE = """usage: check_doc_urls.py [--write] [--root DIR] [--help]

Compare docs/urls.txt with the pages and heading anchors of README.md,
AGENTS.md, GLOSSARY.md, MAINTENANCE.md and docs/**/*.md, except docs/wiki/.

  --write     add the docs' new URLs to docs/urls.txt (never drops one)
  --root DIR  repository root (default: this script's repo)
  --help      show this message

examples:
  python3 scripts/check_doc_urls.py
  python3 scripts/check_doc_urls.py --write

exit: 0 list and docs agree (or list written) | 1 they differ | 2 usage error
"""


def published_urls(root: Path) -> list[str]:
    """Every listed page and page#anchor, sorted."""
    urls = []
    for path in doc_files(root):
        page = path.relative_to(root).as_posix()
        if page.startswith(UNLISTED):
            continue
        urls.append(page)
        urls.extend(f"{page}#{anchor}" for anchor in anchors(path))
    return sorted(urls)


def committed_urls(root: Path) -> list[str]:
    list_path = root / URL_LIST
    if not list_path.is_file():
        return []
    lines = list_path.read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def drift(committed: list[str], published: list[str]) -> list[str]:
    """One message per URL that left the docs or is missing from the list."""
    current = set(published)
    listed = set(committed)
    gone = listed - current
    messages = []
    for url in sorted(gone):
        page, _, anchor = url.partition("#")
        if anchor and page in gone:
            continue  # The stub that replaces the page takes its anchors along.
        if anchor:
            messages.append(
                f'{url}: anchor gone; put <a id="{anchor}"></a> above its new heading in {page}'
            )
        else:
            messages.append(f"{url}: page gone; keep it as a stub that links to its new home")
    messages += [f"{url}: not in {URL_LIST}; run --write" for url in sorted(current - listed)]
    return messages


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        sys.stdout.write(USAGE)
        return 0
    write = "--write" in args
    rest = [arg for arg in args if arg != "--write"]
    root = REPO_ROOT
    if rest[:1] == ["--root"] and len(rest) == 2:
        root = Path(rest[1]).resolve()
    elif rest:
        sys.stderr.write(f"unknown argument: {' '.join(rest)}\n{USAGE}")
        return 2
    published = published_urls(root)
    committed = committed_urls(root)
    if write:
        urls = sorted({*committed, *published})
        (root / URL_LIST).write_text("\n".join([HEADER, *urls]) + "\n", encoding="utf-8")
        print(f"wrote {URL_LIST} ({len(urls)} URLs)")
        return 0
    messages = drift(committed, published)
    if messages:
        sys.stderr.write(f"docs URL drift: {len(messages)}\n")
        for message in messages:
            sys.stderr.write(f"  - {message}\n")
        sys.stderr.write(
            "\nA URL that left the docs needs a stub page or an <a id> alias, because links "
            "from outside the repository still use it; never delete it from the list. "
            f"A new URL needs `python3 scripts/check_doc_urls.py --write` and {URL_LIST} "
            "staged.\n"
        )
        return 1
    print(f"doc URLs ok ({len(published)} URLs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
