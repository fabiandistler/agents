"""Small edits to unprotected skills (ADR-0025): scripts/pr_risk_skills.py.

``small_skill_edits`` gets every file of a test context as a candidate of the
skill its path names, with real unified diffs that difflib builds in GitHub's
layout. The list and diff parsing get direct cases a fetch does not produce.
"""

from __future__ import annotations

import difflib

import pr_risk_skills
import pytest
from pr_context_testkit import file_entry, make_context

PROTECTED = "# protected\nrefactoring\ntldr\nwas\n"
BASE_SKILL = (
    "---\nname: foo\ndescription: >-\n  Does foo. Use when foo.\ncategory: workflow\n---\n"
    "\n# Foo\n\nFirst line.\nSecond line.\nThird line.\nFourth line.\n"
)
# The frontmatter ends on line 6; the body starts with the blank line 7.
BODY_EDIT = BASE_SKILL.replace("Third line.", "Third line, clearer.")
NOT_APPLIED = "small-skill-edit: not applied, "
PATH = "skills/foo/SKILL.md"
FRONTMATTER = f"{NOT_APPLIED}frontmatter may change in {PATH}"


def edit(path: str, base: str, new: str) -> tuple[dict, str]:
    """The file entry and the GitHub-style diff section of one modified file."""
    lines = list(
        difflib.unified_diff(
            base.split("\n"), new.split("\n"), f"a/{path}", f"b/{path}", lineterm=""
        )
    )
    body = [line for line in lines[2:] if not line.startswith("@@")]
    entry = file_entry(
        path,
        additions=sum(line.startswith("+") for line in body),
        deletions=sum(line.startswith("-") for line in body),
    )
    header = f"diff --git a/{path} b/{path}\nindex 1111111..2222222 100644\n"
    return entry, header + "\n".join(lines) + "\n"


def skill_context(
    path: str = PATH,
    new: str = BODY_EDIT,
    base: str = BASE_SKILL,
    listed: str | None = PROTECTED,
    **overrides,
) -> dict:
    entry, diff = edit(path, base, new)
    fields = {"files": [entry], "diff": diff, "base_files": {path: base}}
    context = make_context(**{**fields, **overrides})
    # Not a context field yet: the fetcher fills it once the risk policy reads it.
    context["protected_skills_file"] = listed
    return context


def decide(context: dict, changed_lines: int = 1) -> tuple[frozenset[str], list[str]]:
    candidates = [(entry, entry["path"].split("/")[1]) for entry in context["files"]]
    return pr_risk_skills.small_skill_edits(context, candidates, changed_lines)


def spoil(context: dict, field: str, value: object) -> dict:
    """``context`` with one field of its only file entry, or of itself, replaced."""
    target = context["files"][0] if field in context["files"][0] else context
    target[field] = value
    return context


# --- Low ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "new",
    [
        BODY_EDIT,
        BASE_SKILL.replace("\n# Foo\n", "\nAdded right after the fence.\n# Foo\n"),
        BASE_SKILL + "Appended line.\n",
        BASE_SKILL.removesuffix("\n"),
    ],
    ids=["body", "after-fence", "appended", "no-newline-at-end"],
)
def test_a_small_body_edit_of_an_unprotected_skill_is_low_without_a_note(new):
    assert decide(skill_context(new=new)) == (frozenset({PATH}), [])


def test_reference_page_needs_no_frontmatter_check():
    path = "skills/foo/references/guide.md"
    context = skill_context(path, base="# Guide\n\nOld.\n", new="# Guide\n\nNew.\n")
    context["base_files"] = {}

    assert decide(context) == (frozenset({path}), [])


# --- Not low -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "why"),
    [
        ({"path": "skills/tldr/SKILL.md"}, "skill tldr is protected"),
        ({"path": "skills/refactoring/SKILL.md"}, "skill refactoring is protected"),
        ({"diff_status": "truncated"}, "the diff is not complete"),
        ({"diff_status": "unavailable"}, "the diff is not complete"),
        ({"listed": None}, "the protected-skills list is unreadable"),
        ({"listed": "Tldr\n"}, "the protected-skills list is unreadable"),
    ],
)
def test_a_protected_skill_an_incomplete_diff_or_no_list_lowers_nothing(overrides, why):
    assert decide(skill_context(**overrides)) == (frozenset(), [NOT_APPLIED + why])


