# ADR-0030: Consolidation task beside Retro, without auto-merge

## Status

Accepted (2026-12-05) by the maintainer, in a grilling session; recorded
2026-12-06 from spec #1201. Builds on [ADR-0017](0017-retro-task.md) (Retro),
[ADR-0018](0018-reusable-factory-workflows.md) (reusable factory workflows)
and [ADR-0024](0024-review-rework-retro-on-opus.md) (`opus` for the tasks
that judge). Narrows [ADR-0025](0025-small-skill-edits-low-risk.md): a
Consolidation pull request never auto-merges, whatever its risk. Procedure
and PR body format: [`docs/agents/consolidation.md`](../agents/consolidation.md).

## Context

The factory's instruction texts only grow. Retro reads one merged agent pull
request in ten and adds rules to the review prompt, the triage prompt, the
runbooks under `docs/agents/` and `AGENTS.md`. Nothing removes a rule that has
gone stale, merges two rules that say the same thing, or fixes a rule that a
newer ADR contradicts. Nothing reads patterns across many runs either: in the
triage sweep of 2026-12-05, 24 overrides of `ready-for-human` to
`ready-for-agent` came from one triage-prompt rule, and only a manual sweep
found that.

GitHub ships this capability for Copilot as Copilot Dreaming (public preview,
2026-10-28): it reads past sessions and review feedback, then opens pull
requests against instruction files that remove duplicates and correct
outdated guidance.

## Decision

A new task, Consolidation, runs weekly beside Retro. Retro adds rules from one
incident; Consolidation shortens and corrects one instruction file per run,
from signals aggregated over many runs.

- **One file per run.** A model-free gate picks the instruction file or skill
  with the most signals since the watermark; the least recently consolidated
  file wins a tie. It ends without a model run when that file has neither
  signals nor dead references, when a model run already succeeded this ISO week, or
  when an `agent/retro-*` or `agent/consolidation-*` pull request is open.
- **One piece of evidence per change**, from a closed list: dead reference
  (found by a deterministic check before the model runs), duplicate with the
  other location, contradiction with a link to the newer ADR or rule, or an
  override pattern with at least three linked overrides. A rule backed by an
  ADR goes only with a superseding ADR. "Seems unnecessary" is no evidence.
- **Watermark on GitHub.** The label `consolidation:done`, set by the gate
  before the model starts, as `retro:done` is for Retro. There is no state
  file: a run's only memory is the ticket tracker, the git host and the
  orchestrator.
- **Never auto-merge.** Every Consolidation pull request, on an
  `agent/consolidation-<date>` branch, goes through the PR review and a human
  merge. The auto-merge decision refuses any head branch that starts with
  `agent/consolidation-`, even one that ADR-0025 would rate low risk. A task
  that deletes rules always passes a human.
- **Allowlist enforced by a check.** A deterministic check fails a
  Consolidation or Retro pull request whose diff touches a path outside the
  caller's editable paths, and a Consolidation pull request that changes more
  than one instruction file or skill. Never `.github/`, `.claude/`, `.git/` or a vendored
  file; a change wanted there goes into the PR body as proposed text.
- **Retro and Consolidation never overlap.** Retro's gate also ends while an
  `agent/consolidation-*` pull request is open, so the two never edit the same
  file against each other.
- **Reusable workflow, `opus` by default.** Like Retro: a `workflow_call`
  workflow with a thin caller (`./` here, pinned to a commit SHA in other
  repositories), the model overridable by a repository variable.

## Considered options

- **Extend Retro.** Rejected: Retro is additive and works from one incident;
  Consolidation is subtractive and periodic over one file. One run that both
  adds and deletes rules is hard to review.
- **Adopt GitHub Copilot Dreaming.** Rejected: it reads only Copilot sessions
  and writes Copilot-internal review guidance, so it does not help a factory
  that runs on Claude. Its memory tier does not fit a stateless factory. The
  part worth copying is the pull request against instruction files.
- **A memory store written without review.** Rejected: it would give runs a
  memory outside the ticket tracker, the git host and the orchestrator, and
  let a model change what agents read without a human seeing it.
- **Touch all instruction files per run.** Rejected: the diff would be too
  large to review in one sitting. One file per run, picked by signal count,
  sends the run where it helps most and starves no file.

## Consequences

- The workflow files are added by hand: the App token cannot write
  `.github/workflows/`. The auto-merge exclusion is a change to a high-risk
  module, so the maintainer makes it too. No Consolidation run starts before
  both have merged.
- Auto-merge is excluded for Consolidation pull requests, so each one costs
  the maintainer a review, even a one-line removal.
- The allowlist check enforces only once it is required. The maintainer adds
  `allowlist / allowlist` to the `default` ruleset's required checks after
  the merge ([runbook setup](../agents/pr-review-runbook.md#setup), step 6).
  Until then it only reports, and native auto-merge, which waits only for
  required checks, can merge a `risk:low` Retro pull request whose
  allowlist check is red. Note of 2026-12-06: `allowlist / allowlist` is
  now required (runbook setup step 6), so a red allowlist check holds
  back auto-merge.
- Consolidation runs only in this repository at first. Rollout to other
  repositories waits until four Consolidation pull requests in a row merged
  without the maintainer's own rework.
- A rejected proposal comes back only with new evidence: closed, unmerged
  Consolidation pull requests of the last 90 days and the maintainer's closing
  comment reach the next run as signals.
