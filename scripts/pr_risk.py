#!/usr/bin/env python3
"""Deterministic risk policy for pull requests.

The policy is a pure function over the context produced by ``pr_github.py``.
It classifies every changed path, lets a small edit to the Markdown of an
unprotected skill count as low (ADR-0025), applies size, deletion, rename,
binary and metadata escalations, and emits one JSON decision. The result is a
floor: a later review may raise the risk, never lower it.
"""

from __future__ import annotations

import os
import re
import sys
from typing import TypeGuard

import pr_cli
import pr_github
import pr_github_client
from pr_context import Finding, check_context, is_line_count, is_nonempty_string
from pr_risk_skills import SKILL_NAME, SKILL_SCRIPT_DIR, small_skill_edits

SCHEMA_VERSION = 1

LOW = "low"
MEDIUM = "medium"
HIGH = "high"

RISK_ORDER = {LOW: 0, MEDIUM: 1, HIGH: 2}

# The rest of a path under a low prefix: a `.md` file name and no component
# that starts with a dot.
PLAIN_MARKDOWN = r"(?:[^./][^/]*/)*[^./][^/]*\.md$"

# Instruction files agents load wherever they sit, besides SKILL.md.
OTHER_INSTRUCTION_FILES = r"(?:AGENTS|CLAUDE)[^/]*\.md|GEMINI\.md"

# A small edit to one of these may be low (ADR-0025, pr_risk_skills): plain
# Markdown in a skill directory, outside any scripts/ directory, that is no
# agent instruction file other than SKILL.md. Group 1 is the skill.
SKILL_MARKDOWN = re.compile(
    rf"^skills/({SKILL_NAME.pattern})/"
    rf"(?!{SKILL_SCRIPT_DIR})"
    rf"(?!(?:[^/]+/)*(?:{OTHER_INSTRUCTION_FILES})$)" + PLAIN_MARKDOWN
)