@pytest.mark.parametrize(("lines", "lowered"), [(20, True), (21, False)])
def test_the_whole_pull_request_may_change_at_most_20_lines(lines, lowered):
    paths, notes = decide(skill_context(), changed_lines=lines)

    assert bool(paths) is lowered
    assert notes == ([] if lowered else [f"{NOT_APPLIED}21 changed lines > 20"])


@pytest.mark.parametrize(
    "new",
    [
        BASE_SKILL.replace("Does foo.", "Does foo and bar."),
        BASE_SKILL.replace("name: foo", "name: foo2"),
        BASE_SKILL.replace("category: workflow", "category: other"),
        BASE_SKILL.replace("category: workflow\n", "category: workflow\nactivation: command\n"),
        BASE_SKILL.replace("---\n\n# Foo", "----\n\n# Foo", 1),
        "Intro.\n" + BASE_SKILL,
    ],
    ids=["description", "name", "other-field", "new-field", "closing-fence", "before-fence"],
)
def test_any_frontmatter_change_is_not_low(new):
    assert decide(skill_context(new=new)) == (frozenset(), [FRONTMATTER])


def test_a_fence_on_line_2_does_not_close_the_frontmatter():
    # skill_frontmatter reads name: foo as frontmatter here, so its edit is one.
    base = "---\n---\nname: foo\n---\n\n# Foo\n\nBody.\n"
    new = base.replace("name: foo", "name: foo2")
    assert decide(skill_context(new=new, base=base)) == (frozenset(), [FRONTMATTER])


# The base gained a frontmatter line after the diff's base: line numbers differ.
DRIFTED = {PATH: BASE_SKILL.replace("name: foo\n", "name: foo\nlicense: MIT\n")}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("base_files", {}),
        ("diff", ""),
        ("diff", f"diff --git a/{PATH} b/{PATH}\n"),
        ("base_files", DRIFTED),
        ("additions", 2),
        ("status", "added"),
    ],
    ids=["no-base-content", "no-diff-section", "no-hunks", "other-base", "counts", "new-file"],
)
def test_a_skill_md_whose_frontmatter_cannot_be_proven_kept_is_not_low(field, value):
    assert decide(spoil(skill_context(), field, value)) == (frozenset(), [FRONTMATTER])


# --- Parsing -----------------------------------------------------------------


def test_the_list_parses_comments_blank_lines_and_crlf():
    text = "# head\r\ntldr  # why\r\n\r\nwas\r\n"

    assert pr_risk_skills.parse_protected_skills(text) == frozenset({"tldr", "was"})


@pytest.mark.parametrize("listed", [None, 7, "", "Tldr\n", "skills/tldr\n"])
def test_a_missing_or_unparsable_list_is_unreadable(listed):
    assert pr_risk_skills.parse_protected_skills(listed) is None


def test_a_path_shown_twice_in_the_diff_is_not_trusted():
    _, diff = edit(PATH, BASE_SKILL, BODY_EDIT)

    assert pr_risk_skills.diff_sections(diff + diff) == {PATH: None}


@pytest.mark.parametrize(
    "section",
    [["@@ -1,2 +1,2 @@", " a"], ["@@ -1 +1 @@", " a", " b"], ["junk"], ["@@ -1 +1 @@", "?a"]],
    ids=["short", "long", "no-header", "bad-prefix"],
)
def test_hunks_whose_counts_do_not_add_up_do_not_parse(section):
    assert pr_risk_skills.hunk_lines(section) is None


def test_no_newline_markers_inside_and_after_a_hunk_are_skipped():
    section = ["@@ -1 +1 @@", "-old", "\\ No newline at end of file", "+new"]
    section.append("\\ No newline at end of file")

    assert pr_risk_skills.hunk_lines(section) == [("-", 1, "old"), ("+", 2, "new")]
