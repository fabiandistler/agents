"""Tests for the Consolidation gate's dead-reference check (scripts/consolidation_dead_refs.py)."""

from __future__ import annotations

import subprocess

import pytest
from consolidation_dead_refs import find_dead_references, git_history
from consolidation_gate_testkit import write_tree

LABELS = frozenset({"ready-for-agent", "review:pass"})
TREE = {
    "AGENTS.md": "",
    "install.sh": "",
    "scripts/check_all.sh": "",
    "docs/agents/retro.md": "",
    "docs/agents/triage-labels.md": "",
    "skills/tdd/SKILL.md": "",
    "skills/tdd/scripts/run.py": "",
    "skills/tdd/references/tests.md": "",
}


def dead(tmp_path, text, file="docs/agents/runbook.md"):
    root = write_tree(tmp_path, TREE)
    return [(ref.kind, ref.target) for ref in find_dead_references(root, file, text, LABELS)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Paths, scripts and commands in code spans, from the root.
        ("Run `scripts/check_all.sh --only pytest`.", []),
        ("Run `scripts/gone.sh --fast`.", [("path", "scripts/gone.sh")]),
        ("Run `python3 scripts/old.py select`.", [("path", "scripts/old.py")]),
        ("See `docs/agents/retro.md#selection` and `docs/agents/retro.md:12`.", []),
        ("See `docs/agents/old.md`.", [("path", "docs/agents/old.md")]),
        ("Under `skills/tdd/` and `skills/gone/`.", [("path", "skills/gone/")]),
        # Relative to the file or the root.
        ("Run `./install.sh --update`.", []),
        ("Read `./retro.md`.", []),
        ("Run `./setup.sh`.", [("path", "./setup.sh")]),
        # Not paths: unknown first segment, placeholders, globs, URLs, absolute.
        ("Clone `fabiandistler/agents`, branch `agent/issue-12`.", []),
        ("Edit `skills/<name>/SKILL.md` or `docs/agents/*.md`.", []),
        ("Fetch `https://example.com/scripts/x.py`.", []),
        ("Write to `/tmp/x` or `~/.claude/CLAUDE.md`.", []),
        # Markdown links, relative to the file.
        ("Read [retro](retro.md) and [labels](triage-labels.md#vocab).", []),
        ("Read [old](old-runbook.md).", [("path", "old-runbook.md")]),
        ("See [docs](https://example.com/x.md) and [here](#selection).", []),
        # Labels.
        ("Set the `ready-for-agent` label, then label `review:pass`.", []),
        ("Set the `ready-for-robots` label.", [("label", "ready-for-robots")]),
        ("Labels `Ready-For-Agent` match in any case.", []),
        ("A `review:` label prefix or `risk:*` label is not one label.", []),
        ("The `consolidation` task, not a label.", []),
        # One finding per name per line.
        ("`scripts/gone.sh` then `scripts/gone.sh`.", [("path", "scripts/gone.sh")]),
    ],
)
def test_dead_references(tmp_path, text, expected):
    assert dead(tmp_path, text) == expected


def test_fenced_code_blocks_are_skipped(tmp_path):
    text = (
        "```bash\nscripts/gone.sh `scripts/gone.sh`\n```\n"
        "~~~\n`scripts/x.py`\n~~~\n"
        "Run `scripts/y.py`.\n"
    )
    root = write_tree(tmp_path, TREE)
    found = find_dead_references(root, "AGENTS.md", text, LABELS)
    assert [(ref.line, ref.target, ref.text) for ref in found] == [
        (7, "scripts/y.py", "Run `scripts/y.py`.")
    ]


def test_a_link_out_of_the_root_is_ignored(tmp_path):
    assert dead(tmp_path, "See [up](../../../outside.md).") == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A skill names its own files relative to its directory.
        ("Run `python3 scripts/run.py`, read `references/tests.md`.", []),
        ("Run `python3 scripts/gone.py`.", [("path", "scripts/gone.py")]),
        # A path outside the skill's own directories is the target project's.
        ("Write `docs/conf.py` in the project.", []),
    ],
)
def test_paths_in_a_skill_resolve_against_the_skill_directory(tmp_path, text, expected):
    assert dead(tmp_path, text, file="skills/tdd/SKILL.md") == expected


def git(root, *args):
    subprocess.run(  # noqa: S603 -- fixed argv from this test, no shell.
        ["git", "-C", str(root), *args],  # noqa: S607 -- Git resolves from PATH.
        check=True,
        capture_output=True,
    )


def commit(root, message, *args):
    git(
        root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", message, *args
    )


def test_with_git_history_only_a_path_that_once_existed_is_dead(tmp_path):
    root = write_tree(tmp_path, {**TREE, "scripts/removed.sh": ""})
    git(root, "init", "-q")
    git(root, "add", "-A")
    commit(root, "tree")
    git(root, "rm", "-q", "scripts/removed.sh")
    commit(root, "rm")
    text = "Run `scripts/removed.sh`, not `scripts/never.sh` (another repository's).\n"
    found = find_dead_references(root, "AGENTS.md", text, LABELS, existed=git_history(root))
    assert [ref.target for ref in found] == ["scripts/removed.sh"]


def test_without_full_git_history_every_missing_path_counts(tmp_path):
    root = write_tree(tmp_path / "plain", TREE)
    assert git_history(root) is None
    full = write_tree(tmp_path / "full", TREE)
    git(full, "init", "-q")
    git(full, "add", "-A")
    for n in (1, 2):
        commit(full, f"c{n}", "--allow-empty")
    shallow = tmp_path / "shallow"
    subprocess.run(  # noqa: S603 -- fixed argv from this test, no shell.
        ["git", "clone", "-q", "--depth", "1", f"file://{full}", str(shallow)],  # noqa: S607
        check=True,
        capture_output=True,
    )
    assert git_history(shallow) is None
    assert git_history(full) is not None
