# ADR-0039: The triage sets `ready-for-agent` itself under a daily cap

## Status

Accepted (2026-12-14) by the maintainer on #1442. Supersedes the rejected
option "the bot sets `ready-for-agent` itself" of
[ADR-0013](0013-automated-issue-triage.md) and
[ADR-0028](0028-triage-ready-for-human-only-when-binding.md); the rest of both
stands. Inert until a caller sets `TRIAGE_READY_FOR_AGENT_DAILY_CAP`.

## Context

Both ADRs waited for the recommendations to prove right. Measured on
2026-12-14 over the 102 agents issues created since 2026-12-06: 29 got a
`ready-for-agent` recommendation and the maintainer set the label on 16; all
23 of the 29 that are resolved closed as completed. The maintainer never set
`ready-for-agent` against another recommendation. 70 of the 102 got no triage
comment, for causes not separated (the turn cap fixed in #1423, bot-authored
issues, issues opened by sessions).

## Decision

`publish` replaces `needs-triage` with `ready-for-agent` when all hold:

1. The caller's variable `TRIAGE_READY_FOR_AGENT_DAILY_CAP` is a positive
   integer N; unset, `0` or anything else means a recommendation only.
2. The triage is complete (status `ok`) and recommends `ready-for-agent`.
3. The issue carries `needs-triage`, read again just before the first write;
   without it publish writes nothing.
4. Fewer than N issues got `ready-for-agent` from `github-actions[bot]` in
   the last 24 hours, counted model-free from the repository's issue events
   (`labeled`, newest first). A failed or malformed count sets no label.
   Every `ready-for-agent` label from `github-actions[bot]` counts, also one
   another workflow set with `GITHUB_TOKEN`; that fails safe.

The cap is best-effort: the publish job's concurrency group is per issue,
so triage runs on different issues that overlap can each count below N and
set the label, which can exceed N by the number of overlapping runs.

At the cap or after a failed count, the issue keeps `needs-triage` and the
comment says why and that the maintainer can set the label. Manual and
`relabel` runs follow the same rules. Unchanged: who is triaged
(`TRUSTED_ASSOCIATIONS`), `needs-info`, `ready-for-human`, `wontfix`. A
re-triage after a `needs-info` answer has no `needs-triage` at the write, so
it only moves the issue back. The issue body is the implementer's contract,
not the bot's draft brief. Code: `scripts/issue_triage_policy.py` (rules),
`scripts/issue_triage_ready.py` (count).

A label set with `GITHUB_TOKEN` starts no `labeled` workflow, so publish then
dispatches the caller's implementer queue
(`factory_handoff.IMPLEMENTER_QUEUE_WORKFLOW`, `dry_run=false`) once, on the
default branch, through `scripts/workflow_dispatch.py`. That needs
`actions: write` on the publish job and in every triage caller's cap. A
failed dispatch keeps the label and goes to the run summary. The cap needs
the implementer queue caller from the onboarding templates: without an
enabled one every dispatch fails and no hourly run starts the issue.

## Considered options

- **Recommendation only.** Rejected: the maintainer copied recommendations.
- **No cap.** Rejected: the cap brakes the chain from issue to a pull request
  that may use the medium auto-merge tier of
  [ADR-0038](0038-medium-auto-merge-tier.md).
- **A count from the model or a file.** Rejected: the model holds no GitHub
  token and a runner keeps nothing; the issue events are the record.

## Consequences

- A wrong recommendation costs at most N implementer runs a day and pull
  requests the maintainer rejects.
- After a failed dispatch the issue waits for the queue's hourly run, which
  runs late at times
  ([implementer queue](../agents/implementer-queue.md#implementer-queue)).
- A triage caller pinned past the dispatch must grant `actions: write`, or
  GitHub refuses to start the triage, with or without the variable.
