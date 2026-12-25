# Agents

This repository is a catalogue of skills and small utilities for AI coding
agents. It targets any agent that can read Markdown instructions — Claude
Code, Codex CLI, opencode, Continue, Aider, Cursor, and others.

## Start here

- Documentation map: [`docs/README.md`](docs/README.md).
- Add or change a skill: [`docs/contributing.md`](docs/contributing.md);
  [`docs/skill-conventions.md`](docs/skill-conventions.md) is the reference.
- Install and use the catalogue: [`README.md`](README.md) and
  [`docs/install.md`](docs/install.md).
- Vocabulary: [`GLOSSARY.md`](GLOSSARY.md). Decisions:
  [`docs/adr/README.md`](docs/adr/README.md).

## Other repos

When a task changes another repo, use its local clone, or clone it from the
remote if the path is missing. Read that repo's `AGENTS.md` before changing it.
The paths are the WSL2 clones; on Posit Workbench they differ. A cloud routine
sees only the repos attached to its task; these pointers do not attach one.

- `repo-maintenance`: `~/dev/repo-maintenance`, else `https://github.com/fabiandistler/repo-maintenance`
- `dotfiles`: `~/.local/share/chezmoi`, else `https://github.com/fabiandistler/dotfiles`

## How to use this repo

Each line names what a path holds and where its detail lives; open the
linked page before changing that path.

- `skills/<name>/SKILL.md`: one self-contained skill per directory. Its
  reference material stays inside it, under `references/`; SKILL.md names
  each page, and an agent opens one only when it needs it. That progressive
  disclosure is the whole mechanism: no lookup service sits in front.
- `skills.json`: the generated manifest of every skill. Read it once instead
  of crawling `skills/`.
- `install.sh`: links the skills for Codex CLI and opencode, renders the
  plugins' subagents for them, and installs the opt-in `--instructions`,
  `--merge-guard` and `--secret-guard`. Claude Code gets skills, subagents
  and guards from the plugin marketplace. Flags: `./install.sh --help`;
  per-agent detail: [`docs/install.md`](docs/install.md); the opt-in parts:
  [`docs/install-optional-components.md`](docs/install-optional-components.md).
