# PR review auto-merge

For the repository maintainer: when the PR review's `publish` job enables
GitHub's native auto-merge, who owns it, and when the bot takes it back. The
rest of the operation is in the [PR review runbook](pr-review-runbook.md).
Why, and its limits: [ADR-0011](../adr/0011-pr-review-merge-exception.md),
[ADR-0025](../adr/0025-small-skill-edits-low-risk.md),
[ADR-0044](../adr/0044-self-merge-by-lane.md).

## Gates

`publish` enables auto-merge only when every gate holds on the re-fetched
data:

- the repository variable `PR_AUTO_MERGE` is `true` or, meaning the same, `medium`;
- every changed file is free (see the [self-merge list](#self-merge-list));
- the review is complete (`ok`, not partial) with verdict `pass`, and its
  [reading card](../adr/0043-reading-card.md) is in lane `Durch`;
- the pull request comes from this repository, is not a draft, targets the
  default branch and GitHub reports it mergeable;
- the head SHA is unchanged since the assessment;
- no human review requests changes, and `do-not-merge` is absent;
- the head branch does not start with `agent/consolidation-`. A Consolidation
  run removes and rewrites rules in instruction texts, and a small edit to an
  unprotected skill would otherwise be free. Its
  pull request always waits for a human merge, whatever its files and verdict
  (spec #1201).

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
enabled": the run stays green, the maintainer is asked and the sticky comment
says auto-merge could not be armed. The maintainer merges by hand. The bot
never merges directly.

## Self-merge list

`.github/self-merge-paths.txt` at the base commit names the files that may merge
without a click. A line is one `fnmatch` pattern for the whole path, in which `*`
also matches `/`; `!` holds what it matches; `#` begins a comment. A file is free
when a line frees it and none holds it, in any order. So a new path waits, and
without the list every file does. Let a line name a kind of file, such as
`docs/*.md`, not a whole folder: a new script below it would be free too.

Whatever the list says, a file waits when it lies under `.github/`, is removed,
renamed or binary, or belongs to a skill, also below `plugins/<name>/`, that
`.github/protected-skills.txt` names (without that file: to any skill). So do a
skill's `scripts/` and a `SKILL.md` whose frontmatter changes. The whole pull
request waits when its diff was cut, when it adds or changes a symbolic link, and
when it touches a skill and adds a command that Claude Code runs while it loads
the skill (`` !`command` `` or a block that starts with `` ```! ``).

To switch it on in another repository, keep this order. An older pin still goes
by the risk label, and GitHub waits for nothing but the required checks.

1. Commit a `.github/self-merge-paths.txt` with that repository's own paths.
2. Raise the pin of its review workflow to a commit that reads the list.
3. Require the status `pr-review/verdict` and the repository's own checks. A
   private repository on GitHub Free [cannot](../factory/cross-repo.md), so stop
   there.
4. Allow auto-merge in the repository settings.
5. Set the variable `PR_AUTO_MERGE` to `true`.

## After a bot merge

GitHub records a merge done by auto-merge that `GITHUB_TOKEN` enabled as merged
by `github-actions[bot]`. Three things that follow a person's merge do not
happen then:

- **No workflow starts.** The merge triggers no `push` workflow on `main`
  (`ci.yml`, `maintenance-gate.yml`, `pages.yml`). CI on `main` and
  Pages, built from `skills.json` and `site/`, run again with the next human push. The closed pull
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
