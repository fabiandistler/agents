# Which agent runtimes load a nested AGENTS.md?

Research for [#1400](https://github.com/fabiandistler/agents/issues/1400), checked on 2026-12-13 against
current docs, changelogs and source code. "Nested" means an `AGENTS.md` (or `CLAUDE.md`) in a subdirectory
**below** the directory the session was started in.

## Short answers

| Runtime | Nested `AGENTS.md` below the working directory | Nested `CLAUDE.md` | Loaded on write/edit? |
| :- | :- | :- | :- |
| Claude Code (v2.1.277+, default setting) | Loaded on demand when Claude opens a file in that directory with the **Read** tool, but only if no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` sits in the working directory or above it, and the subdirectory has no `CLAUDE.md` of its own | Loaded on demand when Claude reads, writes or edits a file in that directory (also a single-file `cat`/`head` in Bash) | `CLAUDE.md`: yes. `AGENTS.md`: docs name only Read (unverified for Write/Edit) |
| Codex CLI | **Never** loaded by the runtime. Only `AGENTS.md` files from the project root down to the working directory are loaded (at session start, re-discovered when the turn's environment/cwd changes). The base prompt tells the model to look for nested files itself | Never, unless `CLAUDE.md` is added to `project_doc_fallback_filenames` (then same rules as `AGENTS.md`) | No |
| opencode (v2.5.1) | Loaded on demand when the agent **reads a file or lists a directory** below the workspace: every `AGENTS.md` between the target and the workspace is injected | Fallback: a directory without `AGENTS.md` uses its `CLAUDE.md` (per directory) | No: only the read tool triggers discovery |

**Does Claude Code read `AGENTS.md` without a `CLAUDE.md` that imports it?** Yes, since v2.1.277, through a
built-in plugin (`cc-plugin-agents-md@builtin`), but by default **only when there is no `CLAUDE.md`,
`.claude/CLAUDE.md` or `CLAUDE.local.md` in the working directory or above it**. `~/.claude/CLAUDE.md`, the managed
`CLAUDE.md` and `.claude/rules/` do not count against that check. If a project `CLAUDE.md` exists, Claude Code
reads the `CLAUDE.md` files only, unless the user sets **Project instructions** to `claude-md-and-agents-md`.
Older versions, a disabled plugin, or (in some cases) the first session after upgrading read `CLAUDE.md` only.

**Consequence for the `ddd` skill.** A nested `AGENTS.md` next to a bounded context's code reaches:

- Claude Code: only on a Read in that directory, and only in repos without a project `CLAUDE.md` (default setting).
  A nested `CLAUDE.md` would load more reliably in Claude Code (read, write and edit), but Codex ignores it by default.
- Codex: never, unless the session is started inside that directory (or the model follows its prompt and opens it).
- opencode: on the first read or directory listing in that area.

Only the **root** file is loaded at session start by all three runtimes (when the session starts at the repo root).
A rule block that must apply before the agent first reads a file in the bounded context, or when the agent only
writes there, belongs in the root file. A nested file is a best-effort supplement.

## Evidence

### Claude Code

Primary sources: [How Claude remembers your project](https://code.claude.com/docs/en/memory) (fetched
2026-12-13) and the [CHANGELOG](https://github.com/anthropics/claude-code/blob/2c55fe5e315d38e9e8c85c6858621949471dbddf/CHANGELOG.md)
at commit `2c55fe5`, latest entry 2.1.346.

Nested `CLAUDE.md`, from the memory page, section "How CLAUDE.md files load":

> Claude also discovers `CLAUDE.md` and `CLAUDE.local.md` files in subdirectories under your current working
> directory. Instead of loading them at launch, Claude Code loads each one once Claude reads, writes, or edits
> another file in that subdirectory. Reading includes viewing the file with a Bash command that counts as a read,
> such as `cat` or `head` on a single file.

Files at the working directory and above load at launch ("CLAUDE.md and CLAUDE.local.md files in the directory
hierarchy above the working directory are loaded at launch. Files in subdirectories load on demand.").

`AGENTS.md`, from the memory page, section "AGENTS.md" / "When Claude Code reads AGENTS.md":

> By default, Claude reads `AGENTS.md` only when you have no `CLAUDE.md` in your working directory or above it.
>
> - **Count, so Claude reads them instead of `AGENTS.md`**: a `CLAUDE.md`, `.claude/CLAUDE.md`, or `CLAUDE.local.md`
>   in your working directory or a directory above it
> - **Don't count, and keep loading alongside `AGENTS.md`**: your `~/.claude/CLAUDE.md`, your organization's
>   managed `CLAUDE.md`, and `.claude/rules/` files
>
> When none count, here's what Claude reads:
>
> - **At session start**: every `AGENTS.md` and `.claude/AGENTS.md` in your working directory and the directories above it
> - **As Claude works in subdirectories**: a subdirectory's `AGENTS.md`, when Claude opens a file there with the
>   Read tool and that subdirectory has none of the three `CLAUDE.md` files of its own
> - **Inside each `AGENTS.md`**: `@path` imports are expanded, `claudeMdExcludes` patterns apply [...]
> - **Not read**: `AGENTS.local.md`, `AGENTS.override.md`, or anything under a `.agents/` directory

> Reading `AGENTS.md` directly requires Claude Code v2.1.277 or later.

The **Project instructions** setting (`/config`, or `pluginConfigs."cc-plugin-agents-md@builtin".options.instructionFiles`
in user or managed settings, not in project settings) takes `claude-md-or-agents-md` (default),
`claude-md-and-agents-md`, `claude-md` or `managed-only`. "When AGENTS.md support is unavailable" lists versions
before 2.1.277, a disabled built-in plugin, and in some cases the first session after upgrading from 2.1.276 or
earlier. `AGENTS.md` read this way does not load from `--add-dir` directories.

Changelog entries (version heading in brackets):

- [2.1.277] "Added AGENTS.md support: in a project with no CLAUDE.md, Claude Code reads AGENTS.md instead; change it under "Project instructions" in `/config`"
- [2.1.281] "Changed AGENTS.md support to also work on Amazon Bedrock, Google Vertex AI, Microsoft Foundry, LLM gateways, and sessions with telemetry disabled"
- [2.1.288] "Fixed path-scoped `.claude/rules` and nested CLAUDE.md files not loading when Write or Edit creates or changes a file in their scope (previously only Read loaded them)"
- [2.1.290] "Fixed a subdirectory's AGENTS.md not being attached when a file under it is @-mentioned"
- [2.1.293] "Fixed path-scoped rules and nested CLAUDE.md files not loading when Claude views a file with a single-file cat, head, tail, sed -n or grep command in the Bash tool instead of the Read tool"
- [2.1.309] "a nested CLAUDE.md over the size limit now loads only its start"
- [2.1.346] "Fixed Claude not getting a folder's `AGENTS.md` after you `/cd` into it, and `InstructionsLoaded` hooks not firing for a subfolder's `AGENTS.md` when Claude reads a file there"

Size limits (memory page, troubleshooting): a `CLAUDE.md` over 4 MiB is skipped. A subdirectory `CLAUDE.md` or
on-demand rules file over a per-file limit is cut to its start (40,000 characters with a 200K context window;
200,000 or 150,000 characters with a 1M window, depending on the model), applied since v2.1.309. Files loaded at
session start produce a warning from 40,000 characters (200K window).

### Codex CLI

Primary source: source code of [openai/codex](https://github.com/openai/codex) at commit
[`9596d6e`](https://github.com/openai/codex/tree/9596d6e4c133bab37753d10b1595fc7c8d772d38) (2026-12-13).
The official guide [Custom instructions with AGENTS.md](https://developers.openai.com/codex/guides/agents-md)
could not be fetched from this session (host blocked); its content was seen only as search-engine excerpts,
which agree with the source below.

Discovery, [`codex-rs/core/src/agents_md.rs`](https://github.com/openai/codex/blob/9596d6e4c133bab37753d10b1595fc7c8d772d38/codex-rs/core/src/agents_md.rs) lines 1-18:

> We include the concatenation of all files found along the path from the project root to the current working directory [...]
> 1. Determine the project root by walking upwards from the current working directory until a configured
>    `project_root_markers` entry is found. [...] (`.git`). If no marker is found, only the current working directory is considered.
> 2. Collect every `AGENTS.md` found from the project root down to the current working directory (inclusive) [...]
> 3. We do **not** walk past the project root.

- Per directory the candidates are `AGENTS.override.md`, then `AGENTS.md`, then `project_doc_fallback_filenames`
  entries; the first hit wins (`candidate_filenames`, lines 391-415). The fallback list defaults to empty
  (`codex-rs/config/src/config_toml.rs` lines 86-88), so `CLAUDE.md` is not read unless configured.
- Size: one combined budget `project_doc_max_bytes`, default 32 KiB (`config_toml.rs` line 76,
  `DEFAULT_PROJECT_DOC_MAX_BYTES = 32 * 1024`); a file that overflows the budget is truncated with a warning,
  later files are skipped (`agents_md.rs` lines 167-196). Untrusted projects and `project_doc_max_bytes = 0`
  load no project docs (line 74).
- Timing: `AgentsMdManager::refresh` runs at session init
  ([`core/src/session/session.rs`](https://github.com/openai/codex/blob/9596d6e4c133bab37753d10b1595fc7c8d772d38/codex-rs/core/src/session/session.rs) around line 1768)
  and before each step ([`core/src/session/mod.rs`](https://github.com/openai/codex/blob/9596d6e4c133bab37753d10b1595fc7c8d772d38/codex-rs/core/src/session/mod.rs) around line 4910),
  but re-discovers only when the environment selections (which carry the cwd), trust level or byte budget change
  ([`core/src/agents_md_manager.rs`](https://github.com/openai/codex/blob/9596d6e4c133bab37753d10b1595fc7c8d772d38/codex-rs/core/src/agents_md_manager.rs) lines 83-92).
  No code path loads an `AGENTS.md` because a file below the cwd is read, written or patched
  (`load_project_instructions` has a single caller, the manager).
- Model-side guidance, base prompt
  [`codex-rs/protocol/src/prompts/base_instructions/default.md`](https://github.com/openai/codex/blob/9596d6e4c133bab37753d10b1595fc7c8d772d38/codex-rs/protocol/src/prompts/base_instructions/default.md) lines 21-27
  (same text in `models-manager/prompt.md` and `core/gpt_5_2_prompt.md`):

  > For every file you touch in the final patch, you must obey instructions in any AGENTS.md file whose scope includes that file. [...]
  > The contents of the AGENTS.md file at the root of the repo and any directories from the CWD up to the root are
  > included with the developer message and don't need to be re-read. When working in a subdirectory of CWD, or a
  > directory outside the CWD, check for any AGENTS.md files that may be applicable.

  So a nested file below the cwd reaches the model only if the model decides to open it.

### opencode

Primary sources: source code of [sst/opencode](https://github.com/sst/opencode) at commit
[`62bb9a3`](https://github.com/sst/opencode/tree/62bb9a3b595226d3756de2f0d1fc5f7e23a83615) (package version
2.5.1, latest tag `v2.5.1`), including the docs source `services/site/src/docs/content/instructions.mdx`
(the page behind opencode.ai/docs/instructions; opencode.ai itself was not reachable from this session).

From [`instructions.mdx`](https://github.com/sst/opencode/blob/62bb9a3b595226d3756de2f0d1fc5f7e23a83615/services/site/src/docs/content/instructions.mdx):

> OpenCode loads the global file followed by every `AGENTS.md` from the current workspace directory toward the home
> directory. For workspaces outside the home directory, it stops at the project root.

> Instruction files below the workspace are discovered as the agent explores the project. Reading a file or listing
> a directory loads any `AGENTS.md` files between that target and the workspace.

> In any directory without an `AGENTS.md`, OpenCode reads `CLAUDE.md` instead. Without a global
> `~/.config/opencode/AGENTS.md`, it reads `~/.claude/CLAUDE.md`.

> Edits to a nested file are not detected automatically after it loads. Start a new session when updated text must apply immediately.

Upward-discovered files, by contrast, are watched and updated before the next model request ("Updates" section).

Source confirms this:

- [`packages/core/src/tool/plugin/read.ts`](https://github.com/sst/opencode/blob/62bb9a3b595226d3756de2f0d1fc5f7e23a83615/packages/core/src/tool/plugin/read.ts)
  lines 159-172: "After a successful read, discover nearby AGENTS.md (or CLAUDE.md) walking up the target
  environment's ancestors and inject them as durable synthetic instructions." The read tool also handles
  directories (`isDirectory`). It is the only tool that calls `SessionInstructions.discover`; write and edit do not.
- [`packages/core/src/session/instructions.ts`](https://github.com/sst/opencode/blob/62bb9a3b595226d3756de2f0d1fc5f7e23a83615/packages/core/src/session/instructions.ts)
  lines 129-200: the walk stops before the cwd (already covered), deduplicates per session, and picks the
  highest-priority name per directory. `MAX_BYTES = 512 * 1024` (line 23): a larger instruction file is skipped.
- [`packages/core/src/instruction-discovery.ts`](https://github.com/sst/opencode/blob/62bb9a3b595226d3756de2f0d1fc5f7e23a83615/packages/core/src/instruction-discovery.ts)
  lines 127-130: `filenames` is `["AGENTS.md", "CLAUDE.md"]`, or `["AGENTS.md"]` when Claude compatibility is off
  (`OPENCODE_DISABLE_CLAUDE_CODE` or `OPENCODE_DISABLE_CLAUDE_CODE_PROMPT`, `packages/cli/src/server-process.ts` lines 129-140).
- The `cd` tool's description says it "Loads the new directory's AGENTS.md automatically"
  (`packages/core/src/tool/plugin/cd.ts` line 39).

V1 behaved differently: [`migrate-v1.mdx`](https://github.com/sst/opencode/blob/62bb9a3b595226d3756de2f0d1fc5f7e23a83615/services/site/src/docs/content/migrate-v1.mdx)
lines 552-561 say V1 "stopped at the first file name found anywhere up the tree", while V2 "picks per directory".
The V1 docs (`services/site/src/docs/v1/content/rules.mdx`) describe only upward traversal at start; whether
V1 loaded nested files on read was not checked.

## Unverified

- Claude Code: whether a nested `AGENTS.md` also loads on **Write/Edit** or a Bash `cat` (the docs name only the
  Read tool for `AGENTS.md`, while they name read, write and edit for nested `CLAUDE.md`). Not tested.
- Claude Code: which version a given user runs, and so whether `AGENTS.md` support is active; behaviour was not
  tested in a live session.
- Codex: the official guide page was not fetched directly (host blocked); only search excerpts were seen. Which
  model prompts other than the three files named above carry the "check for nested AGENTS.md" guidance.
- Codex: behaviour in the Codex IDE extension and cloud tasks (only the open-source CLI core was read).
- opencode: behaviour of V1 releases still in use, and whether "listing a directory" covers tools other than the
  read tool on a directory (glob, grep and shell `ls` do not call discovery in the source read).