- `instructions/`: single-topic rule fragments (`NN-slug.md`) that
  `install.sh --instructions` composes into each agent's global instruction
  file. Tiers and sources:
  [Shared instructions](docs/install-optional-components.md#shared-instructions---instructions);
  how to change one:
  [contributing.md](docs/contributing.md#change-an-instruction-or-plugin).
- `plugins/`: the same skills as Claude plugins, one per category (symlinks
  into `skills/`), with subagents under `plugins/<category>/agents/`, plus
  the hook-only `merge-guard` and `secret-guard`;
  `.claude-plugin/marketplace.json` lists them. Rules for a plugin or
  subagent change:
  [contributing.md](docs/contributing.md#change-an-instruction-or-plugin).
- `.claude/`: the generated mirror that gives Claude Code cloud sessions in
  this repo the skills, subagents, rules and hooks they cannot load from
  plugins or `~/.claude/`, plus Matt Pocock's vendored skills. CI checks it
  for drift; see
  [`docs/maintainers/install-internals.md`](docs/maintainers/install-internals.md).

## Skill catalogue

Read `skills.json` for the skill list, and the `README.md` *Skill catalogue*
section for the human-written "when to use" tables, grouped by each skill's
`category` frontmatter field.

Some categories ship a **router** skill (`activation: router`, named after
the category) as their single registered entry point. Its description is
deliberately broad, and its body routes to the specific member to read
before acting; the members nest under the router's `members/` directory
and load only when routed to (progressive disclosure), so the category adds
one trigger entry instead of many. The router's SKILL.md member table is
generated from `skills.json` by `scripts/build_routers.py` (CI checks it for
drift).

## Conventions for skill authors

Read [`docs/skill-conventions.md`](docs/skill-conventions.md) before adding,
renaming or changing a skill, its scripts or references, or a generated file.
It holds the frontmatter fields and description budgets, the generated files
and the Bats suites, the catalogue tables and plugin symlinks, the rules for
references (tables of contents, dated claims, table width, paths), the eval
prompts, the GitHub-step sentence, and how Codex keeps router members hidden.
`scripts/check_all.sh` enforces most of them. The regeneration order and the
prek hooks are in
[`docs/contributing.md`](docs/contributing.md#regenerate-generated-files).

## Scripts an agent runs

Applies to any executable an agent invokes: `scripts/` in a skill or
plugin, hook commands, CI helpers. Before writing or running one, read
the general rules in `instructions/on-demand/85-agent-scripts.md` —
non-interactive input, `--help`, stdout/stderr and exit codes,
idempotency, named writes, secrets, installed smoke test, bounded
output. That file is their only home. This repository adds:

- CI flags a skill, instruction or script example that passes a
  credential in argv with `python3 scripts/check_secret_argv.py`.
- Python with third-party deps: PEP 723 inline block + `uv run
  script.py`. No sibling requirements.txt, no install step. `uv add
  --script` to edit, `uv lock --script` when the run must reproduce.
- A skill's `scripts/` run on Python 3.9, the system `python3` on RHEL 9
  and Posit Workbench; ruff's `per-file-target-version` and the CI job
  `skill-scripts-py39` enforce it. A PEP 723 script that declares
  `requires-python` is exempt.
- Each non-zero exit code of a script family has a test that asserts its
  stderr cause with the `assert_exit_cause` fixture in `conftest.py`. An
  outcome code that prints a machine-readable reason on stdout is exempt;
  its test asserts that reason instead.
- A one-off command in SKILL.md (`uvx`, `npx`) is version-pinned, or it
  is not a convention.
- Reference bundled skill scripts relative to the skill directory
  (`python3 scripts/tool.py <repo-path>`), never via a repo-root path
  (`skills/<name>/scripts/`, `members/<name>/scripts/`). The skill is
  installed elsewhere, so the target repo is always passed as an argument.
- Every auto or router skill ships eval prompts in `skills/<name>/evals.json`
  (>=3 `should_trigger`, >=1 `should_not_trigger`, optional
  `expected_behavior`; see `docs/adr/0006-skill-eval-prompts.md`). Command
  skills are exempt and may ship one, which then gets the same shape check.
  The `evals` check in
  `scripts/check_all.sh` (the list CI calls) runs `check_evals.py --strict`,
  so a missing or malformed file fails.

## Agent skills

Before you change a factory workflow, gate or guard (the tasks below), work through the checklist in `docs/factory/changing-a-task.md`.

### Issue tracker

Issues live as GitHub issues on fabiandistler/agents. GitHub reads and writes (issues, pull requests, search) go through `gh api` REST: `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical triage roles use their default label strings (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

`.github/workflows/issue-triage.yml` triages new issues by collaborators with a model that recommends a state in a comment; it sets `needs-info` and `ready-for-human` itself (`docs/adr/0013-automated-issue-triage.md`, `docs/adr/0021-triage-sets-ready-for-human.md`), and `ready-for-agent` under the caller's daily cap `TRIAGE_READY_FOR_AGENT_DAILY_CAP` (`docs/adr/0039-triage-sets-ready-for-agent.md`).

### Implementer

Adding `ready-for-agent` to an open issue starts `.github/workflows/implementer.yml`, which calls the reusable `.github/workflows/factory-implementer.yml` (`docs/adr/0018-reusable-factory-workflows.md`): one `claude-code-action` run claims branch `agent/issue-<n>` and opens a pull request, which `pr-review.yml` then reviews. It and the skill audit hold the Claude GitHub App token, so their pull requests start the checks (`docs/adr/0014-agent-runs-in-github-actions.md`). `scripts/implementer_claim.py` makes the claim and handles a branch left behind; the outcomes are in `docs/agents/implementer-queue.md`. An interactive session claims an issue the same way before it starts, by pushing that branch and commenting a session link (`docs/agents/implementer-queue.md#session-claim`).

### Rework

A `concerns` or `block` review of a same-repository pull request from an `agent/` branch (the implementer's `agent/issue-<n>` or any `agent/<name>`, with or without an issue) starts `.github/workflows/rework.yml` through `workflow_run`, a thin caller of the reusable `.github/workflows/factory-rework.yml` (`docs/adr/0018-reusable-factory-workflows.md`): a model-free gate (`scripts/rework_gate.py`) posts a round marker, and one model run fixes only the handed findings and pushes. After two rounds the pull request goes to a person (`docs/adr/0015-rework-task.md`, `docs/adr/0026-rework-serves-all-agent-branches.md`; outcomes in `docs/agents/triage-labels.md`). Name a branch `agent/<name>` only if Rework may push to it. The Conflict merge may push a merge commit to `agent/`, `maintenance/` and `claude/` branches, to a `claude/` one only once its head commit is 60 minutes old.

### Conflict merge

`.github/workflows/conflict-merge.yml` (daily, or by hand; a push to main only plans) calls the reusable `factory-conflict-merge.yml`: the model-free `scripts/conflict_merge_gate.py` picks the open `agent/`, `maintenance/` and `claude/` pull requests that GitHub reports as conflicted, at most one try per pull request and main commit and three per main commit. A fix job without a push token merges main, has the model resolve only the conflicted files and runs the check command; a push job re-commits the checked merge tree and pushes it with the App token, never a rebase or force-push. A conflict it cannot resolve, check or push goes to a person with `needs-review`. Runbook and outcomes: `docs/agents/conflict-merge.md`; decision: `docs/adr/0040-conflict-merge-task.md`.

### PR review

Pull requests are assessed, reviewed and labeled by `.github/workflows/pr-review.yml`. Its model-free `publish` job may enable native auto-merge on a `risk:low` pull request (docs, or a small edit to a skill not listed in `.github/protected-skills.txt`) with `review:pass` and a reading card in lane `Durch` (`docs/adr/0043-reading-card.md`) while `PR_AUTO_MERGE` is `true` or `medium`. With `medium` it may also do so on a `risk:medium` pull request in the medium tier: only tests, unprotected skills (not their scripts or `SKILL.md` frontmatter), plugins, the catalogue and low docs, at most 300 lines in 20 files, no deletion, rename or binary file; once armed, such a pull request gets no `needs-review` (`docs/adr/0038-medium-auto-merge-tier.md`). A pull request from an `agent/consolidation-*` branch always waits for a human merge (`docs/adr/0030-consolidation-task.md`). GitHub merges after the required checks pass (`docs/adr/0011-pr-review-merge-exception.md`, `docs/adr/0025-small-skill-edits-low-risk.md`). This is the only merge exception. You, an interactive agent, never merge and never enable auto-merge, even on a pull request that qualifies. `.github/workflows/review-retry.yml` (after each review run, at a reset within 5h40m, and hourly) re-runs a review that the usage limit left unavailable, once per head, after the reset (`docs/adr/0029-review-retry-after-usage-limit.md`). Setup, rollout, labels and troubleshooting: `docs/agents/pr-review-runbook.md`.

### Domain docs

Single-context: one glossary (`GLOSSARY.md`, entries by topic under `docs/glossary/`) + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Weekly skill audit

`.github/workflows/skill-audit.yml` follows `docs/agents/skill-audit.md` on
the 8th and the 22nd of each month, with two catch-up days each that its model-free gate (`scripts/skill_audit_gate.py`) skips once an audit has succeeded: the `repo-error-checker` subagent runs the CI checks repo-wide, and the
`skill-reviewer` subagent judges a rotating quarter of the skills (plus the
most-changed ones) against `docs/agents/skill-audit-checklist.md`. Findings
land in one rolling `skill-audit` issue; mechanical fixes in one
`claude/skill-audit-<date>` PR. Record a finding you decide to keep under the
issue's *Accepted* section so the audit stops reporting it. Each skill with an
open `error` or `warn` finding outside its description also gets one
`audit-finding` issue; adding `ready-for-agent` to it hands it to the
implementer (`docs/adr/0020-audit-finding-issues.md`).

### Retro

`.github/workflows/retro.yml` runs daily: once `RETRO_EVERY` (default 10) agent PRs have merged since the last `retro:done` label, the model-free `scripts/retro_gate.py` picks the one with the most non-pass review rounds, and the model proposes changes to the review and triage prompts, `docs/agents/` runbooks and this file in one `agent/retro-<pr>` PR, never to vendored files. Runbook and PR body format: `docs/agents/retro.md`; decision: `docs/adr/0017-retro-task.md`.

### Consolidation

`.github/workflows/consolidation.yml` (weekly, Mondays 05:41 Europe/Berlin; manual dispatch still possible) calls the reusable `factory-consolidation.yml`: the model-free `scripts/consolidation_gate.py` picks the instruction file with the most dead references and signals, and the model shortens or corrects it in one `agent/consolidation-<date>` PR, each change citing one piece of evidence. The maintainer merges it by hand. Runbook and PR body format: `docs/agents/consolidation.md`; spec #1201.

`task-allowlist.yml` runs `scripts/check_task_allowlist.py` on every PR: an `agent/retro-*` or `agent/consolidation-*` PR fails when its diff leaves its caller's editable paths, and an `agent/consolidation-*` PR also when it changes more than one instruction file or skill.
