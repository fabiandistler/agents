"""Which design smells did this branch add? The one module that knows.

Runs ruff with the design rules of Habit Hooks' python plugin (complexity,
parameter count, function length, broad except) on each Python file the branch
changed since it forked from the default branch. A finding the fork point
already had is dropped, so old debt in a touched file stays quiet; a finding
whose message changed (complexity 14 -> 16) counts as new.

Both sides of the comparison run through the same ruff binary from stdin, so a
ruff upgrade shifts both sides alike. The thresholds (max-complexity, max-args,
max-statements) come from the Python baseline block in instructions/30-python.md
of the repository this script lives in, never from the checked repository's or
a user-level ruff config, so both sides and every project use the same limits.

Nothing here knows how a finding is coached or reported: callers turn the
`Finding` list into guides, exit codes or a check result.
"""

from __future__ import annotations

import ast
import json
import subprocess
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import python_baseline

# Ruff rules of Habit Hooks' python plugin (ruff.jq, 1.5.0). F401 and F841
# stay with lint-on-edit.sh, which already reports them per edit.
SMELL_RULES = ("C901", "PLR0913", "PLR0915", "BLE001")
DEFAULT_BRANCH_REFS = ("origin/HEAD", "origin/main", "main")
OUTSIDE_FUNCTION = "<module>"
# The ruff settings that hold the smell rules' thresholds, as dotted keys of
# the baseline TOML; ruff's --config takes them without the "tool.ruff." prefix.
THRESHOLD_KEYS = (
    "tool.ruff.lint.mccabe.max-complexity",
    "tool.ruff.lint.pylint.max-args",
    "tool.ruff.lint.pylint.max-statements",
)


class DetectionError(Exception):
    """A tool or git state the detection needs is missing; the message says which."""


class NoForkPoint(DetectionError):
    """The checkout has no default branch, or no common history with it."""


@dataclass(frozen=True)
class Finding:
    """One design smell the branch added.

    `function` is the dotted name of the innermost function around the finding
    (`Loader.load`), or OUTSIDE_FUNCTION at module level. It does not move when
    lines above it change, unlike `line`.
    """

    rule: str
    file: str
    function: str
    line: int
    column: int
    message: str


@dataclass(frozen=True)
class PythonChanges:
    """The Python files a branch changed since its fork point."""

    base: str
    # Each changed file maps to its path at base: a renamed file to its old
    # path, so its old findings stay old; an added or untracked file to None.
    path_at_base: dict[str, str | None]


def python_changes(repo: Path) -> PythonChanges:
    """The Python files changed since HEAD left the default branch.

    Raises NoForkPoint when the checkout has no default branch to compare with.
    """
    base = _fork_point(repo)
    status = git(repo, "diff", "--name-status", "-M", "--diff-filter=AMR", base, "--", "*.py")
    untracked = git(repo, "ls-files", "--others", "--exclude-standard", "--", "*.py")
    path_at_base: dict[str, str | None] = dict.fromkeys(untracked.splitlines())
    for line in status.splitlines():
        kind, *paths = line.split("\t")
        path_at_base[paths[-1]] = None if kind == "A" else paths[0]
    return PythonChanges(
        base,
        {path: before for path, before in sorted(path_at_base.items()) if (repo / path).is_file()},
    )


def new_findings(repo: Path, changes: PythonChanges) -> list[Finding]:
    """The design smells in the changed files that the fork point did not have."""
    thresholds = threshold_overrides(python_baseline.CANONICAL)
    found = []
    for path, path_at_base in changes.path_at_base.items():
        source = _head_source(repo, path)
        head = _ruff_findings(repo, path, source, thresholds)
        if not head:
            continue
        base_source = (
            None if path_at_base is None else git(repo, "show", f"{changes.base}:{path_at_base}")
        )
        before = [] if base_source is None else _ruff_findings(repo, path, base_source, thresholds)
        added = _introduced(head, before)
        if added:
            found += _as_findings(path, source, added)
    return found


def current_findings(repo: Path, paths: Iterable[str]) -> list[Finding]:
    """Every design smell in the working-tree version of the paths that exist.

    Old or new, unlike new_findings: a caller that asks whether a smell is still
    there must not have the fork point filter it out.
    """
    thresholds = threshold_overrides(python_baseline.CANONICAL)
    found = []
    for path in paths:
        if not (repo / path).is_file():
            continue
        source = _head_source(repo, path)
        head = _ruff_findings(repo, path, source, thresholds)
        if head:
            found += _as_findings(path, source, head)
    return found


def threshold_overrides(baseline: Path) -> list[str]:
    """Ruff --config arguments that set each THRESHOLD_KEYS value from baseline.

    Raises DetectionError naming the key when the baseline block, its TOML or
    one of the keys is missing; ruff's own defaults never stand in.
    """
    try:
        settings = python_baseline.baseline_toml(baseline)
    except (OSError, ValueError) as error:
        raise DetectionError(f"cannot read the smell thresholds: {error}") from error
    overrides = []
    for key in THRESHOLD_KEYS:
        value = settings
        for part in key.split("."):
            if not isinstance(value, dict) or part not in value:
                raise DetectionError(f"the Python baseline block in {baseline.name} sets no {key}")
            value = value[part]
        if not isinstance(value, int) or isinstance(value, bool):
            raise DetectionError(f"{key} in {baseline.name} must be an integer")
        overrides.append(f"--config={key.removeprefix('tool.ruff.')} = {value}")
    return overrides


