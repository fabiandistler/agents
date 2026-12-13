"""The ruff default-rule claims in the Python baseline and the pre-commit
comment name the ruff version pinned in `.pre-commit-config.yaml` and agree on
the rule count, so a ruff bump cannot leave them describing an older default.
"""

from __future__ import annotations

import re

import check_python_baseline
import tomllib
from python_baseline import CANONICAL, REPO_ROOT, baseline_block, baseline_toml

PRE_COMMIT = REPO_ROOT / ".pre-commit-config.yaml"
RUFF_REV = re.compile(r"repo: https://github\.com/astral-sh/ruff-pre-commit\n\s+rev: v(\S+)\n")
BASELINE_CLAIM = re.compile(r"at ruff (\S+) the default set \((\d+) rules\)")
PRE_COMMIT_CLAIM = re.compile(r"# At ruff (\S+), (\d+) rules \(not 59\) are default")


def pinned_ruff_version() -> str:
    pins = RUFF_REV.findall(PRE_COMMIT.read_text(encoding="utf-8"))
    assert len(pins) == 1, "expected one ruff-pre-commit rev in .pre-commit-config.yaml"
    return pins[0]


def test_baseline_claim_names_pinned_ruff_version() -> None:
    claims = BASELINE_CLAIM.findall(baseline_block(CANONICAL))
    assert len(claims) == 1
    version, _count = claims[0]
    assert version == pinned_ruff_version()


def test_pre_commit_comment_matches_baseline_claim() -> None:
    (baseline_claim,) = BASELINE_CLAIM.findall(baseline_block(CANONICAL))
    pre_commit_claims = PRE_COMMIT_CLAIM.findall(PRE_COMMIT.read_text(encoding="utf-8"))
    assert pre_commit_claims == [baseline_claim]


def test_baseline_dtz_claim_lists_only_remaining_default_rules() -> None:
    block = baseline_block(CANONICAL)
    assert "covers all of `UP` and `B`" in block
    assert "only `DTZ002`–`DTZ004`" in block


def test_baseline_selects_dtz_explicitly() -> None:
    assert "DTZ" in baseline_toml(CANONICAL)["tool"]["ruff"]["lint"]["extend-select"]
    assert "`DTZ` is selected explicitly" in baseline_block(CANONICAL)


def test_repo_ruff_config_selects_dtz_like_the_baseline() -> None:
    ruff_config = tomllib.loads((REPO_ROOT / "ruff.toml").read_text(encoding="utf-8"))
    assert "DTZ" in ruff_config["lint"]["extend-select"]


def test_claude_rules_copy_selects_dtz() -> None:
    rule = (REPO_ROOT / ".claude/rules/agents-30-python.md").read_text(encoding="utf-8")
    assert 'extend-select = ["S", "DTZ", "C901", "PLR0913", "PLR0915"]' in rule
    assert "`DTZ` is selected explicitly" in rule


def test_toolchains_copy_matches_canonical_baseline(capsys) -> None:
    assert check_python_baseline.main([]) == 0
    assert capsys.readouterr().out == "Python baseline copies match\n"
