# ADR-0027: A person's `review:rerun` label re-runs the PR review of the current head

## Status

Accepted (2026-12-05) by the maintainer. Adds a trigger to the PR review of
[ADR-0011](0011-pr-review-merge-exception.md) and
[ADR-0018](0018-reusable-factory-workflows.md). The rule of
[ADR-0015](0015-rework-task.md), "one marker per head makes a repeated review
of the same commit a no-op", stands and now covers a rerun.

## Context

A new automated review started only on a push (`opened`, `synchronize`,
`reopened`, `ready_for_review`); a `labeled` event ran only the model-free
`hold` for `do-not-merge`. A verdict whose problem lies outside the diff went
stale: on #1165 the only concern was a wrong pull request body, fixed after the
review, and the only way to a fresh verdict was an empty commit. The factory's
task list names the missing trigger: the review starts when "a PR opens with no
automated review yet, or a human labels it"
(`.claude/skills/software-factory/EXAMPLE-TASKS.md`).

## Decision

- **Trigger.** A person adding `review:rerun` runs `assess`, `review` and
  `publish` of `factory-pr-review.yml` for the current head, as a push would:
  same policy, artifacts and verdict status. A label from a sender of type
  `Bot`, such as an agent run, starts nothing. `hold` is unchanged.
- **The label comes off.** It shares the verdict prefix, so `publish` takes it
  off with the stale `review:*` labels, and a push's `hold` does too. A last
  `publish` step removes it again through `pr_apply.py`, also after a failed or
  aborted publish; a label already gone, or never created, is no error. Adding
  it again re-runs. A failed or skipped assessment skips `publish`; the label
  stays.
- **Concurrency.** Label events keep one group per label name: a rerun and a
  push review never cancel each other, so a rerun cannot cut a push's `hold`
  short, and neither touches the `do-not-merge` hold. A push during a rerun
  aborts the rerun's `publish` (`head_sha_changed`); two reviews of one head
  both publish, and the later one stands.
- **Rework.** The rerun is a successful `pull_request_target` run with a review
  artifact, so the gate reads it like any review, and `locate_run`, which picks
  runs by artifact, finds it. A rerun of a head that already had a round stops
  with "a rework round already ran for this head; only a review of a new commit
  can start another": the model fixed or declined those findings on this very
  commit. Only a person can add the label, so nothing loops, and the stop spends
  no round.
- **Callers.** This repository's caller, the onboarding template and the callers
  in repo-maintenance and dotfiles (checked 2026-12-05) subscribe to `labeled`
  already; they need a pin bump and the label, which `publish` never creates.
  The setup wizard creates it; an existing repository creates it once by hand.

## Considered options

- **An empty commit.** Rejected: a commit that changes nothing restarts CI and,
  on an `agent/issue-<n>` pull request, gives Rework a new head.
- **Review on `edited`.** Rejected: a model run per edit of the title or body.
- **`workflow_dispatch` only.** Kept for manual runs, rejected as the answer: it
  needs Actions access and the number, while the stale verdict is noticed on the
  pull request.

## Consequences

- One model run per label added, on the shared subscription; only people with
  triage access can add labels.
- `pull_request_target` runs the base branch's workflow: the trigger works once
  this is on `main`, and in other repositories after their pin bump.
- A rerun added during a push review reviews that head twice.
