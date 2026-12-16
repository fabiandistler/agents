# ADR-0014: Agent runs that write move from Claude Code scheduled tasks to GitHub Actions

## Status

Accepted (2026-11-10) by the maintainer. Narrows the reasoning of
[ADR-0012](0012-pr-review-on-claude-subscription.md) and
[ADR-0013](0013-automated-issue-triage.md), which rejected
`anthropics/claude-code-action` for jobs that only need to read; both
decisions stand for the PR review and the issue triage.

Amended 2026-11-15 (#858): the implementer queue (#801) starts the
implementer too, by a `workflow_dispatch` with `GITHUB_TOKEN`, whose actor is
`github-actions[bot]`. The implementer's action step lists that bot in
`allowed_bots`, and the action runs no write-access check for a
`workflow_dispatch`. "Only a person starts the implementer" below now holds
for the label path only.

Amended 2026-11-15 (#863): a run the queue dispatched starts no
`workflow_run` workflow, so the reusable implementer has a second, model-free
job, `follow-up`, which dispatches the caller's queue and Fix task after such a
run. That job alone holds `actions: write`; the model job keeps the read-only
token below. The caller's cap therefore grants `actions: write`: GitHub refuses
to start a run whose called job asks for more than the caller allows.

## Context

Two agent runs of this repository ran as Claude Code scheduled tasks in the
maintainer's cloud account (checked 2026-11-10):

- **Implementer** ("Software factory"): a GitHub event trigger on
  `ready-for-agent`; one issue becomes one pull request.
- **Skill audit** ("Weekly skill audit"): the 8th and the 22nd of each month,
  following [`docs/agents/skill-audit.md`](../agents/skill-audit.md).

The PR review and the issue triage already run in GitHub Actions. The
software factory was split across two orchestrators, with its run history,
prompts and failures in two places, and the scheduled tasks' prompts lived
outside the repository, unreviewed and unversioned.

Unlike the review and the triage, these runs must write: claim a branch, push,
open a pull request, comment on and relabel issues. A model-free publisher
cannot take over those writes without rebuilding each task as a patch
artifact plus a publisher script.

A third task, the weekly `repo-maintenance` run, stays a scheduled task: it
reads the plugin from the private `fabiandistler/repo-maintenance`, which the
Actions token cannot reach without a personal access token.

Verified 2026-11-20 at the pinned `anthropics/claude-code-action@4fa93a8`
(v1.0.271): the token exchange sends only the job's OIDC token
(`src/github/token.ts:103-123`), and the App token is "sandboxed to the
current repository only" (`docs/faq.md:180-182`, `docs/security.md:19-21`).
[ADR-0019](0019-remove-claude-mention-workflow.md) checked the same pin on
2026-11-15 and lists the token's write scopes.

## Decision

`.github/workflows/implementer.yml` (whose job, since #790, is the reusable
`.github/workflows/factory-implementer.yml` of
[ADR-0018](0018-reusable-factory-workflows.md)) and
`.github/workflows/skill-audit.yml` run the pinned `anthropics/claude-code-action` on the maintainer's Claude
subscription (`CLAUDE_CODE_OAUTH_TOKEN`, as in ADR-0012). The action
exchanges the job's OIDC token for a **Claude GitHub App** installation token
and gives it to the model as `GH_TOKEN`:

- It reaches this repository only and cannot write workflows.
- Its pushes and pull requests start `ci.yml` and `pr-review.yml`. A
  `GITHUB_TOKEN` push would start neither, so the required checks would never
  report and the PR review never run.
- The job's own token stays read-only: `contents: read`, plus `actions: read`
  in the implementer alone, which `scripts/implementer_claim.py` uses to count
  working runs because the App token cannot be shown to have Actions read.
  `id-token: write` is the only other scope. The implementer's model step passes
  this token as `ACTIONS_READ_TOKEN`; the action already exposes it to that step
  as `DEFAULT_WORKFLOW_TOKEN`, so this adds no token the model could not reach.
  Amended 2026-12-16 (#1475): the implementer job token also holds
  `issues: read` and `pull-requests: read`, used only by
  `scripts/implementer_precheck.py` before the model step. Every write still
  goes through the App token.

The prompts are versioned in the workflow files. The skill audit's prompt
only points at its runbook, as the scheduled task's did.

## Considered options

- **Model/publisher split, as in the PR review.** The model edits a checkout
  without any GitHub token; a model-free job pushes its patch and opens the
  PR. Safer, but each task needs its own publisher with tests, and the
  publisher still needs an App token or a personal access token for the
  checks to start. Not chosen: several days of work for runs that today
  already hold full rights in the cloud session.
- **`github_token: ${{ secrets.GITHUB_TOKEN }}`.** Scoped by the job's
  `permissions`, but its pull requests start no workflows (GitHub docs,
  "Triggering a workflow from a workflow"). Rejected.
- **Keep the scheduled tasks.** Rejected by the maintainer: everything in one
  place.

## Consequences

- The model holds a write token. A prompt injection in an issue, a comment or
  a fetched page can make it push a branch, open a pull request or comment.
  The brakes: the prompts' hard limits; the PR merge guard
  (`scripts/pr_merge_guard.py`), which loads from `.claude/settings.json`
  because the action reads project settings (since #790 the implementer loads
  it, with the default-branch push guard, through the action's `settings`
  input: `scripts/agent_run_settings.json`, rendered by
  `scripts/agent_run_settings.py`); branch protection with the
  required checks; the automated PR review; and the human merge.
- Only a person starts the implementer: the job skips labels added by a bot,
  and claude-code-action checks that the actor has write access.
- Only a person with write access writes what the implementer builds.
  `scripts/implementer_claim.py` writes the contract file from the latest
  comment by an owner, member or collaborator containing a `## Agent Brief`
  heading, or without one from a trusted author's issue body and the trusted
  comments. Text by anyone else stays data, and an outsider's issue without a
  trusted brief stops as `no-contract`.
- Runs draw on the subscription limits, shared with interactive use, the PR
  review and the triage. The implementer runs on `opus`, the audit on
  `sonnet`, as the scheduled tasks did.
- No push notification. A run that writes `RUN FAILED` or no summary fails
  its job, and GitHub notifies about failed runs. The summary is on the run
  page.
- The action is pinned to a commit SHA; Dependabot (`github-actions`) moves it.
- Scheduled workflows run on the default branch only and are disabled after
  60 days without repository activity in a public repository.
- The scheduled tasks are disabled, not deleted, after each workflow's first
  green manual run.