# Ordered most-specific first. When several rules match one path, the highest
# risk wins; among equal risks the first rule supplies the reason label.
PATH_RULES = (
    # The triage automation is always high, whatever else matches.
    (
        re.compile(r"^scripts/(?:pr_merge_guard|merge_guard_hook|release_label_guard)\.py$"),
        HIGH,
        "guard-script",
    ),
    (re.compile(r"^scripts/(?:secret_read_guard|secret_paths)\.py$"), HIGH, "guard-script"),
    (re.compile(r"^plugins/(?:merge-guard|secret-guard)(?:/|$)"), HIGH, "guard-script"),
    (
        re.compile(r"^scripts/(?:pr_|test_pr_|issue_triage|test_issue_triage)"),
        HIGH,
        "triage-automation",
    ),
    # Workflows, installer, gates, build scripts and their hooks.
    (re.compile(r"^\.github/"), HIGH, "workflow"),
    (re.compile(r"^install\.sh$"), HIGH, "installer"),
    (re.compile(r"^scripts/check_[^/]*$"), HIGH, "gate-script"),
    (re.compile(r"^scripts/quick_validate\.py$"), HIGH, "gate-script"),
    (re.compile(r"^scripts/require_python\.sh$"), HIGH, "gate-script"),
    (re.compile(r"^scripts/catalogue\.py$"), HIGH, "gate-script"),
    # Gate helpers: imported by a check script, or run as a check_all.sh check.
    (
        re.compile(
            r"^scripts/(?:skill_frontmatter|instruction_fragments|vendoring"
            r"|vendor_repo_maintenance)\.py$"
        ),
        HIGH,
        "gate-script",
    ),
    (re.compile(r"^scripts/build_[^/]*\.py$"), HIGH, "build-script"),
    (re.compile(r"^scripts/opencode/"), HIGH, "hook-script"),
    (re.compile(r"^scripts/hooks/"), HIGH, "hook-script"),
    (re.compile(r"^scripts/python_init_context\.py$"), HIGH, "hook-script"),
    (re.compile(r"^scripts/install/"), HIGH, "installer"),
    (re.compile(r"^scripts/plugin_agents\.py$"), HIGH, "installer"),
    (re.compile(r"^plugins/[^/]+/hooks/"), HIGH, "hook-settings"),
    # Configuration and dependency pins.
    (re.compile(r"^\.claude/settings\.json$"), HIGH, "hook-settings"),
    (re.compile(r"^\.pre-commit-config\.yaml$"), HIGH, "hook-settings"),
    (re.compile(r"^conftest\.py$"), HIGH, "test-config"),
    (
        re.compile(r"^(?:ruff\.toml|pyrightconfig\.json|ty\.toml|\.shellcheckrc)$"),
        HIGH,
        "lint-config",
    ),
    (re.compile(r"^(?:pyproject\.toml|\.gitattributes|\.gitignore)$"), HIGH, "project-config"),
    # Release files: merging a change to VERSION tags and releases (ADR-0034),
    # so a release PR waits for a human merge. CHANGELOG.md stays high too
    # until a decision lowers a changelog-only follow-up (issue #1357).
    (re.compile(r"^VERSION$"), HIGH, "release"),
    (re.compile(r"^CHANGELOG\.md$"), HIGH, "changelog"),
    (
        re.compile(r"(?:^|/)[^/]*\.requirements\.txt$|^(?:package|package-lock)\.json$"),
        HIGH,
        "dependency-pins",
    ),
    # Pinned Bats submodules and the lock of the vendored maintenance scanner.
    (re.compile(r"^(?:\.gitmodules$|test/bats/|vendor/)"), HIGH, "dependency-pins"),
    # Medium: skills, instructions, agent docs, mirror, tests and support code.
    (
        re.compile(r"^plugins/(?![^/]+/hooks/)(?!(?:merge-guard|secret-guard)/)"),
        MEDIUM,
        "plugins",
    ),
    (re.compile(r"^\.claude-plugin/"), MEDIUM, "plugins"),
    (re.compile(r"^\.claude/"), MEDIUM, "claude-mirror"),
    (re.compile(r"^skills/"), MEDIUM, "skills"),
    (re.compile(r"^instructions/"), MEDIUM, "instructions"),
    # Agent sessions read the factory docs before they change a factory task.
    (re.compile(r"^docs/(?:agents|factory)/"), MEDIUM, "agent-docs"),
    # Agents load these as instructions wherever they sit: a nested
    # .claude/skills/<name>/SKILL.md, AGENTS.override.md, CLAUDE.local.md.
    (
        re.compile(rf"(?:^|/)(?:SKILL\.md|{OTHER_INSTRUCTION_FILES})$"),
        MEDIUM,
        "agent-docs",
    ),
    # Declined ideas that the triage agent checks new requests against.
    (re.compile(r"^\.out-of-scope/"), MEDIUM, "agent-docs"),
    # README.md and the ADRs state repository policy, such as the merge rule.
    (re.compile(r"^README\.md$"), MEDIUM, "policy-docs"),
    (re.compile(r"^docs/adr/"), MEDIUM, "adr"),
    (re.compile(r"^skills\.json$"), MEDIUM, "catalogue"),
    (re.compile(r"^scripts/test_[^/]*\.py$"), MEDIUM, "tests"),
    (re.compile(r"^scripts/test_install\.sh$"), MEDIUM, "tests"),
    (re.compile(r"^scripts/fixtures/"), MEDIUM, "tests"),
    (re.compile(r"^test/(?!bats/)"), MEDIUM, "tests"),
    # Non-gate scripts. The maintenance scanner is vendored; its lock is a pin.
    (
        re.compile(
            r"^scripts/(?:vendor_mattpocock_skills\.py|skill_audit_select\.py"
            r"|maintenance-scan(?:-update-automation|-mutation)?\.sh|maintenance-new-deps\.py|maintenance-r-advisories\.py)$"
        ),
        MEDIUM,
        "scripts",
    ),
    (re.compile(rf"^maintenance/(?!reports/|runs/{PLAIN_MARKDOWN})"), MEDIUM, "maintenance"),
    # Low: documentation and generated reports, as plain Markdown only. Any
    # other file there, or one under a dot-directory such as a nested .claude/,
    # matches no rule and is high (medium in runs/); an instruction file name above
    # is medium.
    (re.compile(r"^(?:MAINTENANCE|GLOSSARY)\.md$"), LOW, "docs"),
    (re.compile(r"^docs/(?!agents/|adr/|factory/)" + PLAIN_MARKDOWN), LOW, "docs"),
    (re.compile(r"^maintenance/(?:reports|runs)/" + PLAIN_MARKDOWN), LOW, "maintenance-reports"),
)


