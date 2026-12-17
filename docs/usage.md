# Using the skills

How the installed skills fire, how to invoke the ones that do not fire on their
own, and what else the catalogue installs next to them. Installing is in
[`install.md`](install.md).

## Auto skills

You want the agent to follow a method when a task calls for it, without
naming the method each time. Most skills are model-triggered: the agent reads
the one-paragraph `description` in every `SKILL.md` and loads the body when a
request matches. You do not name them.

## Plugins and the plugin namespace

You want a category's skills and subagents in Claude Code, claude.ai or Cowork,
and the name to call each by. The catalogue reaches these runtimes as plugins
from a marketplace, not as linked skill directories. Each category ships as one
[plugin](glossary/skills.md#plugin) named after it, so installing `architecture`
brings its skills and its subagents. Two plugins may ship the same name, so
Claude puts the plugin namespace in front of what a plugin ships:
`/workflow:repo-status` is the `repo-status` command skill from the `workflow`
plugin, and `architecture:coupling-analyst` is a subagent. Codex CLI and
opencode link the skill directories instead and use no namespace. The command
names below and the [subagents](#subagents) carry it.

## Command skills

Some methods should run only when you ask: a release, a status sweep, a
rewrite of your own text. Skills marked `activation: command` are user-invoked
only and install as commands. In Claude Code they carry the
[plugin namespace](#plugins-and-the-plugin-namespace):

- `/refactoring:improve-codebase`
- `/refactoring:improve-skill`
- `/workflow:oss-scouting`
- `/workflow:poc-spec-loop`
- `/workflow:release-pr`
- `/workflow:repo-status`
- `/workflow:review-decisions`
- `/communication:tldr`
- `/communication:was`

OpenCode discovers them as `/name` slash commands from the ordinary skill
directory through `opencode/slash` and `opencode/autoinvoke` metadata. Codex
gets them as skills that run only on an explicit `$name`, such as
`$oss-scouting`. The list above is written by hand; `scripts/check_docs.py`
fails CI when it and the command skills in `skills.json` differ.

## Routers and members

Each auto skill's description counts toward the agent's auto-trigger budget, so
a category with many members would crowd out the rest. Two categories go
through a router. `architecture` and `ai-ml` register a single broad entry
point that routes to the right member, so the category costs one trigger entry
instead of one per member. Members live under the router's `members/` directory
and load only when routed to. Ask for the situation, not for a member: the
router loads and reads the member itself. A member has no registered name of
its own, so do not expect `/architecture:ddd`; on Claude the registered entry
is the router.

## Subagents

A broad sweep (every open PR, every file of a module) floods the main
agent's context with output it reads once, and a task that should only read
is safer without a write tool. A subagent is a separate agent the main agent
hands one sub-task to: it runs in its own context with the tools its
definition lists and returns only its report. The `architecture` and
`workflow` plugins ship subagents in `plugins/<category>/agents/`.

In Claude Code the agent picks one by its namespaced name, such as
`architecture:coupling-analyst` for a read-only coupling analysis.
`install.sh` renders the same definitions for Codex CLI (`~/.codex/agents/`)
and opencode (`~/.config/opencode/agents/`) under their bare names. How the
tools map: [OpenCode subagents](install.md#opencode-subagents).

## Shared instructions

Some rules should apply whatever skill a task triggers, such as the coding
standards. A skill loads only when a request matches it, so these rules are not
skills. `instructions/` has three tiers: always-on rules, Claude
path-scoped rules, and on-demand rules whose pointers stay in the global
instruction file. `./install.sh --instructions` composes the always-on rules
and pointers into `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md` or
`~/.config/opencode/AGENTS.md`, and installs the on-demand files under
`~/.agents/instructions/`. Claude loads path-scoped rules only for matching
files; the installer and this repo's cloud mirror add a Claude hook that
supplies the Python baseline before `uv init`. Content outside the managed
markers is never touched.

## Guards

An instruction asks the agent; it cannot stop a tool call the agent decides
to make anyway. Agents run under your GitHub account, so branch protection
does not stop them from merging their own pull requests. A guard is a
model-free pre-tool hook that blocks one kind of call before it runs.

Only the human merges. No interactive agent merges a pull request or
enables auto-merge. A pre-tool hook blocks both: the `merge-guard` plugin in
Claude Code, `./install.sh --merge-guard` for Codex CLI and opencode. This repo's
`.claude/settings.json` carries the same hook for cloud sessions. Details and limits:
[docs/install-optional-components.md](install-optional-components.md#pr-merge-guard---merge-guard).

One exception holds in this repository only: the model-free `publish` job of
the PR review may enable GitHub's native auto-merge on a gated low-risk pull
request (docs, or a small edit to an unprotected skill:
[ADR-0025](adr/0025-small-skill-edits-low-risk.md)), and GitHub merges once the
required checks pass. The bot never merges
directly, and the merge guard still stops any agent session from doing what
that job does. Why: [ADR-0011](adr/0011-pr-review-merge-exception.md). The
gates and the required checks:
[Auto-merge](agents/pr-review-runbook.md#auto-merge) in the PR review runbook.

The `secret-guard` plugin (`--secret-guard`) likewise blocks reading credential
files and dumping the environment:
[docs/install-optional-components.md](install-optional-components.md#secret-read-guard---secret-guard).

## Reading without installing

You want the skill list in a script, or your agent is none of the three install
surfaces. [`skills.json`](../skills.json) is the generated machine-readable
manifest: `scripts/build_manifest.py` writes it from each `SKILL.md`, so do not
edit it by hand. It carries a `version` and a `skills` array whose entries hold
`name`, `category`, `path`, `summary` and `activation` (`auto` is omitted
because it is the default), plus `compatibility`, `version`, `environments` and
`targets` when the skill declares them. For an ordinary skill the `summary` is
the description's first sentence, truncated at 200 characters; for a router it
is the whole description, with `when_to_use` appended the way Claude does.
Query it with `jq`:

```sh
jq -r '.skills[] | [.category, (.activation // "auto"), .name] | @tsv' skills.json
```

An agent outside the three install surfaces uses a skill without an install:
it opens `skills/<name>/SKILL.md` in a clone, and the `references/` pages that
file names resolve relative to its directory.

[`AGENTS.md`](../AGENTS.md) is the agent-facing entry point. It points an agent
to `skills.json` and to the README's [skill catalogue](../README.md#skill-catalogue).
