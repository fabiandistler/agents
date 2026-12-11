"""Lists that the docs and other readers restate stay equal to their definitions.

The skill vocabularies are defined in scripts/catalogue.py. quick_validate.py
and install.sh restate the categories on purpose (a validator that runs outside
this repo, a linker that needs no python3), and docs/skill-conventions.md is the
one docs page that lists them. The instruction tiers are defined by the
fragments in instructions/; docs/install-optional-components.md lists their
numeric prefixes. scripts/check_all.requirements.txt pins the check tools;
docs/contributing.md and MAINTENANCE.md (the deps-audit row) name them.
The README "Repository layout" table has one row per tracked top-level
directory.
"""

import re
from pathlib import Path

import catalogue
import quick_validate
from instruction_fragments import load_fragments
from new_smells_testkit import git

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"
SKILL_CONVENTIONS = REPO_ROOT / "docs" / "skill-conventions.md"
OPTIONAL_COMPONENTS = REPO_ROOT / "docs" / "install-optional-components.md"
CHECK_REQUIREMENTS = REPO_ROOT / "scripts" / "check_all.requirements.txt"
# The on-demand fragments in instructions/ are pointers to a payload that
# install.sh places under this directory.
ON_DEMAND_POINTER = "~/.agents/instructions/"


def test_quick_validate_mirrors_the_catalogue_vocabularies():
    assert quick_validate.CATEGORIES == set(catalogue.CATEGORIES)
    assert quick_validate.ACTIVATIONS == set(catalogue.ACTIVATIONS)
    assert quick_validate.TARGETS == set(catalogue.TARGETS)
    assert quick_validate.ENVIRONMENTS == set(catalogue.ENVIRONMENTS)


def test_install_sh_lists_the_catalogue_categories_in_order():
    script = (REPO_ROOT / "install.sh").read_text(encoding="utf-8")
    match = re.search(r'^CATEGORIES="([^"]*)"$', script, re.MULTILINE)
    assert match, 'install.sh has no CATEGORIES="..." line'
    assert tuple(match.group(1).split()) == catalogue.CATEGORIES


def test_skill_conventions_lists_the_catalogue_categories_in_order():
    text = SKILL_CONVENTIONS.read_text(encoding="utf-8")
    match = re.search(r"`category` — one of (.*?) \(the fixed list", text, re.DOTALL)
    assert match, "skill-conventions.md has no '`category` — one of ...' bullet"
    assert tuple(re.findall(r"`([a-z0-9-]+)`", match.group(1))) == catalogue.CATEGORIES


def documented_tiers() -> dict[str, list[str]]:
    text = OPTIONAL_COMPONENTS.read_text(encoding="utf-8")
    tiers = {}
    for label in ("Always on", "Path-scoped in Claude", "On demand"):
        match = re.search(rf"^- \*\*{label}:\*\* (.*?)\.(?:\s|$)", text, re.MULTILINE)
        assert match, f"install-optional-components.md has no '- **{label}:**' line"
        tiers[label] = re.findall(r"\b\d{2}\b", match.group(1))
    return tiers


def defined_tiers() -> dict[str, list[str]]:
    tiers = {"Always on": [], "Path-scoped in Claude": [], "On demand": []}
    for fragment in load_fragments():
        prefix = fragment.name[:2]
        if fragment.path_globs:
            tiers["Path-scoped in Claude"].append(prefix)
        elif ON_DEMAND_POINTER in fragment.body:
            tiers["On demand"].append(prefix)
        else:
            tiers["Always on"].append(prefix)
    return tiers


def test_install_optional_components_lists_every_instruction_tier():
    assert documented_tiers() == defined_tiers()


def pinned_check_tools() -> set[str]:
    lines = CHECK_REQUIREMENTS.read_text(encoding="utf-8").splitlines()
    pins = [line for line in lines if line.strip() and not line.startswith("#")]
    return {re.split(r"[\[=<>!~;\s]", pin, maxsplit=1)[0].lower() for pin in pins}


def documented_check_tools(doc: Path, pattern: str) -> set[str]:
    match = re.search(pattern, doc.read_text(encoding="utf-8"))
    assert match, f"{doc.name} has no list of the pinned check tools"
    return {name.strip().lower() for name in match.group(1).split(",")}


def test_contributing_names_every_pinned_check_tool():
    doc = REPO_ROOT / "docs" / "contributing.md"
    pattern = r"check_all\.requirements\.txt  # pinned ([^\n]*)"
    assert documented_check_tools(doc, pattern) == pinned_check_tools()


def tracked_top_level_directories() -> set[str]:
    tracked = git(REPO_ROOT, "ls-files", "-z").split("\0")
    return {path.split("/", 1)[0] for path in tracked if "/" in path}


def test_readme_layout_names_every_tracked_top_level_directory():
    section = README.read_text(encoding="utf-8").split("\n## Repository layout\n", 1)
    assert len(section) == 2, "README.md has no '## Repository layout' section"
    table = section[1].split("\n## ", 1)[0]
    rows = set(re.findall(r"^\| `([^`/]+)/` \|", table, re.MULTILINE))
    assert rows == tracked_top_level_directories()


def test_deps_audit_row_names_every_pinned_check_tool():
    doc = REPO_ROOT / "MAINTENANCE.md"
    pattern = r"pins in `scripts/check_all\.requirements\.txt` \(([^)]*)\)"
    assert documented_check_tools(doc, pattern) == pinned_check_tools()
