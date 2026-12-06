"""The shell-script fragment carries the Python threshold and the guard rules (#1192)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRAGMENT = (ROOT / "instructions/45-shell-scripts.md").read_text(encoding="utf-8")
CLAUDE_RULE = (ROOT / ".claude/rules/agents-45-shell-scripts.md").read_text(encoding="utf-8")

RULES = (
    "Write a new script in Python, not Bash, when it would pass ~50 lines",
    "never `shell=True`",
    "keep it in Bash and propose the port in the PR body (script, size, reason)",
    "Port only when an issue asks for it.",
    "uses `${var:?}`, so an empty variable stops the script",
    '`cd -- "$dir" || exit 1`',
)


def test_fragment_targets_all_agents():
    assert "targets: all" in FRAGMENT


def test_fragment_and_claude_mirror_carry_each_rule():
    for text in (FRAGMENT, CLAUDE_RULE):
        missing = [rule for rule in RULES if rule not in text]
        assert missing == []
