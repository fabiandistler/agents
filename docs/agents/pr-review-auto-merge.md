# PR review auto-merge

For the repository maintainer: when the PR review's `publish` job enables
GitHub's native auto-merge, who owns it, and when the bot takes it back. The
rest of the operation is in the [PR review runbook](pr-review-runbook.md).
Why, and its limits: [ADR-0011](../adr/0011-pr-review-merge-exception.md),
[ADR-0025](../adr/0025-small-skill-edits-low-risk.md).

## Gates

`publish` enables auto-merge only when every gate holds on the re-fetched
data:

- the repository variable `PR_AUTO_MERGE` is exactly `true`;
- the effective risk is `low` and the review is complete (`ok`, not partial)
  with verdict `pass`;
- the pull request comes from this repository, is not a draft, targets the
  default branch and GitHub reports it mergeable;
- the head SHA is unchanged since the assessment;
- no human review requests changes, and `do-not-merge` is absent;
- the head branch does not start with `agent/consolidation-`. A Consolidation
  run removes and rewrites rules in instruction texts, and a small edit to an
  unprotected skill would otherwise qualify as `risk:low` under ADR-0025. Its
  pull request always waits for a human merge, whatever its risk and verdict
  (spec #1201).

The required checks are not a gate in the script (decision A). The default
ruleset requires the five checks of [setup step 6](pr-review-runbook.md#setup); native auto-merge
waits for them and merges only when they pass. Pending checks never disable the bot's auto-merge; a failing check
blocks the merge. Setup step 6 also makes `allowlist / allowlist`, the task
allowlist check (ADR-0030), a required status check. Until the maintainer
has done that, it only reports: a Retro pull request that leaves its
editable paths can still auto-merge on a red allowlist check.

The write is GitHub's GraphQL `enablePullRequestAutoMerge` with merge method
`MERGE` (a merge commit) and `expectedHeadOid` pinned to the assessed head.
Branch deletion comes from the repository setting `delete_branch_on_merge`.

**Ownership.** The bot adds `auto-merge:bot` when it enables auto-merge. An
active auto-merge without that label belongs to a human: the bot never takes
it over and never disables it. The one exception is `do-not-merge`
(decision B), which disables any auto-merge, whoever enabled it. The label
goes on before the enable and comes off after the disable, and neither write
follows a failed one, so a failed run never leaves the bot's auto-merge
without its label (ADR-0011, amendment of 2026-11-15).

**Revocation.** On a push, `hold` disables the bot's auto-merge at once, before
the new head is reviewed (GitHub keeps auto-merge on when someone with write
access pushes). `publish` then decides afresh for the new head. A worse
verdict or any failed gate disables the bot's auto-merge and removes
`auto-merge:bot`. While GitHub still computes mergeability, the bot neither
enables nor disables.

**Already mergeable (decision D).** GitHub refuses to arm auto-merge on a pull
request whose checks are already done. `publish` treats the refusal as "not
enabled": the run stays green, `needs-review` is added and the sticky comment
says auto-merge could not be armed. The maintainer merges by hand. The bot
never merges directly.

**Bot merges start no workflows.** A merge done by auto-merge that
`GITHUB_TOKEN` enabled triggers no `push` workflow on `main` (`ci.yml`,
`maintenance-gate.yml`, `pages.yml`). Pages is built from `skills.json` and
`site/`, which are never low risk, so the site is unaffected. CI on `main`
runs again with the next human push.
