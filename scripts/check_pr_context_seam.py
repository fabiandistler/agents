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
    attributes: list[ast.Attribute] = []
    names: list[ast.Name] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == FETCHER and node.level == 0:
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            aliases.update(
                alias.asname or alias.name for alias in node.names if alias.name == FETCHER
            )
        elif isinstance(node, ast.Attribute):
            attributes.append(node)
        elif isinstance(node, ast.Name):
            names.append(node)
    # An alias can be bound after a use that the walk meets first, so the uses
    # are resolved once the walk is done.
    attribute_bases = set()
    for attribute in attributes:
        if isinstance(attribute.value, ast.Name) and attribute.value.id in aliases:
            attribute_bases.add(id(attribute.value))
            yield attribute.attr
    for name in names:
        if name.id in aliases and id(name) not in attribute_bases:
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


class UnreadableSource(Exception):
    """The scripts/ directory or one of its modules cannot be read or parsed."""


def scan_module(module: str, tree: ast.AST) -> tuple[list[str], set[str]]:
    """The seam violations of one module, and the allowlist entries it uses."""
    violations: list[str] = []
    used_allowlist: set[str] = set()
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
    return violations, used_allowlist


def scan_scripts(scripts: Path) -> tuple[list[str], int]:
    """Every violation under ``scripts`` (stale allowlist entries included) and the module count."""
    if not scripts.is_dir():
        raise UnreadableSource("cannot read scripts/ under the scanned root")
    violations: list[str] = []
    used_allowlist: set[str] = set()
    modules = scanned_modules(scripts)
    for path in modules:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            raise UnreadableSource(
                f"cannot parse module {path.stem}: {type(exc).__name__}"
            ) from exc
        module_violations, module_allowlist = scan_module(path.stem, tree)
        violations.extend(module_violations)
        used_allowlist |= module_allowlist
    violations.extend(
        f"{name}: stale allowlist entry (no module imports it from {FETCHER}); "
        "delete it from FETCHER_ALLOWLIST"
        for name in sorted(set(FETCHER_ALLOWLIST) - used_allowlist)
    )
    return violations, len(modules)


def report(violations: list[str], module_count: int) -> int:
    """Write the outcome and return the exit code."""
    if not violations:
        sys.stdout.write(f"pr_context seam ok ({module_count} modules)\n")
        return 0
    sys.stderr.write(f"pr_context seam: {len(violations)} violations in {module_count} modules\n")
    for violation in violations:
        sys.stderr.write(f"  - {violation}\n")
    sys.stderr.write(
        "\nFix: import the shape, vocabularies, caps and predicates from pr_context, "
        "and keep pr_context free of the pipeline steps.\n"
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--help" in args or "-h" in args:
        sys.stdout.write(USAGE)
        return 0
    if not args:
        root = REPO_ROOT
    elif args[0] == "--root" and len(args) == 2:
        root = Path(args[1]).resolve()
    else:
        sys.stderr.write(f"unknown argument: {' '.join(args)}\n{USAGE}")
        return 2
    try:
        violations, module_count = scan_scripts(root / "scripts")
    except UnreadableSource as exc:
        sys.stderr.write(f"{exc}\n")
        return 3
    return report(violations, module_count)


if __name__ == "__main__":
    sys.exit(main())
