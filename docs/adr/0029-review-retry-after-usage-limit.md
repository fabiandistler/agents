# ADR-0029: A sweep re-runs a review that a usage limit left unavailable

## Status

Accepted (2026-12-05) by the maintainer. Adds a trigger to the PR review of
[ADR-0011](0011-pr-review-merge-exception.md) and
[ADR-0018](0018-reusable-factory-workflows.md), beside the person's label of
[ADR-0027](0027-review-rerun-label.md). [ADR-0015](0015-rework-task.md),
[ADR-0026](0026-rework-serves-all-agent-branches.md) and ADR-0027 stand
unchanged.

Amended (2026-12-06) by the maintainer: the hourly schedule got no run in its
first 7 hours, as GitHub drops scheduled runs under load, so the sweep also
starts when a `pr-review` run completes, and a waiter sweeps at a reset due
within 5h40m (*A completed review starts the sweep*).

Amended (2026-12-06) by the maintainer: a private repository pays for
each job in runner minutes, so a caller may turn the waiter off (*A caller
may turn the waiter off*).

## Context

From 2026-11-21 to 2026-12-05, 53 of the factory's 522 model jobs got HTTP 429
from the subscription's usage limit, and 45 of them were PR reviews. Each
review came out `review:unavailable` and waited until a person added
`review:rerun` after the reset. The CLI names the limit and its reset in its
error, such as `You've hit your 5-hour limit · resets 2:50pm (UTC)` or
`You've hit your weekly limit · resets Dec 5, 9pm (UTC)`; the comment only
said that the provider was at its limit.

## Decision

- **The comment names the reason.** On a 429, `pr_review.py` reads the limit,
  5-hour or weekly, and its reset from the CLI message into the artifact's
  `provider_limit`, and the summary names both. An unread 5-hour reset counts
  as five hours after the failure, rounded up to the next whole minute; an
  unread weekly reset stays unknown. A
  reset further away than the limit's window (5 hours, 7 days) counts as
  unread. `publish` adds `<!-- review-limit head:<sha> limit:<kind>
  resets:<UTC minute|unknown> -->` to the sticky comment. Any other cause, such
  as a 529, a 429 without that message, a turn limit or a missing token, gets
  no marker.
