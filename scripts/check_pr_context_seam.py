#!/usr/bin/env python3
"""Keep the pr_context seam from eroding.

Run from repo root:
    python3 scripts/check_pr_context_seam.py    # exit 1 when the seam is crossed

``pr_context`` owns the shape of the PR context: fields, vocabularies, caps and
predicates. Two rules protect that, read statically from the imports of the
modules under scripts/ (tests excluded):

- fetcher-import: a module imports a name from ``pr_github`` that is not on
  FETCHER_ALLOWLIST. ``import pr_github`` followed by ``pr_github.NAME`` counts
  as an import of NAME, and so does handing the module object around.
- context-dependency: ``pr_context`` imports the fetcher, the planner, the
  review, the risk policy, the writer or the publish step. Dependencies point
  from the steps to the shape, never back.

An allowlist entry that no module uses any more is reported as stale, so the
exception shrinks when the helpers move. A failing run names the importing
module and the imported name, never file contents. Stdlib-only, matching the
other scripts/check_*.py gates.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

FETCHER = "pr_github"
CONTEXT = "pr_context"

# What other modules may still take from the fetcher. Every entry says why it
# is allowed and what removes it; the stale check fails when the last user is
# gone, so the entry has to leave with it.
FETCHER_ALLOWLIST = {
    # The fetcher's public entry point: callers fetch a context through it, and
    # the shape stays in pr_context. Stays for as long as the fetcher exists.
    "fetch_context": "fetcher entry point; stays",
    # Used by the factory and gate modules (factory_failure, issue_triage).
    # Removed when the helper moves out of the pr_ namespace.
    "author_login": "helper of factory and gate modules; moves out of the pr_ namespace",
    # Used by the factory and gate modules (hand_part_follow_up, retro_gate,
    # rework_gate). Removed when the helper moves out of the pr_ namespace.
    "comment_entry": "helper of factory and gate modules; moves out of the pr_ namespace",
}

# Modules pr_context must not import. A pr_review_* module belongs to the review.
CONTEXT_FORBIDDEN = frozenset(
    {
        FETCHER,
        "pr_github_linked_issues",
        "pr_plan",
        "pr_review",
        "pr_risk",
        "pr_apply",
        "pr_publish",
    }
)
CONTEXT_FORBIDDEN_PREFIXES = ("pr_review_",)

MODULE_OBJECT = "<module object>"

USAGE = """usage: check_pr_context_seam.py [--root DIR] [--help]

Fail when a module under scripts/ imports a name from pr_github.py that is not
on the allowlist (see FETCHER_ALLOWLIST), when pr_context imports the fetcher,
the planner, the review, the risk policy, the writer or the publish step, or
when an allowlist entry has no user left. Test files are not scanned.

  --root DIR  repository root to scan (default: this script's repo)
  --help      show this message

examples:
  python3 scripts/check_pr_context_seam.py
  python3 scripts/check_pr_context_seam.py --root /path/to/checkout

exit: 0 seam intact | 1 seam crossed or stale allowlist entry | 2 usage error
      | 3 scripts/ or a module cannot be read or parsed
"""


def imported_from_fetcher(tree: ast.AST) -> Iterator[str]:
    """The names a module takes from the fetcher; ``MODULE_OBJECT`` for the module itself."""
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == FETCHER and node.level == 0:
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            aliases.update(
                alias.asname or alias.name for alias in node.names if alias.name == FETCHER
            )
    attribute_bases: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in aliases
        ):
            attribute_bases.add(id(node.value))
            yield node.attr
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in aliases and id(node) not in attribute_bases:
            yield MODULE_OBJECT


def imported_modules(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def is_forbidden_for_context(module: str) -> bool:
    return module in CONTEXT_FORBIDDEN or module.startswith(CONTEXT_FORBIDDEN_PREFIXES)


def scanned_modules(scripts: Path) -> list[Path]:
    return sorted(
        path
        for path in scripts.glob("*.py")
        if not path.name.startswith("test_") and path.name != "conftest.py"
    )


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

    scripts = root / "scripts"
    if not scripts.is_dir():
        sys.stderr.write("cannot read scripts/ under the scanned root\n")
        return 3
    violations: list[str] = []
    used_allowlist: set[str] = set()
    modules = scanned_modules(scripts)
    for path in modules:
        module = path.stem
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            sys.stderr.write(f"cannot parse module {module}: {type(exc).__name__}\n")
            return 3
        if module != FETCHER:
            for name in sorted(set(imported_from_fetcher(tree))):
                if name in FETCHER_ALLOWLIST:
                    used_allowlist.add(name)
                else:
                    violations.append(f"{module} imports {name} from {FETCHER}")
        if module == CONTEXT:
            violations.extend(
                f"{CONTEXT} imports {imported}"
                for imported in sorted(set(imported_modules(tree)))
                if is_forbidden_for_context(imported)
            )
    violations.extend(
        f"{name}: stale allowlist entry (no module imports it from {FETCHER}); "
        "delete it from FETCHER_ALLOWLIST"
        for name in sorted(set(FETCHER_ALLOWLIST) - used_allowlist)
    )
    if violations:
        sys.stderr.write(
            f"pr_context seam: {len(violations)} violations in {len(modules)} modules\n"
        )
        for violation in violations:
            sys.stderr.write(f"  - {violation}\n")
        sys.stderr.write(
            "\nFix: import the shape, vocabularies, caps and predicates from pr_context, "
            "and keep pr_context free of the pipeline steps.\n"
        )
        return 1
    print(f"pr_context seam ok ({len(modules)} modules)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
