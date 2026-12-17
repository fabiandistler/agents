# Glossary: Skills and distribution

What a skill is, how the catalogue organizes skills, and how they reach an agent
runtime. Part of the [glossary](../../GLOSSARY.md); terms here are canonical
vocabulary.

## Skill

A directory under `skills/` whose `SKILL.md` carries frontmatter and a body an
agent reads when a request matches. It loads on demand; material it does not
need stays in `references/`.

Not a synonym for "plugin" (a delivery bundle) or "instruction" (a rule that
applies to every session).

## Auto skill

A skill with `activation: auto` (the default): the model sees its description
and loads it when the situation matches. Its description counts toward the
auto-trigger budget.

Not a synonym for "always on": an auto skill still loads only when triggered.

## Command skill

A skill with `activation: command`: the user invokes it, and the runtime keeps
it out of automatic selection. Claude Code exposes it as
`/<plugin>:<name>`, opencode as `/name`, Codex as `$name`.

Not a synonym for "router": a router is model-triggered and routes to members.

## Router

A skill named after its category with `activation: router`. It is the only
skill of its category registered at top level; its description covers the
whole category and its body routes to a member.

Not a synonym for "plugin": a plugin bundles skills for one runtime, a router
organizes them within the catalogue.

## Member

An auto skill nested under a router's `members/` directory. It is a normal
top-level skill directory, linked there by `scripts/build_routers.py`, and it
loads only when the router routes to it. Every skill with the router's
`category` and `activation: auto` becomes a member; command skills in that
category are not nested.

Not a separately registered skill: a member has no top-level trigger of its
own.

## Top-level skill

A skill directory directly under `skills/` that is not a router member. It is
the unit a plugin symlink and the installer's skill link point at.

Not a synonym for "auto skill": a command skill is top-level too, while a
router member is not.

## Plugin

A directory under `plugins/` with `.claude-plugin/plugin.json`, bundling one
category's skills for the Claude marketplace. Two hook-only plugins carry the
guards.

Not a synonym for "skill": the plugin is the delivery bundle, the skill is the
content.

## Plugin namespace

The plugin name that Claude puts in front of everything a plugin ships:
`/<plugin>:<name>` for a command skill, `<plugin>:<name>` for a subagent.
Two plugins can then ship the same name without a clash. Codex and opencode
install from the skill directories and use no namespace. Learn:
[Plugins and the plugin namespace](../usage.md#plugins-and-the-plugin-namespace).

Not a synonym for "category": the category is a skill's frontmatter field;
the namespace is the plugin's name as a runtime shows it. Here each category
plugin is named after its category, so the two strings match.

## Subagent

An agent definition under `plugins/<category>/agents/<name>.md`: a prompt and
a tool list that a main agent hands one sub-task to. It runs in its own
context and returns only its report. Claude Code loads it from the plugin;
`install.sh` renders it for Codex CLI and opencode. Learn:
[Subagents](../usage.md#subagents).

Not a synonym for "skill": a skill adds instructions to the current agent's
context; a subagent is a separate agent with its own context and tools.

## Marketplace

The Claude distribution channel: `.claude-plugin/marketplace.json` lists the
plugins, and a runtime adds the repository as a marketplace and installs
plugins from it. See also "distribution channel".

Not a synonym for "catalogue": the catalogue is what exists in `skills.json`;
the marketplace is how Claude receives a subset of it.

## Manifest (`skills.json`)

The generated index of every skill, one summary entry per `SKILL.md`.
`scripts/build_manifest.py` writes it; do not edit it by hand. Its fields are
listed under
[Reading without installing](../usage.md#reading-without-installing).

Not a synonym for the skills themselves: it is a summary index, not the
`SKILL.md` bodies.

## Install surface

An agent runtime this repo delivers skills to. There are three: `claude`
(Claude Code), `codex` (Codex CLI), `opencode`. A surface is *supported* when
the repo promises its skills reach that runtime — independent of how they get
there.

Not a synonym for "target". `--target=` is one installer's flag that selects
one or more surfaces; the surface exists whether or not that installer does.

## Distribution channel

The mechanism carrying skills from this repo to an install surface. Two exist:
the **marketplace channel** (the runtime fetches and refreshes a plugin itself)
and the **symlink channel** (`install.sh` links a local clone into the
runtime's skill directory).

A surface is served by exactly one channel at a time. Two channels on one
surface register every skill twice.

## Refresh

How an installed skill reaches its newest version on a given surface. Refresh
is **automatic** when the runtime pulls on its own, and **manual** when a human
must run a command on every machine. The distinction, not the channel, is what
this repo optimises for.