# Reach paths (issue #1199): a change here reaches every later run, every
# installation or the review itself. A `concerns` or `block` verdict on one
# keeps `pr-review/verdict` red until the maintainer adds `human:released`
# (pr_verdict_status.py). This is the one list of them.
REACH_PATHS = (
    re.compile(r"^\.github/workflows/"),
    re.compile(r"^scripts/pr_review_prompt\.md$"),
    re.compile(r"^scripts/pr_risk\.py$"),
    re.compile(r"^install\.sh$"),
    re.compile(r"^scripts/install/"),
    re.compile(r"^instructions/"),
    re.compile(r"^plugins/(?:merge-guard|secret-guard)(?:/|$)"),
    re.compile(
        r"^scripts/(?:pr_merge_guard|merge_guard_hook|release_label_guard"
        r"|secret_read_guard|secret_paths)\.py$"
    ),
    # The opencode adapters run those guards; one that no longer calls its
    # guard turns the guard off. A new guard adapter in scripts/opencode/
    # must be added here and to _is_critical_deletion.
    re.compile(r"^scripts/opencode/(?:pr-merge-guard|secret-read-guard)\.js$"),
    re.compile(r"^scripts/check_[^/]*$"),
)


def is_reach_path(path: str) -> bool:
    """Whether ``path`` is on the reach list (``REACH_PATHS``)."""
    return any(pattern.search(path) for pattern in REACH_PATHS)


def _reach_paths(entries: list[dict]) -> list[str]:
    """The changed reach paths, sorted; a rename counts its old path too."""
    paths = set()
    for entry in entries:
        for path in (entry["path"], entry.get("renamed_from")):
            if isinstance(path, str) and is_reach_path(path):
                paths.add(path)
    return sorted(paths)


def _classify_path(path: str) -> tuple[str, str]:
    """Return the risk and reason label of the strongest matching path rule."""
    best_risk = None
    best_label = "unknown"
    for pattern, risk, label in PATH_RULES:
        if not pattern.search(path):
            continue
        if best_risk is None or RISK_ORDER[risk] > RISK_ORDER[best_risk]:
            best_risk = risk
            best_label = label
    if best_risk is None:
        return HIGH, "unknown"
    return best_risk, best_label


# Findings of the shared check whose whole path fixes the reason.
_FIXED_FINDING_REASONS: dict[tuple[str | int, ...], str] = {
    ("diff_status",): "unreadable-diff: diff_status is not recognised",
    ("fork",): "unreadable-metadata: fork is not a boolean",
    ("draft",): "unreadable-metadata: draft is not a boolean",
}


def _finding_reason(finding: Finding, files: object) -> str:
    """The high-risk reason for one finding of the shared context check.

    ``files`` is the context's file list as read, to tell a missing list from
    one of the wrong type.
    """
    if finding.path in _FIXED_FINDING_REASONS:
        return _FIXED_FINDING_REASONS[finding.path]
    if finding.path[0] == "files":
        return _file_finding_reason(finding.path[1:], files)
    return f"unreadable-context: {finding}"


def _file_finding_reason(path_in_files: tuple[str | int, ...], files: object) -> str:
    """The reason for a finding inside ``files``: the list itself or one entry."""
    if not path_in_files:
        problem = "is missing or null" if files is None else "is not a list"
        return f"unreadable-file-list: files {problem}"
    index, *field = path_in_files
    if not field or field[0] == "path":
        return f"unreadable-file-list: entry at index {index} has no path"
    return f"unreadable-file-list: entry at index {index} has a malformed {field[0]}"


def _has_path(entry: object) -> TypeGuard[dict]:
    return isinstance(entry, dict) and is_nonempty_string(entry.get("path"))


def raise_risk(current: str, candidate: str) -> str:
    """The higher of two risks; a risk is only ever raised, never lowered."""
    return candidate if RISK_ORDER[candidate] > RISK_ORDER[current] else current


def _line_count(entry: dict, field: str) -> int:
    """The count, or 0 for a malformed one, which already made the result high."""
    value = entry.get(field)
    return value if is_line_count(value) else 0