def repository_root(start: Path) -> Path:
    """The top-level directory of the git repository around start."""
    return Path(git(start, "rev-parse", "--show-toplevel").strip())


def git(repo: Path, *args: str) -> str:
    completed = run_tool(["git", *args], repo)
    if completed.returncode != 0:
        raise DetectionError(f"git {' '.join(args)} failed: {completed.stderr.strip()}")
    return completed.stdout


def run_tool(argv: list[str], cwd: Path, stdin: str | None = None) -> subprocess.CompletedProcess:
    """argv run in cwd, output captured as UTF-8; the caller reads the exit code."""
    try:
        return subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell
            argv, cwd=cwd, input=stdin, capture_output=True, encoding="utf-8", check=False
        )
    except UnicodeDecodeError as error:
        raise DetectionError(f"{' '.join(argv[:3])} printed output that is not UTF-8") from error


def _fork_point(repo: Path) -> str:
    """The commit where HEAD left the default branch.

    The first ref of DEFAULT_BRANCH_REFS that exists wins, as fetched. A stale
    origin/main gives an older fork point, so findings main gained since the
    last fetch count as new; cloud sessions clone fresh, so this is local only.
    """
    for ref in DEFAULT_BRANCH_REFS:
        exists = run_tool(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], repo)
        if exists.returncode == 0:
            merge_base = run_tool(["git", "merge-base", "HEAD", ref], repo)
            if merge_base.returncode != 0:
                raise NoForkPoint(f"HEAD and {ref} share no history in this checkout")
            return merge_base.stdout.strip()
    raise NoForkPoint(
        f"no default branch to compare against (tried {', '.join(DEFAULT_BRANCH_REFS)})"
    )


def _ruff_findings(repo: Path, path: str, source: str, thresholds: list[str]) -> list[dict]:
    """Ruff's design-rule findings for source, linted as if it lived at path.

    thresholds are the --config arguments of threshold_overrides.
    """
    completed = run_tool(
        [
            "ruff",
            "check",
            "--no-cache",
            "--no-fix",
            "--force-exclude",
            "--output-format=json",
            f"--select={','.join(SMELL_RULES)}",
            *thresholds,
            f"--stdin-filename={path}",
            "-",
        ],
        repo,
        stdin=source,
    )
    if completed.returncode not in (0, 1):
        raise DetectionError(f"ruff failed on {path}: {completed.stderr.strip()}")
    try:
        findings = json.loads(completed.stdout or "[]")
    except json.JSONDecodeError as error:
        raise DetectionError(f"ruff printed no JSON for {path}: {error}") from error
    # Ruff adds invalid-syntax whatever --select says. A syntax error is no
    # design smell, and lint-on-edit.sh already reports it on the edit itself.
    return [finding for finding in findings if finding["code"] in SMELL_RULES]


def _head_source(repo: Path, path: str) -> str:
    try:
        return (repo / path).read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise DetectionError(f"{path} is not UTF-8, so ruff cannot check it") from error


def _introduced(head: list[dict], base: list[dict]) -> list[dict]:
    """Ruff findings in head that base did not have, matched by rule and message.

    Line numbers move with every edit above a function, so they do not take
    part in the match; the message names the function (C901) or the count.
    PLR0913 and PLR0915 messages carry only the count, so removing one
    7-parameter function and adding another in the same file goes uncoached.
    """
    remaining = Counter((finding["code"], finding["message"]) for finding in base)
    new = []
    for finding in head:
        key = (finding["code"], finding["message"])
        if remaining[key]:
            remaining[key] -= 1
        else:
            new.append(finding)
    return new


def _as_findings(path: str, source: str, ruff_findings: list[dict]) -> list[Finding]:
    try:
        spans = list(_function_spans(ast.parse(source)))
    except SyntaxError as error:
        raise DetectionError(
            f"{path} does not parse under this Python, so the function of a finding "
            "in it cannot be named"
        ) from error
    return [
        Finding(
            rule=finding["code"],
            file=path,
            function=_function_at(spans, finding["location"]["row"]),
            line=finding["location"]["row"],
            column=finding["location"]["column"],
            message=finding["message"],
        )
        for finding in ruff_findings
    ]


def _function_spans(node: ast.AST, scope: tuple[str, ...] = ()) -> Iterator[tuple[str, int, int]]:
    """Each function under node as (dotted name, first line, last line)."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            qualified = (*scope, child.name)
            if not isinstance(child, ast.ClassDef):
                # end_lineno is only None on nodes built by hand, never on parsed ones.
                yield ".".join(qualified), child.lineno, child.end_lineno or child.lineno
            yield from _function_spans(child, qualified)
        else:
            yield from _function_spans(child, scope)


def _function_at(spans: list[tuple[str, int, int]], line: int) -> str:
    """The innermost function that holds line; nested spans start later than their parent."""
    around = [span for span in spans if span[1] <= line <= span[2]]
    return max(around, key=lambda span: span[1])[0] if around else OUTSIDE_FUNCTION
