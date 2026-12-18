# ADR-0035: The implementer queue retries a run the usage limit failed, once

## Status

Accepted (2026-12-18) by the maintainer, since commits 91952147 and
486b2370 implement it on main; proposed 2026-12-07. The
maintainer chose option (c) of #1276 on 2026-12-07: retry a usage-limit
failure, and ignore an empty agent branch. The window and the bound below
were this ADR's proposal. It applies the
pattern of [ADR-0029](0029-review-retry-after-usage-limit.md) to the
implementer queue (#847).

## Context

The queue skipped every issue whose latest implementer run failed
(`run-failed`), so that a failing issue is not dispatched again and again. A
run that failed on HTTP 429 from the subscription's usage limit therefore
waited for a person. #1232 waited a day, and dotfiles #152 did the same. The run's
`RUN FAILED: Claude API rate limit (HTTP 429)` check annotation
(`agent_run_report.py`) names the cause but no reset time.

## Decision

- **Read the reason as the Fix task does.** For a latest run that concluded
  `failure`, the queue reads the first failed job's check annotations and
  normalizes the reason with `factory_failure_policy`. Only the usage-limit
  line counts. The job needs `checks: read`. A 403 on the annotations, a
  cancelled or timed-out run, a run without an `id` or `updated_at`, or any
  other reason (529, turn limit, a crash) stays `run-failed`.
- **Wait the window.** The annotation names no reset, so the queue treats the
  reset as 5 hours after the run ended (`updated_at`). This is ADR-0029's rule
  for an unread 5-hour reset. Until the window has passed, the issue is skipped
  as `usage-limit`. After that, the hourly schedule or any other queue start
  dispatches it. No waiter job is needed, because the queue already runs hourly.
- **One retry per failed run.** ADR-0029 records its retry with a marker per
  head. Here the record is the retry itself, which becomes the issue's newest
  run. If an earlier run of the issue on the page failed too (successful,
  skipped, cancelled and timed-out runs in between do not count), the latest
  one was the retry, and the issue waits for a person as `run-failed`. A second 429 in a
  row, such as a weekly limit, costs one more short run, not a loop.

## Considered options

- **Read the reason from the Fix task's factory-failure issue.** This needs
  only `issues: read`. Rejected: it depends on a Fix caller, and a later run
  appears there only as a run marker in a comment.
- **Retry at once, as the run ends.** Rejected: the limit is still active, so
  the retry would hit the same 429.
- **No bound beyond the window.** Rejected: a weekly limit would start a
  failing run every 5 hours for days, each one filed by the Fix task.

## Consequences

- Each caller's `start-next` job grants `checks: read`. If the reusable
  workflow asks for a scope its caller lacks, the queue run fails to start. So
  dotfiles and repo-maintenance add the scope in or before the pin bump that
  picks this up.
- A failed latest run costs the queue two more reads (jobs and annotations)
  for each waiting issue that has one.
- A retried run that fails on the limit again is filed by the Fix task as
  before, and waits for a person.

## Amendment (2026-12-15): a run that never started is no attempt

A billing block failed the implementer runs for dotfiles #196-#200 within two
seconds each, and the queue then skipped them as `run-failed` until a person
dispatched them by hand (#1459).

- **No attempt.** A failed run whose first failed job carries GitHub's
  annotation `The job was not started because …` counts as no run at all. The
  queue passes over it and judges the issue by the runs before it; with none,
  the issue is dispatchable. It is neither the newest run's failure nor a spent
  usage-limit retry.
- **The signal is the annotation, not the job's shape.** Such a job also has
  zero steps and an empty `runner_name`, but so does a job that failed on a
  configuration error, which must stay `run-failed`. The annotation line names
  the not-started cause only.
- **Unreadable reads as started.** A 403, a 404 or an odd payload leaves the
  run a started failure, as for the usage-limit reason, so the queue never
  retries blindly.
- **Cost.** Telling a started failure from one that never started needs the
  jobs and annotations reads for each failed run the decision looks at,
  including an earlier failure that would spend the retry.
