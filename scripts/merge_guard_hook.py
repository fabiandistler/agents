"""The merge guard's hook entry, as every harness config carries it.

`scripts/pr_merge_guard.py` re-exports these names, so `install.sh` and
`scripts/build_project_claude.py` write the same entry (matcher and command)
for Claude Code and Codex. Stdlib-only.
"""

from __future__ import annotations

import json

# Hook entry shared by every config writer. Both Claude Code and Codex read
# `matcher` as a regex on the tool name; the script decides the rest.
HOOK_MATCHER = "^(Bash|mcp__.*)$"
# install.sh reads each guard's CODEX_HOOK_MATCHER; this guard's tools share one name set.
CODEX_HOOK_MATCHER = HOOK_MATCHER
HOOK_STATUS = "Checking for PR merges"
# Identifies our entry in a settings file that cannot carry marker comments.
HOOK_ID = "pr_merge_guard.py"


def claude_hook_entry(command: str, matcher: str = HOOK_MATCHER) -> dict:
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command}]}


def is_guard_entry(entry: object) -> bool:
    hooks = entry.get("hooks") if isinstance(entry, dict) else None
    return isinstance(hooks, list) and any(
        isinstance(h, dict) and HOOK_ID in str(h.get("command", "")) for h in hooks
    )


def without_claude_hook(settings: dict) -> dict:
    """Settings with every guard entry removed from hooks.PreToolUse."""
    settings = json.loads(json.dumps(settings))
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict) or not isinstance(hooks.get("PreToolUse"), list):
        return settings
    hooks["PreToolUse"] = [e for e in hooks["PreToolUse"] if not is_guard_entry(e)]
    if not hooks["PreToolUse"]:
        del hooks["PreToolUse"]
    if not hooks:
        del settings["hooks"]
    return settings


def with_claude_hook(settings: dict, command: str) -> dict:
    """Settings whose hooks.PreToolUse holds exactly one guard entry for `command`."""
    settings = without_claude_hook(settings)
    hooks = settings.setdefault("hooks", {})
    hooks.setdefault("PreToolUse", []).append(claude_hook_entry(command))
    return settings


def codex_hook_toml(command: str, matcher: str = HOOK_MATCHER, status: str = HOOK_STATUS) -> str:
    """Inline `[hooks]` tables for ~/.codex/config.toml."""
    if "'" in command:
        raise ValueError("command must not contain a single quote")
    return (
        f'[[hooks.PreToolUse]]\nmatcher = "{matcher}"\n\n'
        f"[[hooks.PreToolUse.hooks]]\ntype = \"command\"\ncommand = '{command}'\n"
        f'statusMessage = "{status}"'
    )
