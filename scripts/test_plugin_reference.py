"""docs/plugins.md has exactly one entry per plugin and per subagent, both ways.

A plugin entry is a `### <name>` heading under `## Plugins`; a subagent entry
is one under `## Subagents`, and its Plugin, Tools and Model lines must match
the agent file's directory and frontmatter.
"""

import json
import re
from pathlib import Path

from plugin_agents import parse_agent_source

REPO_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = REPO_ROOT / "docs" / "plugins.md"
PLUGINS = REPO_ROOT / "plugins"
MARKETPLACE = REPO_ROOT / ".claude-plugin" / "marketplace.json"
FIELD = re.compile(r"^- \*\*(Plugin|Tools|Model):\*\* `([^`]*)`", re.MULTILINE)
MODEL = re.compile(r"^model:\s*(\S+)\s*$", re.MULTILINE)


def entries(section: str) -> dict[str, str]:
    """Entry name -> entry text for each `### name` under `## <section>`."""
    text = REFERENCE.read_text(encoding="utf-8")
    body = text.split(f"\n## {section}\n", 1)[1].split("\n## ", 1)[0]
    parts = re.split(r"^### (\S+)\n", body, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def test_every_plugin_has_one_entry_and_every_entry_is_a_plugin():
    marketplace = {plugin["name"] for plugin in json.loads(MARKETPLACE.read_text())["plugins"]}
    directories = {path.name for path in PLUGINS.iterdir() if path.is_dir()}

    assert marketplace == directories
    assert set(entries("Plugins")) == directories


def test_every_subagent_entry_matches_its_agent_file():
    agent_files = {path.stem: path for path in PLUGINS.glob("*/agents/*.md")}
    documented = entries("Subagents")

    assert set(documented) == set(agent_files)
    for name, path in agent_files.items():
        fields, _ = parse_agent_source(path)
        model = MODEL.search(path.read_text(encoding="utf-8").split("\n---\n", 1)[0])
        expected = {"Plugin": path.parent.parent.name, "Tools": fields["tools"]}
        if model:
            expected["Model"] = model.group(1)
        assert dict(FIELD.findall(documented[name])) == expected, name
