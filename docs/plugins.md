# Plugins and subagents

Reference: one entry per plugin in
[`.claude-plugin/marketplace.json`](../.claude-plugin/marketplace.json) and
per subagent in `plugins/<category>/agents/`. What a plugin is:
[Plugin](glossary/skills.md#plugin); why Claude puts its name in front of what
it ships: [Plugins and the plugin namespace](usage.md#plugins-and-the-plugin-namespace).
How to install one:
[Claude Code: plugins only](install.md#claude-code-plugins-only).
`scripts/test_plugin_reference.py` fails when `marketplace.json` and the
`plugins/` directories list different plugins, a plugin or subagent has no
entry, an entry matches no plugin or subagent, or a subagent entry's Plugin,
Tools or Model line differs from its agent file.

## Contents

- [Plugins](#plugins)
- [Subagents](#subagents)

## Plugins

Each category plugin bundles its category's top-level skills as symlinks
into `skills/`; the README catalogue section is the list.

### architecture

- **Skills:** the `architecture` router and its members:
  [Architecture & design](../README.md#architecture--design-architecture).
  How routing works: [Routers and members](usage.md#routers-and-members).
- **Subagents:** [`coupling-analyst`](#coupling-analyst),
  [`cohesion-analyst`](#cohesion-analyst).

### refactoring

- **Skills:** [Refactoring & code quality](../README.md#refactoring--code-quality-refactoring),
  some of them [command skills](usage.md#command-skills).

### ai-ml

- **Skills:** the `ai-ml` router and its members:
  [AI & ML](../README.md#ai--ml-ai-ml).

### workflow

- **Skills:** [Workflow & planning](../README.md#workflow--planning-workflow),
  some of them [command skills](usage.md#command-skills).
- **Subagents:** [`browser-worker`](#browser-worker), [`analyst`](#analyst),
  [`review-decisions-classifier`](#review-decisions-classifier).

### communication

- **Skills:** [Communication & writing](../README.md#communication--writing-communication),
  some of them [command skills](usage.md#command-skills).

### personal

- **Skills:** [Personal & knowledge](../README.md#personal--knowledge-personal).

### merge-guard

- **Hook:** `PreToolUse` on `Bash` and every MCP tool, running
  `scripts/pr_merge_guard.py`. It blocks merging a pull request, enabling
  auto-merge, and adding the label `human:released`. No skills, no subagents.
- **Needs:** `python3` on `PATH`.
- What it blocks and its limits:
  [PR merge guard](install-optional-components.md#pr-merge-guard---merge-guard).
  Why: [Guards](usage.md#guards).

### secret-guard

- **Hook:** `PreToolUse` on `Bash`, `Read`, `Edit`, `Grep` and every MCP tool,
  running `scripts/secret_read_guard.py`. It blocks reading credential files
  and dumping the environment. No skills, no subagents.
- **Needs:** `python3` on `PATH`.
- What it blocks and its limits:
  [Secret read guard](install-optional-components.md#secret-read-guard---secret-guard).
  Why: [Guards](usage.md#guards).

## Subagents

What a subagent is for: [Subagents](usage.md#subagents). Claude Code names
a subagent `<plugin>:<name>`; Codex CLI and opencode get it under its bare
name from `install.sh`. How the tools map for opencode:
[OpenCode subagents](install.md#opencode-subagents).

### coupling-analyst

- **Plugin:** `architecture`, as `architecture:coupling-analyst`.
- **Tools:** `Read, Grep, Glob, Bash`
- **Model:** `sonnet` in Claude Code.
- **Does:** a read-only coupling analysis of a codebase: runs the scan and
  metric pipeline in its own context and returns only the findings.

### cohesion-analyst

- **Plugin:** `architecture`, as `architecture:cohesion-analyst`.
- **Tools:** `Read, Grep, Glob, Bash`
- **Model:** `sonnet` in Claude Code.
- **Does:** a read-only cohesion analysis of a class, file, module or package:
  runs the LCOM scan in its own context and returns the verdict.

### browser-worker

- **Plugin:** `workflow`, as `workflow:browser-worker`.
- **Tools:** `Read, Grep, Glob, Bash, Edit, Write, mcp__github__issue_read, mcp__github__create_pull_request, mcp__github__issue_write`
- **Does:** Playwright audits of single-file HTML tools, and test-first fixes
  in a git worktree that end in one GitHub pull request.

### analyst

- **Plugin:** `workflow`, as `workflow:analyst`.
- **Tools:** `Read, Grep, Glob, Bash, Write, mcp__github__list_pull_requests, mcp__github__pull_request_read, mcp__github__list_issues, mcp__github__issue_read, mcp__github__actions_list, mcp__github__actions_get, mcp__github__get_job_logs, mcp__github__list_commits, mcp__github__get_commit, mcp__github__get_file_contents, mcp__github__list_branches, mcp__claude-code-remote__get_trigger, mcp__claude-code-remote__get_session, mcp__claude-code-remote__list_sessions, mcp__claude-code-remote__list_events`
- **Does:** status sweeps and analyses across GitHub repositories and
  claude.ai scheduled tasks. It reads GitHub and scheduled-task data and
  writes only its report file; it never commits, comments, labels, merges or
  changes a scheduled task.

### review-decisions-classifier

- **Plugin:** `workflow`, as `workflow:review-decisions-classifier`.
- **Tools:** `Read, Grep, Glob, Bash`, pinned by `READ_ONLY_AGENTS` in
  `scripts/check_plugins.py`.
- **Does:** reads a diff, its issue and the repo conventions from files, and
  writes the review decisions in the change to the one answer file the brief
  names. It has no Write tool and no forge tool; it writes that file through
  a Bash heredoc. Used by the `review-decisions` command skill; rerun its
  [hand-run eval](evals/review-decisions-classifier/README.md) before changing
  the prompt.