def _is_critical_deletion(path: str) -> bool:
    guarded_prefixes = (
        "skills/",
        ".github/workflows/",
        "plugins/merge-guard/",
        "plugins/secret-guard/",
    )
    guarded_files = {
        "install.sh",
        "scripts/pr_merge_guard.py",
        "scripts/release_label_guard.py",
        "scripts/merge_guard_hook.py",
        "scripts/secret_read_guard.py",
        "scripts/secret_paths.py",
        # The guards' opencode adapters, as in REACH_PATHS.
        "scripts/opencode/pr-merge-guard.js",
        "scripts/opencode/secret-read-guard.js",
    }
    return path.startswith(guarded_prefixes) or path in guarded_files


# Each escalation is a reason and the lowest risk it forces; LOW only notes.
Escalation = tuple[str, str]


def _path_escalations(entries: list[dict], low_skill_paths: frozenset[str]) -> list[Escalation]:
    escalations = []
    for entry in entries:
        path = entry["path"]
        path_risk, label = _classify_path(path)
        # The skill rule lowers medium only; a high rule always wins.
        if path in low_skill_paths and path_risk == MEDIUM:
            path_risk, label = LOW, "small-skill-edit"
        escalations.append((f"{label}: {path}", path_risk))
    return escalations


def _skill_edit_candidates(entries: list[dict]) -> list[tuple[dict, str]]:
    """Each file a small skill edit may lower to low, with its skill's name."""
    matches = [(entry, SKILL_MARKDOWN.match(entry["path"])) for entry in entries]
    return [(entry, match.group(1)) for entry, match in matches if match is not None]


def _size_escalations(entries: list[dict], changed_lines: int) -> list[Escalation]:
    escalations = []
    if changed_lines > 1000:
        escalations.append((f"size: {changed_lines} changed lines > 1000", HIGH))
    elif changed_lines > 300:
        escalations.append((f"size: {changed_lines} changed lines > 300", MEDIUM))
    if len(entries) > 50:
        escalations.append((f"count: {len(entries)} files > 50", HIGH))
    elif len(entries) > 20:
        escalations.append((f"count: {len(entries)} files > 20", MEDIUM))
    return escalations


def _entry_escalations(entry: dict) -> list[Escalation]:
    """Deletion, rename and binary escalations of one changed file."""
    path = entry["path"]
    status = entry.get("status")
    escalations = []
    if status == "removed":
        if _is_critical_deletion(path):
            escalations.append((f"critical-deletion: {path}", HIGH))
        else:
            escalations.append((f"deletion: {path}", MEDIUM))
    if status == "renamed" or entry.get("renamed_from"):
        renamed_from = entry.get("renamed_from")
        label = f"rename: {renamed_from} -> {path}" if renamed_from else f"rename: {path}"
        escalations.append((label, MEDIUM))
    if entry.get("binary") is True:
        escalations.append((f"binary: {path}", HIGH))
    return escalations


def _metadata_escalations(context: dict) -> list[Escalation]:
    escalations = []
    # The diff is what the review reads; without it the change is unreviewable.
    if context.get("diff_status") == "unavailable":
        escalations.append(("unreadable-diff: GitHub returned no diff", HIGH))
    if context.get("fork") is True:
        escalations.append(("fork: head repository differs from base", HIGH))
    if context.get("draft") is True:
        escalations.append(("draft: auto-merge disabled", LOW))
    return escalations


