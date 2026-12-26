# Architecture Decision Records

Each ADR records one decision about this repository's own structure, with the
evidence and the options that were rejected. Read the ADR for the reasoning;
this index only points and shows the status.

Status values: **Proposed** (recorded, not decided), **Accepted**, **Amended**
(the decision stands with a later correction), **Superseded** (no longer
governs; the replacement ADR or current record is named).

| ADR | Status | Decision |
|---|---|---|
| [0001](0001-refactoring-skill-scope.md) | Accepted (2026-09-05) | Reduce `refactoring` to finding refactoring targets: one auto skill with the churn script and two discipline notes. |
| [0002](0002-keep-architecture-router.md) | Accepted (2026-09-13) | Keep the `architecture` category behind one router with its sub-skills as members. |
| [0003](0003-looks-easy-trigger-floor.md) | Accepted (2026-09-13) | Accept the auto-trigger floor for requests that look easy; stop chasing them with description rewrites. |
| [0004](0004-distribution-channels-per-surface.md) | Superseded in part (2026-10-22) by [0010](0010-claude-marketplace-hybrid.md) | One distribution channel per install surface. The `claude` row stands; the `codex` and `opencode` rows do not. |
| [0005](0005-release-pr-version-model.md) | Accepted (2026-09-19); amended 2026-12-06 (generic repositories: a `VERSION` file, periodic release PRs); `tag` mode superseded in part (2026-12-07) by [0034](0034-release-on-merge.md) in opted-in repositories | `release-pr` uses a corrected per-PR version bump and stops at the PR, or tags after the merge. |
| [0006](0006-skill-eval-prompts.md) | Accepted (2026-09-27); strict CI since 2026-10-19 | Every auto or router skill ships `skills/<name>/evals.json`; command skills are exempt. |
| [0007](0007-ai-ml-router-recall.md) | Accepted (2026-10-30) | Keep the `ai-ml` router: routed reached the expected member 61/70 against flat 45/70. |
| [0008](0008-fork-improve-codebase.md) | Accepted (2026-10-13); A/B gate passed | Fork `improve-codebase` into the catalogue instead of patching the vendored command. |
| [0009](0009-fork-pr-description.md) | Superseded (2026-10-20); amended same day | Fork `pr-description` instead of patching `pr`. The skill was removed; Pocock's `pr` is vendored again. |
| [0010](0010-claude-marketplace-hybrid.md) | Accepted (2026-10-22); amended for `secret-guard`; supersedes [0004](0004-distribution-channels-per-surface.md) in part | `claude` gets plugins from the marketplace only; `codex` and `opencode` keep `install.sh`. |
| [0011](0011-pr-review-merge-exception.md) | Accepted (2026-10-28); amended 2026-11-07 (decisions A–D), 2026-11-11 (five required checks), 2026-11-15 (low set, label write order), 2026-12-06 (allowlist the sixth required check) and 2026-12-24 (run records low); inert until `PR_AUTO_MERGE=true`; low set superseded in part (2026-12-05) by [0025](0025-small-skill-edits-low-risk.md), verdict status on reach paths (2026-12-06) by [0032](0032-reach-concerns-human-release.md), the rejected medium option (2026-12-14) by [0038](0038-medium-auto-merge-tier.md), the risk limits (2026-12-25) by [0044](0044-self-merge-by-lane.md) | One model-free CI publisher may enable native auto-merge for gated PRs; interactive agents still never merge. |
| [0012](0012-pr-review-on-claude-subscription.md) | Accepted (2026-11-09); superseded in part (2026-11-26) by [0023](0023-pr-review-reads-the-base-tree.md) and (2026-12-05, the default model) by [0024](0024-review-rework-retro-on-opus.md) | The PR review runs `claude -p` on the maintainer's Claude subscription instead of OpenCode Zen. The tool-less call in an empty directory no longer stands. |
| [0013](0013-automated-issue-triage.md) | Accepted (2026-11-10); amended 2026-12-14 (an unavailable triage posts one notice); rejected option superseded (2026-12-14) by [0039](0039-triage-sets-ready-for-agent.md) | New issues by collaborators get an automated triage comment; the bot sets only `needs-info`, the maintainer every other state. |
| [0014](0014-agent-runs-in-github-actions.md) | Accepted (2026-11-10); reason for keeping `repo-maintenance` out verified 2026-11-20 | The implementer and the skill audit run in GitHub Actions through `claude-code-action` with the Claude GitHub App token, not as Claude Code scheduled tasks. |
| [0015](0015-rework-task.md) | Accepted (2026-11-14); amended the same day (the gate's `pull-requests: write`); default model superseded (2026-12-05) by [0024](0024-review-rework-retro-on-opus.md), scope by [0026](0026-rework-serves-all-agent-branches.md); capacity stop superseded (2026-12-06) by [0031](0031-rework-queue.md) | A model-free gate starts at most two model rounds that fix a non-pass review's findings on an `agent/issue-<n>` pull request, then hands it to a person. |
| [0016](0016-fix-task.md) | Accepted (2026-11-14); amended the same day (Rework and Retro watched), 2026-11-15 (queue-dispatched runs reported by the implementer's follow-up), 2026-11-20 (implementer queue watched; a dispatched queue run reports its own failure), 2026-12-05 (a review red only from a usage limit is not filed), 2026-12-06 (Consolidation and review-retry watched) and 2026-12-13 (new issues start in `ready-for-human`) | A model-free Fix task files each failed factory run as one issue per failure signature; a fix attempt stays a human-started implementer run. |
| [0017](0017-retro-task.md) | Accepted (2026-12-10); proposed 2026-11-14; default model superseded (2026-12-05) by [0024](0024-review-rework-retro-on-opus.md) | A daily, throttled Retro run turns about one merged agent PR in ten into one proposed change to the factory's own instruction texts. |
| [0018](0018-reusable-factory-workflows.md) | Accepted (2026-11-11, recorded 2026-11-14); amended 2026-12-06 (App token's rights in targets proven) and 2026-12-07 (release row, [0034](0034-release-on-merge.md); App and secret in repo-maintenance proven) | The factory's tasks are `workflow_call` workflows in this repository; other repositories call them through thin callers pinned to a commit SHA. |
| [0019](0019-remove-claude-mention-workflow.md) | Accepted (2026-11-15) | The `@claude` mention workflow is removed: its App token could write and its thread input came from anyone; no workflow starts `claude-code-action` from a comment or review. |
| [0020](0020-audit-finding-issues.md) | Accepted (2026-11-23) | The skill audit files one `audit-finding` issue per skill; its body becomes the implementer's contract once a person adds `ready-for-agent`. |
| [0021](0021-triage-sets-ready-for-human.md) | Accepted (2026-11-26); prompt guidance superseded (2026-12-05) by [0028](0028-triage-ready-for-human-only-when-binding.md) | The triage bot also sets `ready-for-human`; `ready-for-agent` and `wontfix` stay with the maintainer. Partly supersedes 0013. |
| [0022](0022-improve-skill-command.md) | Accepted (2026-11-26) | `improve-skill` refactors one skill against slop signals owned by the skill; a rule inventory checks the rewrite by default, a `skill-creator` behavior diff on request. |
| [0023](0023-pr-review-reads-the-base-tree.md) | Accepted (2026-11-26) | The PR review model reads a checkout of the base commit with Read, Grep and Glob, to find unchanged files that still state a changed rule. Partly supersedes 0012. |
| [0024](0024-review-rework-retro-on-opus.md) | Accepted (2026-12-05) | The PR review, Rework and Retro default to `opus`, the implementer's model; triage and skill audit stay on `sonnet`. Partly supersedes 0012, 0015 and 0017. |
| [0025](0025-small-skill-edits-low-risk.md) | Accepted (2026-12-05) | A pull request of at most 20 lines that changes only low-set files and the Markdown of skills outside `.github/protected-skills.txt`, with no `SKILL.md` frontmatter change, is low risk. Partly supersedes 0011. Since 0044 the risk decides no merge. |
| [0026](0026-rework-serves-all-agent-branches.md) | Accepted (2026-12-05); capacity stop superseded (2026-12-06) by [0031](0031-rework-queue.md) | Rework serves every same-repository `agent/<name>` pull request; only `agent/issue-<n>` reads an issue. Partly supersedes 0015. |
| [0027](0027-review-rerun-label.md) | Accepted (2026-12-05) | A person adding `review:rerun` re-runs the PR review of the current head as a push would; `publish` takes the label off. A rerun of a reworked head starts no second Rework round. |
| [0028](0028-triage-ready-for-human-only-when-binding.md) | Accepted (2026-12-05); rejected option superseded (2026-12-14) by [0039](0039-triage-sets-ready-for-agent.md) | Triage recommends `ready-for-human` only for access, manual testing, another repository or a step the implementer may not take; an expensive open decision is `needs-info`, a reversible one `ready-for-agent`. Partly supersedes 0021. |
| [0029](0029-review-retry-after-usage-limit.md) | Accepted (2026-12-05); amended (2026-12-06) | A review that a usage limit (HTTP 429) left unavailable names the limit and its reset; a sweep (hourly, after each review run, and by a waiter, which a caller may turn off, at a reset within 5h40m) re-runs it once per head after the reset by `workflow_dispatch`, at most 3 per sweep. Rework does not follow the retry. |
| [0030](0030-consolidation-task.md) | Accepted (2026-12-05); allowlist check required since 2026-12-06 | A weekly Consolidation run shortens and corrects one instruction file per run, each change citing one piece of evidence; its pull request never auto-merges. Narrows 0025. |
| [0031](0031-rework-queue.md) | Accepted (2026-12-06) | A review the Rework lock stopped is queued on its pull request; the next rework run's model-free `next` job dispatches it once no rework run works. Partly supersedes 0015 and 0026. |
| [0032](0032-reach-concerns-human-release.md) | Accepted (2026-12-06) | A pull request that touches a reach path and is at `review:concerns` or `review:block` keeps `pr-review/verdict` red until the maintainer adds `human:released`; a push revokes it. Partly supersedes 0011. |
| [0033](0033-review-round-starts-from-scratch.md) | Accepted (2026-12-07) | After a checkpoint pause and a new head, the review-decisions skill starts a new review round that classifies the new head from scratch, carries no answer over and closes the previous round's protocol as superseded. |
| [0034](0034-release-on-merge.md) | Accepted (2026-12-07) | In a GitHub repository whose workflow calls `factory-release.yml`, merging a release PR is the release approval: a model-free run with the job's `GITHUB_TOKEN` waits up to 60 minutes for the merge commit's push checks, then tags it and publishes the release. Partly supersedes 0005. |
| [0035](0035-implementer-retry-after-usage-limit.md) | Accepted (2026-12-18); proposed 2026-12-07 | The implementer queue dispatches again, once, an issue whose latest run failed on the usage limit, 5 hours after that run ended; a second failure waits for a person. |
| [0036](0036-api-key-before-subscription-token.md) | Accepted (2026-12-13) | The PR review and the issue triage run the CLI on an optional `ANTHROPIC_API_KEY` first, so a Max plan's monthly API credits pay, and fall back once to `CLAUDE_CODE_OAUTH_TOKEN` when that call fails. Amends 0012 and 0013. |
| [0037](0037-ddd-writes-project-local-pattern-rules.md) | Accepted (2026-12-14) | The `ddd` skill records a bounded context's business-logic pattern in a project ADR and copies that pattern's coding rules into a pattern rules block in the project's root `AGENTS.md`, instead of a global instruction fragment; its review checks code against the recorded pattern. |
| [0038](0038-medium-auto-merge-tier.md) | Accepted (2026-12-14); amended the same day (skill scripts and frontmatter out; no `needs-review` once armed); superseded 2026-12-25 by [0044](0044-self-merge-by-lane.md), but for the clean-up job | With `PR_AUTO_MERGE=medium` the publisher may also arm auto-merge on a medium pull request whose paths are tests, unprotected skills (not their scripts or frontmatter), plugins, the catalogue or low docs, with at most 300 lines in 20 files and no deletion, rename or binary file. Partly supersedes 0011. |
| [0039](0039-triage-sets-ready-for-agent.md) | Accepted (2026-12-14); inert until `TRIAGE_READY_FOR_AGENT_DAILY_CAP` is set | Under a caller's daily cap the triage bot sets `ready-for-agent` itself, counted model-free from the issue events; a failed count sets no label. Supersedes a rejected option of 0013 and 0028. |
| [0040](0040-conflict-merge-task.md) | Accepted (2026-12-14); departs from [0026](0026-rework-serves-all-agent-branches.md)'s reason for `claude/` branches; amended 2026-12-14 (daily schedule) and 2026-12-15 (fix, push and hand-off jobs; a push run only plans) | A model-free gate finds conflicted `agent/`, `maintenance/` and `claude/` pull requests on the daily schedule or a manual run; one model run per pull request and main commit resolves a merge of main, pushed only if the checks pass, else handed to a person. |
| [0041](0041-workload-identity-federation.md) | Accepted (2026-12-15); amended the same day (API credit only for `claude -p`); inert until `ANTHROPIC_FEDERATION_RULE_ID` is set | With the caller's repository variable `ANTHROPIC_FEDERATION_RULE_ID` set, the review's and the triage's `claude -p` calls run on workload identity federation (the job's GitHub OIDC token) first and move on to the key, then `CLAUDE_CODE_OAUTH_TOKEN`, after a failed call. The `claude-code-action` tasks stay on the token: the Max plan's API credit does not cover the Action. Amends 0012, 0013 and 0036. |
| [0042](0042-pinned-factory-criteria.md) | Accepted (2026-12-16) | Factory model jobs load criteria from the pinned checkout and keep their operating rules in a job harness. |
| [0043](0043-reading-card.md) | Accepted (2026-12-25); amended 2026-12-26 (a fault that stays open is listed once) | After the review a second, cheaper model writes a reading card; its faults become findings and can raise the verdict. The sticky comment opens with it and says whose turn it is; auto-merge needs its lane `Durch`. |
| [0044](0044-self-merge-by-lane.md) | Accepted (2026-12-25) | A pull request merges itself when its review passes, its reading card is in lane `Durch` and `.github/self-merge-paths.txt` frees every changed file. Supersedes 0038 and the risk limits of 0011. |

## Supersession

- **0004 ↔ 0010:** 0010 supersedes the `codex` and `opencode` rows of 0004 and
  its "`install.sh` stops linking skills entirely". The `claude` row of 0004
  still stands.
- **0005 ↔ 0034:** in a repository with a caller of `factory-release.yml`,
  0034 supersedes 0005's confirmed `tag` mode: the merge is the approval,
  and CI tags and releases. Without a caller, 0005 stands unchanged.
- **0009:** superseded. The catalogue ships no PR-description skill; the
  decision text is kept as history. The current position is recorded in
  [`.out-of-scope/pr-description-skill.md`](../../.out-of-scope/pr-description-skill.md).
- **0011 ↔ 0025:** 0025 widens 0011's low set: a small edit to the Markdown of
  a skill that `.github/protected-skills.txt` does not name is low risk too.
  The gates, the publisher and the rest of 0011 stand.
- **0011 ↔ 0032:** 0032 supersedes 0011's "green for any verdict"
  (amendment of 2026-11-11) on reach paths: a `concerns` or `block` verdict
  there keeps `pr-review/verdict` red until the maintainer's
  `human:released`. The status elsewhere, the publisher and the rest of 0011
  stand.
- **0011 ↔ 0038:** 0038 supersedes 0011's rejected option "auto-merge for
  medium risk" for a policy-free tier, only while `PR_AUTO_MERGE` is
  `medium`. `true` stays low-only; the rest of 0011 stands.
- **0011, 0025, 0038 ↔ 0044:** 0044 replaces their risk limits with a list of
  paths and the reading card's lane. The other gates of 0011 stand, and so does
  0025's rule for the risk label.
- **0025 ↔ 0030:** 0030 excludes Consolidation pull requests
  (`agent/consolidation-*`) from auto-merge, whatever their risk. The rest of
  0025 stands.
- **0012 ↔ 0023:** 0023 supersedes 0012's tool-less call in an empty
  temporary directory: the review model reads a base checkout with Read, Grep
  and Glob under `--restricted`. The subscription transport and the rest of
  0012 stand.
- **0012, 0013 ↔ 0036:** the review and the triage try an optional
  `ANTHROPIC_API_KEY` before the subscription token. The rest stands.
- **0012, 0013, 0036 ↔ 0041:** with the caller's
  `ANTHROPIC_FEDERATION_RULE_ID` set, the review and the triage run on
  workload identity federation first and fall back to the key, then the
  token, by themselves. 0041's amendment of 2026-12-15 withdraws its
  change to 0014 and to 0036's rejected option for the action tasks: they
  stay on the token. Unset, the rest stands unchanged.
- **0013 ↔ 0021:** 0021 supersedes 0013's "the bot applies `needs-info`
  only": the bot also sets `ready-for-human`. The rest of 0013 stands.
- **0013, 0028 ↔ 0039:** 0039 supersedes their rejected option: under a
  caller's daily cap the bot sets `ready-for-agent`. The rest stands.
- **0021 ↔ 0028:** 0028 supersedes 0021's consequence that the prompt
  prefers `ready-for-human` when in doubt: it now prefers `ready-for-agent`,
  which stays a recommendation. The bot still sets `ready-for-human`.
- **0015 ↔ 0026:** 0026 supersedes 0015's scope (`agent/issue-<n>` by
  `claude[bot]`): any same-repository `agent/` branch gets Rework, without an
  issue unless it is `agent/issue-<n>`. The rest of 0015 stands.
- **0015, 0026 ↔ 0031:** a capacity stop now queues the review, and a later
  run's `next` job starts it; no manual run is needed. The rest stands.
- **0008:** the A/B gate passed. The runs and their verdict are in
  [`docs/evals/improve-codebase-ab.md`](../evals/improve-codebase-ab.md).
- **0010:** amended for the `secret-guard` plugin, which follows the same
  split as the merge guard, and for `install.sh` installing both guard
  plugins through the `claude` CLI.
