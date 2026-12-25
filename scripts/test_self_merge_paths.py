"""Tests for the files that may merge without a click (scripts/self_merge_paths.py, ADR-0044)."""

from __future__ import annotations

import pytest
from pr_context_testkit import MISSING, file_edit, file_entry, make_context
from self_merge_paths import HeldFiles, frees, held_files, may_merge_itself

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
        ("docs", False),
        ("skills/x/README.md", False),
        ("readme.md", False),
        ("", False),
    ],
)
def test_a_path_is_free_when_a_line_frees_it_and_none_holds_it_in_any_order(path, free):
    for listed in (LIST, "\n".join(reversed(LIST.split("\n"))), LIST.replace("\n", "\r\n")):
        assert frees(listed, path) is free


@pytest.mark.parametrize("listed", [None, "", "\n \n", "# docs/*\n", "  # docs/*", "!docs/adr/*"])
def test_without_a_line_that_frees_nothing_is_free(listed):
    assert not frees(listed, "docs/guide.md")
    context = make_context(self_merge_paths_file=listed)
    assert held_files(context) == HeldFiles("docs/guide.md", 1, on_list=False)
    assert not may_merge_itself(context)


def test_a_context_of_an_older_pin_frees_nothing():
    assert not may_merge_itself(make_context(self_merge_paths_file=MISSING))


def waiting(*files: dict, listed: str = "*", **context) -> HeldFiles | None:
    """What waits under a list that frees every path; only the skill `guarded` is protected."""
    fields = {"protected_skills_file": "guarded\n", "self_merge_paths_file": listed, **context}
    held = held_files(make_context(files=list(files), **fields))
    assert may_merge_itself(make_context(files=list(files), **fields)) == (held is None)
    return held


def test_the_first_file_off_the_list_and_their_number_are_named():
    files = [file_entry(path) for path in ("docs/a.md", "b.py", "docs/c.md", "d.py", "e.py")]

    assert waiting(*files, listed="docs/*") == HeldFiles("b.py", 3, on_list=False)
    assert waiting(files[0], files[2], listed="docs/*") is None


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


def test_a_file_off_the_list_is_named_before_one_that_waits_by_rule():
    files = [file_entry("docs/old.md", status="removed"), file_entry("scripts/pr_risk.py")]

    assert waiting(*files, listed="docs/*") == HeldFiles("scripts/pr_risk.py", 1, on_list=False)


def test_a_pull_request_without_a_changed_file_never_merges_itself():
    # GitHub may answer with an empty list; that says nothing about what would merge.
    context = make_context(files=[])

    assert held_files(context) is None
    assert not may_merge_itself(context)
