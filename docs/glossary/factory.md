# Glossary: Software factory

The automated tasks that triage, implement, review and maintain this repository,
and what keeps them in bounds. Part of the [glossary](../../GLOSSARY.md); terms
here are canonical vocabulary.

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

## Review criteria

The rules a reviewer applies to assess a change. The factory PR review and
interactive code review share the coding standards and review conventions in
`instructions/`. A caller may add repository-specific rules.

## Harness

The factory job prompt that governs how the model handles inputs, which
actions it can take and what output it must return. When a criterion and the
harness conflict, the harness takes precedence.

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

## Reading card

The short German card (`Lesekarte`) that the lesekarte skill, or a second model
in the PR review, writes for one state of a change:
what the system does differently afterwards, the faults for
the agent, at most three places a person should read, and a [lane](#lane). A
new head commit needs a new card.

Not a review: what the card does not mention is unchecked. Not a card of the
review-decisions skill either, which holds one review decision.

## Lane

What a reading card says comes first: `Zurück` (the agent fixes the faults),
`Lesen` (a person reads the named places) or `Durch` (neither has to).

Not a review verdict and not a risk label: a lane approves nothing.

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
a person ([ADR-0015](../adr/0015-rework-task.md),
[ADR-0026](../adr/0026-rework-serves-all-agent-branches.md)).

Not a synonym for a review round of `review-decisions`, which a person runs.

## Fix task

The model-free task that files each failed or timed-out factory run as one
`factory-failure` issue, deduplicated by a failure signature; a repeat
comments on the open issue ([ADR-0016](../adr/0016-fix-task.md)).

Not a fix: it reports the failure; a person posts an agent brief to fix it.

## Conflict merge

The task that merges main into a conflicted `agent/`, `maintenance/` or
`claude/` pull request on the daily schedule or in a manual run with
`dry_run: false`; a push to main only plans. One model run resolves the
conflicted files, and a merge commit is pushed only if the checks pass, else a
person takes over ([ADR-0040](../adr/0040-conflict-merge-task.md)).

Not the Fix task, which files failed runs, and not Rework, which fixes review
findings.

_Avoid_: conflict fix, rebase, update branch.

## Retro

The task that reads one merged agent pull request in about ten and proposes
rules to add to the factory's instruction texts, as one pull request. It is
additive and works from one incident
([ADR-0017](../adr/0017-retro-task.md),
[runbook](../agents/retro.md)).

Not a synonym for Consolidation: Retro adds rules from one incident,
Consolidation shortens and corrects one file from signals across many runs.

## Consolidation

The weekly task that shortens and corrects one instruction file or one skill
per run: it removes or changes rules, each change citing exactly one piece of
evidence (dead reference, duplicate, contradiction, override pattern). Its
pull request is always merged by hand, never auto-merged
([ADR-0030](../adr/0030-consolidation-task.md),
[runbook](../agents/consolidation.md)).

_Avoid_: dream, dreaming (GitHub's name for the Copilot feature it copies).

## Consolidation candidate

An instruction file one Consolidation run may select: a Markdown file the
caller's editable paths name that is no dot-path, vendored file or protected
skill. The gate's `--candidates` list, `GateView.candidates` and
`consolidation_candidates.py` use the word in this sense only
([runbook](../agents/consolidation.md#selection)).

Not a synonym for a candidate of `improve-skill`: that is a proposed change
to one place in a skill, this is a whole file the gate may pick.

## Implementer claim

The implementer run's first write: `scripts/implementer_claim.py` creates
branch `agent/issue-<n>`, or recovers one left behind, and builds only on
`claimed` or `reclaimed`. The [implementer intake](#implementer-intake)
and the capacity gate stop a run with no contract, open blockers or no
capacity ([outcomes](../agents/implementer-queue.md#implementer-claim)).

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
workflows, the review's prompts and risk policy, the installer, instructions,
the guards and `scripts/check_*`. `REACH_PATHS` in `scripts/pr_risk.py` is
the list ([ADR-0032](../adr/0032-reach-concerns-human-release.md)).

Not a synonym for `risk:high`: the risk label sorts every pull request; the
reach list is a narrower set of paths.

## Review gate

The rule that keeps `pr-review/verdict` red when a pull request touching a
reach path gets `concerns` or `block`, until the maintainer adds
`human:released`; a push revokes the release
([status](../agents/pr-review-verdict-status.md#review-gate),
[ADR-0032](../adr/0032-reach-concerns-human-release.md)).

Not a review: the gate holds a merge on the review's verdict.

## Medium tier

The `risk:medium` pull requests that may auto-merge while `PR_AUTO_MERGE` is
`medium`: only tests, unprotected skills (not their scripts or `SKILL.md`
frontmatter), plugins, the catalogue and low docs, at most 300 lines in 20
files, no deletion, rename or binary file
([ADR-0038](../adr/0038-medium-auto-merge-tier.md)).

Not a risk level: the pull request keeps `risk:medium`, but once the bot arms
it, it gets no `needs-review`.

## Brake

What stops a trigger from flooding the repository with changes: automated
checks, automated review and human review. Each automated trigger is added
throttled and every loop of runs is capped before a person
([software-factory skill](../../.claude/skills/software-factory/SKILL.md#start-slow)).

Not a guard: a guard blocks one tool call in one session.
