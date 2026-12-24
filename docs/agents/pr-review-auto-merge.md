# PR review auto-merge

For the repository maintainer: when the PR review's `publish` job enables
GitHub's native auto-merge, who owns it, and when the bot takes it back. The
rest of the operation is in the [PR review runbook](pr-review-runbook.md).
Why, and its limits: [ADR-0011](../adr/0011-pr-review-merge-exception.md),
[ADR-0025](../adr/0025-small-skill-edits-low-risk.md),
[ADR-0038](../adr/0038-medium-auto-merge-tier.md).

## Gates

`publish` enables auto-merge only when every gate holds on the re-fetched
data:

- the repository variable `PR_AUTO_MERGE` is exactly `true` or `medium`;
- the effective risk is `low`, or, with `medium`, it is `medium` and the pull
  request is in the medium tier below;
- the review is complete (`ok`, not partial) with verdict `pass`;
- the pull request comes from this repository, is not a draft, targets the
  default branch and GitHub reports it mergeable;
- the head SHA is unchanged since the assessment;
- no human review requests changes, and `do-not-merge` is absent;
- the head branch does not start with `agent/consolidation-`. A Consolidation
  run removes and rewrites rules in instruction texts, and a small edit to an
  unprotected skill would otherwise qualify as `risk:low` under ADR-0025. Its
  pull request always waits for a human merge, whatever its risk and verdict
  (spec #1201).

**Medium tier.** Every changed path carries one of
`pr_auto_merge.MEDIUM_TIER_LABELS` (read through `pr_risk._classify_path`):
`tests`, `skills` of a skill not in `.github/protected-skills.txt` (an
unreadable list protects every skill), `plugins`, `catalogue`, `docs` or
`maintenance-reports`. As for a small skill edit, no file lies under a skill's
`scripts/` (`pr_risk_skills.SKILL_SCRIPT`) and no `SKILL.md` frontmatter may
change. No size escalation applies (at most 300 changed lines and 20 files),
and no file is removed, renamed or binary. Once the bot arms a tier pull
request, it adds no `needs-review`, and the sticky comment says in one
sentence that it auto-merges in the medium tier instead of collapsing the
bot's verdict for a human (`pr_auto_merge.armed_in_medium_tier`).

The required checks are not a gate in the script (decision A). The default
ruleset requires the six checks of [setup step 6](pr-review-runbook.md#setup); native auto-merge
waits for them and merges only when they pass. Pending checks never disable the bot's auto-merge; a failing check
blocks the merge. Since 2026-12-06 `allowlist / allowlist`, the task
allowlist check (ADR-0030), is also required, so a red allowlist check
blocks native auto-merge.

The write is GitHub's GraphQL `enablePullRequestAutoMerge` with merge method
`MERGE` (a merge commit) and `expectedHeadOid` pinned to the assessed head.
It has no field for deleting the branch, and GitHub does not apply the
repository setting `delete_branch_on_merge` [after a bot merge](#after-a-bot-merge).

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
request whose checks are already done, and on one with a failing check
(amendment of 2026-12-09 in ADR-0011). `publish` treats either refusal as "not
enabled": the run stays green, `needs-review` is added and the sticky comment
says auto-merge could not be armed. The maintainer merges by hand. The bot
never merges directly.

## After a bot merge

GitHub records a merge done by auto-merge that `GITHUB_TOKEN` enabled as merged
by `github-actions[bot]`. Three things that follow a person's merge do not
happen then:

- **No workflow starts.** The merge triggers no `push` workflow on `main`
  (`ci.yml`, `maintenance-gate.yml`, `pages.yml`). Pages is built from
  `skills.json` and `site/`, which are never low risk, so the site is
  unaffected. CI on `main` runs again with the next human push. The closed pull
  request starts none either: `hand-part-follow-up.yml` had 0 runs after six
  bot merges (2026-12-24).
- **The linked issue stays open**, in 7 of 7 cases by 2026-12-24.
- **The head branch stays**, after all 20 bot merges from 2026-11-18 to
  2026-12-24, although `delete_branch_on_merge` is on.

In agents the [clean-up](implementer-queue.md#clean-up) job makes up for the
last two (`scripts/factory_clean_up.py`, #1607). Each run looks at the bot
merges of the last 14 days into the default branch:

- It closes as completed every issue that GitHub would have closed for the pull
  request's body, unless a person reopened the issue since the merge. The
  closing starts no queue run, so an issue that waited for this one starts with
  the next run.
- It deletes the head branch while it still sits on the merged head; a branch
  that moved on stays.

The job keeps every branch that an open pull request comes from or goes to: a
delete through the API closes that pull request, although GitHub's documentation
says it moves to another base ([cli/cli#1168](https://github.com/cli/cli/issues/1168)).

A repository that only calls the reusable review has no such job; there a
person closes the issue and deletes the branch.