def classify_pull_request(context: dict) -> dict:
    """Classify one pull request from its changed files and metadata.

    Returns the decision JSON documented in the feature contract. An empty or
    unreadable file list, or any finding of the shared
    ``pr_context.check_context``, is high risk, never an error.
    """
    if not isinstance(context, dict):
        raise TypeError("context must be a mapping")

    findings = check_context(context)
    raw_files = context.get("files")
    entries = (
        [entry for entry in raw_files if _has_path(entry)] if isinstance(raw_files, list) else []
    )
    additions = sum(_line_count(entry, "additions") for entry in entries)
    deletions = sum(_line_count(entry, "deletions") for entry in entries)
    changed_lines = additions + deletions

    reasons = [_finding_reason(finding, raw_files) for finding in findings]
    risk = HIGH if findings else LOW
    # A malformed context is high anyway; the skill rule reads a valid one only.
    low_skill_paths, skill_notes = (
        (frozenset(), [])
        if findings
        else small_skill_edits(context, _skill_edit_candidates(entries), changed_lines)
    )
    escalations = [] if entries else [("empty-file-list: no changed files", HIGH)]
    escalations += _path_escalations(entries, low_skill_paths)
    escalations += [(note, LOW) for note in skill_notes]
    escalations += _size_escalations(entries, changed_lines)
    for entry in entries:
        escalations += _entry_escalations(entry)
    escalations += _metadata_escalations(context)
    for reason, floor in escalations:
        reasons.append(reason)
        risk = raise_risk(risk, floor)
    reach_paths = _reach_paths(entries)

    return {
        "schema_version": SCHEMA_VERSION,
        "number": context.get("number"),
        "head_sha": context.get("head_sha"),
        "risk": risk,
        "reasons": reasons,
        # An unreadable file list hides what it touches, so it counts as reach.
        "reach": bool(reach_paths) or bool(findings) or not entries,
        "reach_paths": reach_paths,
        "auto_merge_eligible": (
            risk == LOW and context.get("fork") is False and context.get("draft") is False
        ),
        "counts": {
            "files": len(entries),
            "additions": additions,
            "deletions": deletions,
            "changed_lines": changed_lines,
        },
    }


USAGE = f"""usage: pr_risk.py --context FILE [--output FILE]
       pr_risk.py --live --pr N --repo OWNER/REPO [--output FILE]

Classify a pull request as low, medium or high risk from its changed paths
and metadata. Prints the decision JSON on stdout unless --output is given.

  --context FILE   read a context JSON produced by pr_github.py (offline)
  --live           fetch the context from GitHub; needs GITHUB_TOKEN
  --pr N           pull request number (with --live)
  --repo O/R       repository as OWNER/REPO (with --live)
  --output FILE    write the decision JSON to FILE instead of stdout
  -h, --help       show this message

examples:
  python3 scripts/pr_risk.py --context context.json
  python3 scripts/pr_risk.py --live --pr 42 --repo fabiandistler/agents

{pr_cli.exit_help(0, 2, 3, 4, 5, 6)}
"""


def _parse_arguments(argv: list[str]) -> dict | None:
    options = pr_cli.parse_flags(argv, ("--context", "--pr", "--repo", "--output"), ("--live",))
    if options is None:
        return None
    has_context = isinstance(options["context"], str)
    has_live = options["live"] is True
    if has_context and has_live:
        raise pr_cli.UsageError("--context and --live are mutually exclusive")
    if not has_context and not has_live:
        raise pr_cli.UsageError("one of --context or --live is required")
    if has_live:
        pr_cli.require_pull_request(options)
    elif options["pr"] is not None or options["repo"] is not None:
        raise pr_cli.UsageError("--pr and --repo are only valid with --live")
    return options


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    try:
        options = _parse_arguments(arguments)
    except pr_cli.UsageError as error:
        return pr_cli.usage_failure("pr_risk.py", USAGE, error)
    if options is None:
        print(USAGE, end="")
        return pr_cli.EXIT_OK

    if options["live"] is True:
        try:
            context = pr_github.fetch_context(
                str(options["repo"]),
                int(options["pr"]),
                token=os.environ.get("GITHUB_TOKEN") or None,
            )
        except pr_github_client.MissingTokenError as error:
            print(f"pr_risk.py: {error}", file=sys.stderr)
            return pr_cli.EXIT_MISSING_TOKEN
        except pr_github_client.FetchError as error:
            print(f"pr_risk.py: live fetch failed: {error}", file=sys.stderr)
            return pr_cli.EXIT_FETCH_FAILED
    else:
        try:
            context = pr_cli.read_json_object(str(options["context"]), "--context")
        except pr_cli.InputError as error:
            print(f"pr_risk.py: {error}", file=sys.stderr)
            return pr_cli.EXIT_BAD_INPUT

    decision = classify_pull_request(context)
    output = options["output"]
    if not isinstance(output, str):
        pr_cli.print_json(decision)
    elif not pr_cli.write_json_file("pr_risk.py", "--output", output, decision):
        return pr_cli.EXIT_OUTPUT_FAILED
    return pr_cli.EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
