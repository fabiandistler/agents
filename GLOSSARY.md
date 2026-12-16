# Glossary

Glossary for this repo. Terms here are the canonical vocabulary; skills and
issues should use them rather than synonyms.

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

## Axis

An independent choice a skill makes on every run, such as its mode or how it
runs a critic. Two axes interleaved in one body multiply the cases a reader
must hold in mind.

Not a synonym for "step": every run passes every step, but takes one value per
axis.

## Seam

The code-design seam of `codebase-design`, applied to a skill's prose: a
place in a skill's body where content sits behind one pointer, so it can change
without editing the text around the pointer. Each seam has a destination for
the content: a reference, a script, an asset, a member or a top-level skill.

Not a synonym for "section": a heading marks where text starts, a seam marks
what can leave without breaking the rest.

## Recut

Rebuilding a skill from its rule inventory: the author decides for every item
whether it stays in the body, moves behind a seam or is struck, and the new
body starts with only the items that stay. Its behavior may change on purpose.

Not a synonym for "refactoring": a refactoring keeps the behavior and is
checked by a behavior diff; a recut is checked by the rule inventory.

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
[Plugins and the plugin namespace](docs/usage.md#plugins-and-the-plugin-namespace).

Not a synonym for "category": the category is a skill's frontmatter field;
the namespace is the plugin's name as a runtime shows it. Here each category
plugin is named after its category, so the two strings match.

## Subagent

An agent definition under `plugins/<category>/agents/<name>.md`: a prompt and
a tool list that a main agent hands one sub-task to. It runs in its own
context and returns only its report. Claude Code loads it from the plugin;
`install.sh` renders it for Codex CLI and opencode. Learn:
[Subagents](docs/usage.md#subagents).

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
[Reading without installing](docs/usage.md#reading-without-installing).

Not a synonym for the skills themselves: it is a summary index, not the
`SKILL.md` bodies.

## Install surface

An agent runtime this repo delivers skills to. There are three: `claude`
(Claude Code), `codex` (Codex CLI), `opencode`. A surface is *supported* when
the repo promises its skills reach that runtime — independent of how they get
there.

Not a synonym for "target". `--target=` is one installer's flag that selects
one or more surfaces; the surface exists whether or not that installer does.

## Forge

The git host that serves a project's remote and its pull requests: GitHub or
Azure DevOps. A skill that opens pull requests detects the forge from the
remote URL and uses its CLI.

Not the distribution channel (how skills reach a runtime) and not the install
surface (the runtime they reach).

## Loop runner

The agent CLI that executes a skill's autonomous loop headlessly, one fresh
context per task (`claude`, `codex`, or `opencode`). It is chosen per run and
need not match the install surface the skill was invoked from.

Not a synonym for "install surface" or "agent".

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

## Instruction tier

One of the three layers in `instructions/`: always on, Claude path-scoped, and
on demand. The tier decides when a fragment enters an agent's context.

Not a synonym for a skill: a skill loads on a trigger, an instruction applies
to a session or a matching file.

## Managed block

A marker-delimited region that `install.sh` owns inside a file it does not:
the instruction block in an agent's global instruction file, or the
routed-member overrides in `~/.codex/config.toml`. The installer replaces or
removes only what lies between its markers. When the markers are unbalanced
(a hand edit), it leaves the whole file untouched.

## Instruction block

The managed block in an agent's global instruction file holding the
composed `instructions/` fragments. It is not a skill: skills load on demand,
an instruction block applies to every session. Content outside the markers is
never this repo's to touch.

## Pattern rules block

A marked section in a project's root `AGENTS.md` that the `ddd` skill writes
for one bounded context, between `<!-- BEGIN ddd:<context-slug> -->` and
`<!-- END ddd:<context-slug> -->`. It holds the coding rules of the
business-logic pattern chosen for that context and links the ADR that records
the choice.

Not a synonym for a managed block: the installer owns managed blocks in global
agent files; a pattern rules block lives in a project.

## Guard

A model-free pre-tool hook that blocks one kind of tool call it recognizes,
whatever the agent was told: the PR merge guard (`merge-guard`, `--merge-guard`) and
the secret read guard (`secret-guard`, `--secret-guard`). Claude Code gets
each from its hook-only plugin; `install.sh` installs it for Codex CLI and
opencode. It is a guardrail, not a security boundary. Learn:
[Guards](docs/usage.md#guards).

Not a synonym for an instruction: an instruction asks the agent, a guard
stops the tool call.

## ADR

An Architecture Decision Record under `docs/adr/`: one decision, its context,
the rejected options, and the consequences. The index is
[`docs/adr/README.md`](docs/adr/README.md).

Not a synonym for a how-to page: an ADR records why, not how to operate the
result.

## Check / CI gate

A gate that CI runs through `scripts/check_all.sh`, each with a stable name
shown by `--list`. Most are scripts under `scripts/`; some wrap pytest, prek,
or the installer smoke test. A `MISSING` tool counts as not run, never as
green.

Not a synonym for a review: a check decides what a script can decide; the
weekly skill audit handles judgement.

## Handoff protocol

The facts factory runs hand each other through GitHub: comment and issue
markers, run names, agent branch names and issue state labels. A runner keeps
nothing, so one run learns what an earlier one did only from these. The
handoff protocol module (`scripts/factory_handoff.py`) owns them: it formats
each fact, reads it back, and counts a marker only when the workflow bot wrote
it.

Not a synonym for an artifact: artifacts carry data inside one run's jobs, the
handoff protocol carries facts between runs.

## Triage recommendation

The state the automated triage proposes for an issue in its comment. The bot
applies it as the issue's state label only for `needs-info` and
`ready-for-human`; `ready-for-agent` and `wontfix` stay a proposal until the
maintainer sets them.

Not a synonym for a state label: the recommendation is what the bot proposes,
the state label is what the issue carries. Avoid "declared" for either.

## Review decision

A place in a change where its author chose between several defensible options
that neither the originating issue nor the repo's conventions settle, and
where undoing the choice after the merge is costly. A deviation from the issue
counts as one too. A reviewer must judge it; what a linter catches, what
follows an existing pattern, or what the issue states literally is not one.

Not a synonym for a finding: a finding is a defect, a review decision is a
choice. Settling every review decision of a change is not a defect review.

## Decision category

One of five groups every review decision falls into, ranked by the cost of
undoing the choice after the merge: deviation from the issue, public surface,
schema and data, behaviour, tests. The rank orders the review queue.

Not a synonym for severity or priority: a weakened test ranks last yet may
matter most to the reviewer.

_Avoid_: priority, level, tier.

## Checkpoint pause

A stop the reviewer chooses at the end of a decision category in which at
least one review decision was answered `change`, because the decisions in
later categories may change once the author acts on it. The remaining
decisions are deferred, not moot, and the drafts so far may be posted.

Not a synonym for an early stop: an early stop is forced by a proven
dependency and makes the remaining decisions moot.

## Review round

One pass of the review-decisions skill over one head of a pull request, with
its own protocol. After a checkpoint pause and new commits by the author, the
next round classifies the new head from scratch and links the previous
round's protocol; earlier answers are not carried over.

## Slop signal

One entry, `SL1` to `SL7`, in the fixed list of patterns that mark filler in a
skill: text that costs tokens and attention without changing what the agent
does. The list lives in `skills/improve-skill/references/slop-signals.md`;
the skill audit checklist points to it by ID (B2, B4, D3, B8–B10). Signals
describe structure, not vocabulary, so they apply to a skill in any language.

Not a synonym for a finding: a slop signal is a pattern in the rubric, a
candidate or finding is one place in one skill that matches it.

## Candidate

One place in one skill that `improve-skill` proposes to change: a numbered
entry citing a slop-signal or checklist ID, its `path:line`, the quoted text
and a proposed action. The author records each as accepted, rejected or
load-bearing before the rewrite.

Not a synonym for a finding: a finding is a defect an audit reports, a
candidate is a proposal awaiting the author's decision. Not a Consolidation
candidate either.

## Rule inventory

The list of every rule and branch in a skill before a rewrite, each mapped
afterwards to its place in the new text or marked as struck by the author. An
unmapped item blocks delivery. It costs no model runs, and it catches a lost
rule but not shifted emphasis or tone.

Not a synonym for a behavior diff: the inventory compares texts, the behavior
diff compares runs.

## Behavior diff

Running a skill's old snapshot and its rewritten version against the same
prompts, grading each run's assertions, and comparing the results per
prompt. A deviation is an assertion that passed for the old version and
failed for the new one; it names the prompt and the section whose candidates
caused it.

Not a synonym for a rule inventory: the behavior diff spends model runs and
catches shifted emphasis the inventory misses.

## PR context

The JSON record one fetch of a pull request produces: its identity, files,
diff, base-commit contents, comments and review state. The risk policy, the
review and the publish plan all read it, and it travels between workflow steps
as `context.json`.

Not a synonym for the issue-triage context: `issue_triage.py` writes its own
`context.json` with a separate `schema_version`.

## Task

A kind of work the factory performs, defined once and run many times: review,
triage, implement, Rework, Retro, Consolidation. A task may work on a ticket,
a pull request, or the repository as a whole.

_Avoid_: job, workflow, action, as names for the task. A workflow file and its
jobs are where a task is wired up, not the task.

## Run

One execution of a task on one runner, from its trigger to its finish,
treated as a black box. A run
triggers further runs directly, through the orchestrator, or by changing the
ticket tracker or the git host. A run never waits for a human: it ends, and
the human's later change to the ticket tracker or the git host triggers a new
run. Here the ticket tracker and the git host are both GitHub.

_Avoid_: session

## Rework

The task that fixes a `concerns` or `block` review on a same-repository
`agent/` pull request: one model run fixes only the handed findings and
pushes, which starts a new review. After two rounds the pull request goes to
a person ([ADR-0015](docs/adr/0015-rework-task.md),
[ADR-0026](docs/adr/0026-rework-serves-all-agent-branches.md)).

Not a synonym for a review round of `review-decisions`, which a person runs.

## Fix task

The model-free task that files each failed or timed-out factory run as one
`factory-failure` issue, deduplicated by a failure signature; a repeat
comments on the open issue ([ADR-0016](docs/adr/0016-fix-task.md)).

Not a fix: it reports the failure; a person posts an agent brief to fix it.

## Conflict merge

The task that merges main into a conflicted `agent/`, `maintenance/` or
`claude/` pull request on the daily schedule or in a manual run with
`dry_run: false`; a push to main only plans. One model run resolves the
conflicted files, and a merge commit is pushed only if the checks pass, else a
person takes over ([ADR-0040](docs/adr/0040-conflict-merge-task.md)).

Not the Fix task, which files failed runs, and not Rework, which fixes review
findings.

_Avoid_: conflict fix, rebase, update branch.

## Retro

The task that reads one merged agent pull request in about ten and proposes
rules to add to the factory's instruction texts, as one pull request. It is
additive and works from one incident
([ADR-0017](docs/adr/0017-retro-task.md),
[runbook](docs/agents/retro.md)).

Not a synonym for Consolidation: Retro adds rules from one incident,
Consolidation shortens and corrects one file from signals across many runs.

## Consolidation

The weekly task that shortens and corrects one instruction file or one skill
per run: it removes or changes rules, each change citing exactly one piece of
evidence (dead reference, duplicate, contradiction, override pattern). Its
pull request is always merged by hand, never auto-merged
([ADR-0030](docs/adr/0030-consolidation-task.md),
[runbook](docs/agents/consolidation.md)).

_Avoid_: dream, dreaming (GitHub's name for the Copilot feature it copies).

## Consolidation candidate

An instruction file one Consolidation run may select: a Markdown file the
caller's editable paths name that is no dot-path, vendored file or protected
skill. The gate's `--candidates` list, `GateView.candidates` and
`consolidation_candidates.py` use the word in this sense only
([runbook](docs/agents/consolidation.md#selection)).

Not a synonym for a candidate of `improve-skill`: that is a proposed change
to one place in a skill, this is a whole file the gate may pick.

## Implementer claim

The implementer run's first write: `scripts/implementer_claim.py` creates
branch `agent/issue-<n>`, or recovers one left behind, and builds only on
`claimed` or `reclaimed`. The [implementer intake](#implementer-intake)
and the capacity gate stop a run with no contract, open blockers or no
capacity ([outcomes](docs/agents/implementer-queue.md#implementer-claim)).

Not a synonym for `ready-for-agent`: the label asks for a run, the claim is
the run taking the issue.

## Implementer intake

The per-issue checks the implementer claim and the implementer queue share:
whether a pull request holds the issue, whether it has a contract by a person
with write access, whether its blockers are done, and the branch rule (a
branch with commits of its own beyond the default branch goes to a person; an
empty one waits while a session claim is less than 24 hours old,
`held-by-session`).
`implementer_intake.assess` reads them and writes nothing; the claim acts on
the answer, the queue reports it as a skip reason.

Not the capacity gate: each caller asks about working runs itself.

## Agent brief

The latest comment on an issue by an owner, member or collaborator with a
`## Agent Brief` heading. The implementer builds to it and the PR review
checks the pull request against it (`scripts/agent_brief.py`).

Not the triage bot's draft brief, which a person must post.

## Reach path

A path whose change reaches every installed agent or steers the factory:
workflows, the review prompt and risk policy, the installer, instructions,
the guards and `scripts/check_*`. `REACH_PATHS` in `scripts/pr_risk.py` is
the list ([ADR-0032](docs/adr/0032-reach-concerns-human-release.md)).

Not a synonym for `risk:high`: the risk label sorts every pull request; the
reach list is a narrower set of paths.

## Review gate

The rule that keeps `pr-review/verdict` red when a pull request touching a
reach path gets `concerns` or `block`, until the maintainer adds
`human:released`; a push revokes the release
([status](docs/agents/pr-review-verdict-status.md#review-gate),
[ADR-0032](docs/adr/0032-reach-concerns-human-release.md)).

Not a review: the gate holds a merge on the review's verdict.

## Medium tier

The `risk:medium` pull requests that may auto-merge while `PR_AUTO_MERGE` is
`medium`: only tests, unprotected skills (not their scripts or `SKILL.md`
frontmatter), plugins, the catalogue and low docs, at most 300 lines in 20
files, no deletion, rename or binary file
([ADR-0038](docs/adr/0038-medium-auto-merge-tier.md)).

Not a risk level: the pull request keeps `risk:medium`, but once the bot arms
it, it gets no `needs-review`.

## Brake

What stops a trigger from flooding the repository with changes: automated
checks, automated review and human review. Each automated trigger is added
throttled and every loop of runs is capped before a person
([software-factory skill](.claude/skills/software-factory/SKILL.md#start-slow)).

Not a guard: a guard blocks one tool call in one session.
