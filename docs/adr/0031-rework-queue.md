# ADR-0031: A review stopped by the Rework lock waits on its pull request until the lock frees

## Status

Accepted (2026-12-06) by the maintainer. Supersedes in part
[ADR-0015](0015-rework-task.md) (a capacity stop wrote nothing and started no
later round) and [ADR-0026](0026-rework-serves-all-agent-branches.md) (a
manual run retries). One working rework run, the round cap, every other gate
decision and [ADR-0029](0029-review-retry-after-usage-limit.md)'s "a retried
review starts no Rework" stand. Amended 2026-12-25: before it
looks at the queue, `next` sets `needs-review` on its run's own pull request if
the round pushed nothing, and the gate does so on a stop that only the issue
shows. Without it nobody learned that no agent was coming.

## Context

On 2026-12-06 pr-review run 47622992298 gave #1222 (head `08ff248`) `concerns`
at 07:27:55Z. Rework gate run 47623090775 stopped at 07:29:14Z with "another
rework run is working", #1221's round 2 (07:28:51–07:39:59Z), and no later
event started Rework for #1222.

## Decision

- **Queue.** On that stop the gate posts one comment per head marked
  `<!-- rework-queued head:<sha> -->`. Only the workflow bot's markers count.
- **Wake-up.** The model-free job `next` runs after every gate that ran, once
  its run no longer counts as working. If no other rework run works, it takes
  the oldest queue comment whose pull request is open, passes the gate's pull
  request checks, carries `review:concerns` or `review:block`, and whose live
  head is the queued head with no round or handoff marker. It edits the marker
  out, then dispatches the caller with `pr=<n>`; a failed dispatch puts it back.
  Of two runs that end together, the later one's `next` dispatches; if both
  find no run working, both may dispatch the same pull request, and the round
  marker stops the second gate, so it is reworked once.
- **The dispatched run** is a manual run: the gate reads the latest
  `pull_request_target` review of the live head and decides as for any review,
  so a newer head, a close or another verdict cancels the item, and the round
  marker keeps it to one round. `allowed_bots` admits `github-actions`, the
  actor of a `GITHUB_TOKEN` dispatch.

## Considered options

- **A `concurrency` group.** Rejected: it keeps one pending run and cancels the
  older one, so a third collision loses a review.
- **A gate that waits for the lock.** Rejected: a runner per queued review, for
  up to an hour each.
- **A schedule, or a new review.** Rejected: GitHub delays and skips scheduled
  runs (review-retry had not fired as of 2026-12-06 08:57Z), and a new review
  spends a model run only to recover one.

## Consequences

- Rework stays serial; each run whose gate ran adds one short model-free job.
- The caller grants `actions: write`; other repositories' callers need it with
  their next pin bump, or their runs fail to start.
- Any workflow of the repository with `actions: write` can start Rework by
  dispatch; the gate re-checks the number it names.
- **Accepted gap:** a dispatched run starts no `workflow_run` (#858), so the Fix
  task does not file it when it fails. Its `next` job still runs. The queue
  marker is gone once the dispatch succeeds, so a dispatched run that fails
  before its gate decides (no review artifact, a failed download), or a failed
  restore after a failed dispatch, drops the item. The started comment says so
  and asks for a manual run when no round comment follows.
