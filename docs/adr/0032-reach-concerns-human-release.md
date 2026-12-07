# ADR-0032: Reach-path concerns wait for the maintainer's `human:released`

## Status

Accepted (2026-12-06), implemented in #1221. Decided by the maintainer in a
grilling session on 2026-12-05 (#1199). Tightens the verdict status of
[ADR-0011](0011-pr-review-merge-exception.md), which it partly supersedes, and
reuses the bot-sender rule of [ADR-0027](0027-review-rerun-label.md),
narrowed to the maintainer's own account.

## Context

The PR review advises but never stops a merge. Between 2026-10-10 and
2026-12-05 the 414 merged pull requests received no approving or
change-requesting human review, and the ruleset `default` requires none.
`pr-review/verdict` turns green for every verdict; `review:block` was never
applied. 39 agent pull requests merged while at `review:concerns`, 34 of them
`risk:high`, with a median of 40 minutes from opening to merge.

The two costliest follow-ups both merged at `concerns` on paths that reach
every installed agent or steer the factory itself: #842 weakened
`scripts/check_secret_argv.py` (fixed in #849), and #946 let anyone with the
triage role hand an audit finding to the implementer (fixed in #949). One came
from the factory, the other from an interactive session.

Gating on `risk:high` alone does not fit the maintainer's time: 102 of the 163
labelled agent pull requests since 2026-11-09 were high, about 25 a week.
Practitioner guidance on reviewing agent pull requests agrees on one point,
that a human approves the merge, and otherwise recommends spending review
effort by risk (summarized in #1199).

## Decision

- **Reach paths.** One list, `REACH_PATHS` in `scripts/pr_risk.py`:
  `.github/workflows/`, `scripts/pr_review_prompt.md`, `scripts/pr_risk.py`,
  `install.sh`, `scripts/install/`, `instructions/`, the `merge-guard` and
  `secret-guard` plugins and their scripts (`scripts/pr_merge_guard.py`,
  `scripts/secret_read_guard.py`, `scripts/secret_paths.py`), and
  `scripts/check_*`. A rename counts its old path too. An empty or
  unreadable file list, or a context that fails validation, counts as reach:
  it hides what the change touches.
- **Gate.** When a pull request touches a reach path and its verdict is
  `review:concerns` or `review:block`, `publish` sets `pr-review/verdict` to
  `failure` until the maintainer releases it with the label `human:released`.
  A `pass` stays green, an unavailable review stays `error`, and nothing else
  sets `failure`. This holds for every author: factory runs and interactive
  sessions alike. A fork pull request gets no model verdict, so the gate
  never holds it; the maintainer reviews it.
- **Only the maintainer releases.** A `human:released` label added by a sender
  of type `Bot`, or by any account other than the maintainer's, releases
  nothing. `publish` reads the pull request's issue events
  (`scripts/pr_release.py`): the latest `labeled` event for the label must
  come from a `User` with the maintainer's login (`MAINTAINER_LOGIN` in
  `scripts/pr_actions.py`), so a later label event by anyone else undoes the
  release. The check cannot tell the maintainer from an agent session that
  acts under the maintainer's account (see Consequences).
- **A push revokes the release.** On a push the `hold` job removes
  `human:released` with the `review:*` labels; the gate applies to the new
  head. Should the hold not run or fail, the release still covers only its
  own head: the maintainer's event counts only when it is newer than the push
  of the head commit, read from the head branch's repository activity, and
  newer than the latest force push. The committer date would not do: the
  pusher sets it. A label event, `review:rerun` included, keeps the release.
- **Basis.** The maintainer releases on judgement after reading the review
  comment. No written answer per finding is required.
- **Unchanged.** The admin bypass of the ruleset stays as the emergency exit.
  There is no fixed review cadence; `needs-review` shows what waits.

## Options rejected

- **Gate every `risk:high` pull request.** About 25 a week; the gate would be
  waved through.
- **GitHub approval instead of a label.** GitHub forbids approving one's own
  pull request, and 153 of 214 agent pull requests run under the maintainer's
  account.
- **No override, Rework until `pass`.** Leaves a false positive no way out
  while Rework is capped at two rounds.
- **Turn off the admin bypass.** The maintainer keeps it for emergencies.

## Consequences

- Expected 3–6 gated pull requests a week; #842 and #946 would have stopped.
- The gate depends on the maintainer reading the review comment before
  labelling. A removal review about eight weeks after rollout counts gated
  pull requests per week, the share released without any change after the
  stop (above 80 % marks a ritual: sharpen the review or remove the gate) and
  follow-up fixes on reach paths.
- **Open gap: agent sessions under the maintainer's account.** The actor
  check tells the maintainer apart from bots, the App and other accounts, not
  from an interactive agent session that acts with the maintainer's own
  token, as 153 of 214 agent pull requests did (#946 among them). Such a
  session can add `human:released` (`gh pr edit --add-label`, `gh api`, a
  GitHub MCP tool) and release its own reach-path pull request. As of
  2026-12-06 nothing stops it: the merge guard `scripts/pr_merge_guard.py`,
  which the `merge-guard` plugin and `scripts/opencode/pr-merge-guard.js`
  run, blocks only merges and enabling auto-merge, and the rule that an
  interactive agent never adds the label stands only in the
  [review gate runbook](../agents/pr-review-verdict-status.md#review-gate),
  not in `AGENTS.md` or `instructions/`. Out of scope here; a possible
  follow-up extends the merge guard to block adding `human:released`.
  (2026-12-07, #1232: the merge guard now blocks adding the label through
  `gh pr|issue edit --add-label`, `gh pr create --label`, `gh api` and `curl`
  label writes, and tool calls with a `labels` argument. Still open: GraphQL
  mutations that take label node IDs (`addLabelsToLabelable`, `labelIds` on
  `updateIssue`/`updatePullRequest`/`createIssue`; a documented gap), a `gh` alias or script file, and sessions without the guard.)
- The workflow part of #1199 is not built: no `publish` runs on the `labeled`
  event for `human:released`, so the label alone changes no status. Until it
  does, the maintainer adds `review:rerun` after the release, or dispatches
  the review with `"dry_run": "false"`, which costs one more model run; the
  new review publishes, and a gated verdict turns green with the release.
  The implementer may not edit `.github/workflows/`, so that change needs an
  interactive session or the maintainer.

## Amended (2026-12-06): opencode adapters are reach paths

Decided by the maintainer: the opencode adapters of the two guards,
`scripts/opencode/pr-merge-guard.js` and
`scripts/opencode/secret-read-guard.js`, are reach paths too. Each adapter runs
its guard before every opencode tool call, so an adapter that stops calling it
turns the guard off for opencode while the guard itself stays unchanged.
Before, both were `risk:high` (`hook-script`) but not reach, and the gate did
not hold a pull request that defused one. `REACH_PATHS` names the two files,
not all of `scripts/opencode/`. The list under Decision stands otherwise.

## Amended (2026-12-06): the workflow part is built

The last bullet under Consequences no longer holds. When a person adds
`human:released`, the model-free `release` job of `factory-pr-review.yml`
re-evaluates `pr-review/verdict` without a review; a bot sender starts
nothing. It takes the verdict from the head's own gated status, which
`publish` set on that commit, the reach flag from `pr_risk.py` and the
release from `pr_release.py`, and writes the status `publish` would write.
A head without a status, any other status or anyone else's label gets no
write. The job holds the read scopes of `assess` and `statuses: write`, and
never touches a label or auto-merge. A release no longer needs
`review:rerun`.

## Amended (2026-12-07): the merge guard's new modules are reach paths

#1232 split the merge guard: `scripts/merge_guard_hook.py` holds the hook
entry the harness configs carry, and `scripts/release_label_guard.py` holds
the checks that block adding `human:released`. Both belong to the guard the
Decision lists, so `REACH_PATHS` names them next to
`scripts/pr_merge_guard.py`. The list under Decision stands otherwise.