- **A clock re-runs the review.** A model-free reusable workflow,
  `factory-review-retry.yml`, runs hourly at a fixed minute, when a
  `pr-review` run completes, and on a manual run, which is a dry run by
  default. It holds only `GITHUB_TOKEN`. It looks at
  each open, ready, same-repository pull request labelled `review:unavailable`.
  It re-runs the review when the sticky comment's marker names the live head
  and a reset at least a minute past, and no `<!-- review-retry head:<sha> -->` names
  that head. It posts that marker first, then dispatches `pr-review.yml` with
  `pr=<n>` and `dry_run=false`. A label set with `GITHUB_TOKEN` starts no run,
  but "`workflow_dispatch` and `repository_dispatch` events always create
  workflow runs"
  ([GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token#when-github_token-triggers-workflow-runs)).
  A dispatched review that is not a dry run publishes the verdict status, the
  labels and the comment as a push review does: `pr_publish.py --live` reads
  no event.
- **A completed review starts the sweep.** A `workflow_run` start writes, as
  the clock does, and reads nothing of the run but its completion. When a
  reset still lies ahead and is due within 5h40m, a waiter job sleeps until
  it and the sweep runs again: GitHub-hosted runners end a job after 6 hours
  ([limits](https://docs.github.com/en/actions/reference/limits)). Writing
  sweeps share one concurrency group: at most one runs at a time, and a newer
  one replaces a sweep still pending. A newer `sweep` does the same work and
  computes the wait again; a `sweep-at-reset` retries but starts no waiter
  (see Consequences). The waiter
  has its own group with `cancel-in-progress`, so the waiter of the newest
  run replaces an older one, which cancels only a sleep. A later reset is
  left to the clock and the next completed review.
- **A caller may turn the waiter off.** The input `wait_for_reset`, default
  `true`, skips `wait` and `sweep-at-reset` when `false`; a reset is then
  retried at the first start after it. In a private repository each job
  draws from the owner's included compute, $12 a month on GitHub Free, about
  2,000 minutes of a Linux runner at $0.006, and GitHub rounds each job up to
  a whole minute
  ([runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing)).
  An hourly clock alone bills about 720 minutes a month, and the waiters up
  to about 340 for each usage-limit episode. dotfiles, private on GitHub
  Free, billed about 511 job-minutes from 2026-12-01 to 2026-12-06 by a rough
  count; its caller moves to a sweep every 6 hours without the waiter.
  agents is public, pays nothing for runner minutes, and keeps the waiter.
- **One retry per head, three per sweep.** The retry marker is written before
  the dispatch, so a failed write never doubles a run; a failed dispatch spends
  the head's retry, and the red run says why (see Consequences for who sees
  it). Each sweep re-runs at most 3 pull
  requests, the earliest reset first. In this repository the largest backlog
  was 12 pull requests waiting for one reset. The retries spend the window
  that interactive sessions share, and each head gets one retry: 12 reviews at
  the reset could hit the limit again and lose every retry. Three an hour clear
  12 in four hours, inside the next 5-hour window.
- **Fail closed.** No marker, two markers, a marker for another head, an
  unknown or future reset, a retry marker for the head, a draft (a dispatch
  skips the draft check and `hold`) or a fork: the sweep leaves the pull
  request alone and logs why.

## Considered options

- **The `review:rerun` label set with `GITHUB_TOKEN`.** Rejected: it starts no
  workflow.
- **The label set with the Claude App token.** Rejected: ADR-0027 starts
  nothing for a `Bot` sender, and lifting that opens the label to every agent
  run.
- **Rework also follows dispatched reviews.** Rejected for now: its gate, its
  policy and `locate_run` read only `pull_request_target` runs and their head,
  and a dry run also uploads a review artifact.
- **Wait for the reset inside the review job.** Rejected: a weekly reset can
  be days away, longer than a job may run.
- **A claude.ai scheduled task or an external cron service** (2026-12-06).
  Rejected: it needs a token outside the repository; the waiter needs none.

## Consequences

- **Accepted gap: no Rework after a retry.** Rework reads only
  `pull_request_target` reviews, so a retried review that ends in `concerns`
  or `block` waits for a person, with a real verdict instead of
  `unavailable`. Of the 45 reviews that got a 429, 2 were on `agent/` branches.
  Lifting that filter would not be enough: the sweep dispatches with
  `GITHUB_TOKEN`, and the completion of a run so dispatched starts no
  `workflow_run` workflow (#858, [ADR-0016](0016-fix-task.md)).
- A retry that hits the limit again stays unavailable until a person adds
  `review:rerun`.
- **Accepted gap: a retry starts no sweep.** A review the sweep dispatched
  with `GITHUB_TOKEN` starts no `workflow_run` (#858). So a pull request over
  the cap of 3, or with a later reset than the waiter's, waits for the clock
  or for the next review that a push or a person starts.
- **Accepted gap: a sweep at the reset starts no waiter.** `sweep-at-reset`
  computes no wait, so a reset still ahead after its retries waits for the
  clock or the next completed review. When it replaces a pending `sweep` in
  the shared concurrency group, that sweep's waiter is lost the same way.
- A waiter holds one runner for up to 5h40m. Each completed review starts a
  new one while a reset lies ahead, so the replaced runs show as cancelled;
  the Fix task files only failed and timed-out runs.
- A dispatched run shares the push's concurrency group: a push during a retry
  cancels the retry, and a retry dispatched right after a push cancels that
  push's review and reviews the new head itself.
- The Fix task watches the sweep: a red `review-retry` run, such as a failed
  dispatch that has spent that head's retry, is filed as a `factory-failure`
  issue. Another repository gets this once its `fix-task.yml` lists
  `review-retry`.
- **Accepted gap: a red retried review files no issue.** For the same reason
  as Rework, the Fix task never sees a dispatched review finish. A second 429
  would file nothing anyway; any other failure leaves the pull request with
  `needs-review` and a red `pr-review` run of event `workflow_dispatch`, and
  the sweep does not retry that head again. The person who sees it adds
  `review:rerun`.
- repo-maintenance, dotfiles and home get the caller with their next pin bump.
  Until then their comments carry the marker and nothing reads it.
