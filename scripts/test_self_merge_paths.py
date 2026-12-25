"""Tests for the files that may merge without a click (scripts/self_merge_paths.py, ADR-0044)."""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

import pytest
from new_smells_testkit import git
from pr_context import SELF_MERGE_PATHS_PATH
from pr_context_testkit import MISSING, file_edit, file_entry, make_context
from pr_risk import classify_pull_request
from self_merge_paths import HOLD, HeldFiles, frees, held_files, may_merge_itself, patterns

REPO_ROOT = Path(__file__).resolve().parent.parent

LIST = """
# Texts, but no decision
docs/*

!docs/adr/*  # held although the line above frees it
README.md
"""


@pytest.mark.parametrize(
    ("path", "free"),
    [
        ("docs/guide.md", True),
        ("docs/deep/down/guide.py", True),
        ("README.md", True),
        ("docs/adr/0001-first.md", False),
        ("scripts/pr_risk.py", False),
        ("skills/x/README.md", False),
        ("readme.md", False),
    ],
)
def test_a_path_is_free_when_a_line_frees_it_and_none_holds_it_in_any_order(path, free):
    for listed in (LIST, "\n".join(reversed(LIST.split("\n"))), LIST.replace("\n", "\r\n")):
        assert frees(listed, path) is free


# MISSING: the context of a run of an older pin.
@pytest.mark.parametrize(
    "listed", [MISSING, None, "", " \n", "# docs/*", "  # docs/*", "!README.md"]
)
def test_without_a_line_that_frees_nothing_is_free(listed):
    context = make_context(self_merge_paths_file=listed)

    assert held_files(context) == HeldFiles("docs/guide.md", 1, on_list=False)
    assert not may_merge_itself(context)


def waiting(*files: dict, listed: str = "*", **context) -> HeldFiles | None:
    """What waits under a list that frees every path; only the skill `guarded` is protected."""
    fields = {"protected_skills_file": "guarded\n", "self_merge_paths_file": listed, **context}
    whole = make_context(files=list(files), **fields)
    held = held_files(whole)
    assert may_merge_itself(whole) == (held is None)
    return held


def test_the_first_file_off_the_list_and_their_number_are_named():
    # A file that waits by rule comes last: `docs/old.md` is on the list.
    old, *files = (file_entry(path) for path in ("docs/old.md", "b.py", "docs/c.md", "d.py"))
    old["status"] = "removed"

    assert waiting(old, *files, listed="docs/*") == HeldFiles("b.py", 2, on_list=False)
    assert waiting(files[1], listed="docs/*") is None


@pytest.mark.parametrize(
    ("old", "new", "named"),
    [("b.py", "docs/b.py", "b.py"), ("docs/b.py", "b.py", "b.py"), ("b.py", "c.py", "c.py")],
)
def test_a_rename_counts_with_both_names_but_as_one_file(old, new, named):
    rename = file_entry(new, status="renamed", renamed_from=old)

    assert waiting(rename, listed="docs/*") == HeldFiles(named, 1, on_list=False)


@pytest.mark.parametrize(
    "file",
    [
        file_entry(".github/workflows/ci.yml"),
        file_entry(".github/self-merge-paths.txt"),
        file_entry("docs/old.md", status="removed"),
        file_entry("docs/new.md", status="renamed", renamed_from="docs/old.md"),
        file_entry("docs/logo.png", binary=True),
        file_entry("skills/guarded/notes.md"),
        file_entry("skills/widget/scripts/run.py"),
        file_entry("skills/widget/members/part/scripts/run.py"),
        file_entry("skills/README.md"),
        file_entry("skills/widget/SKILL.md", status="added"),
        file_entry("docs/evals/widget/SKILL.md"),
        file_entry("plugins/tools/skills/guarded/notes.md"),
        file_entry("plugins/tools/skills/widget/scripts/run.py"),
        file_entry("plugins/tools/skills/widget"),
    ],
    ids=lambda file: f"{file['status']} {file['path']}",
)
def test_some_files_wait_whatever_the_list_says(file):
    free = file_entry("docs/guide.md")

    assert waiting(free, file, file) == HeldFiles(file["path"], 2, on_list=True)


@pytest.mark.parametrize("place", ["skills/widget", "plugins/tools/skills/widget"])
def test_a_skill_text_is_free_while_the_protected_list_is_readable(place):
    text = file_entry(f"{place}/references/notes.md", status="added", additions=2000)

    assert waiting(text) is None
    assert waiting(text, protected_skills_file=None) == HeldFiles(text["path"], 1, on_list=True)


BASE = "---\nname: widget\ndescription: Does it.\n---\n\nBody.\n"


@pytest.mark.parametrize("place", ["skills/widget", "plugins/tools/skills/widget"])
@pytest.mark.parametrize(("old", "new", "free"), [("Body", "Text", True), ("Does", "Did", False)])
def test_a_skill_md_is_free_while_its_frontmatter_stays(place, old, new, free):
    path = f"{place}/SKILL.md"
    entry, diff = file_edit(path, BASE, BASE.replace(old, new))

    assert (waiting(entry, diff=diff, base_files={path: BASE}) is None) == free


# --- This repository's own list -----------------------------------------------

OWN_LIST = (REPO_ROOT / SELF_MERGE_PATHS_PATH).read_text(encoding="utf-8")
TRACKED = git(REPO_ROOT, "ls-files", "-z").split("\0")[:-1]


def test_every_line_of_the_list_still_matches_a_tracked_file():
    # A line that starts with `*` holds a kind of file that may come, such as CLAUDE.md.
    named = [line.removeprefix(HOLD) for line in patterns(OWN_LIST)]
    paths = [name for name in named if not name.startswith("*")]
    assert [p for p in paths if not any(fnmatchcase(path, p) for path in TRACKED)] == []


def test_the_list_frees_no_reach_path_and_none_that_a_risk_rule_calls_high():
    for path in (path for path in TRACKED if frees(OWN_LIST, path)):
        decision = classify_pull_request(make_context(files=[file_entry(path)]))
        # `unknown` is no rule: pr_risk does not know the path, and the list names it.
        by_rule = not decision["reasons"][0].startswith("unknown: ")
        assert not decision["reach"] and not (decision["risk"] == "high" and by_rule), path


@pytest.mark.parametrize(
    ("path", "free"),
    [
        ("scripts/test_review_retry.py", True),
        ("maintenance/runs/2026-12-19-deps-audit.md", True),
        ("docs/CLAUDE.local.md", False),
        ("skills/widget/GEMINI.md", False),
        ("skills/widget/.claude/settings.json", False),
        ("plugins/tools/hooks/hooks.json", False),
        ("scripts/conftest.py", False),
    ],
)
def test_a_new_file_waits_unless_it_is_a_text_or_a_test(path, free):
    assert frees(OWN_LIST, path) is free
