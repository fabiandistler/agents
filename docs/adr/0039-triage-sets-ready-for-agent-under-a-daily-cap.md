# ADR-0039: Triage sets `ready-for-agent` itself under a daily cap

## Status

Accepted (2026-12-14) by the maintainer on #1442. Supersedes the rejected
option "the bot sets `ready-for-agent` itself" of
[ADR-0013](0013-automated-issue-triage.md) and
[ADR-0028](0028-triage-ready-for-human-only-when-binding.md). The rest of
both, and [ADR-0021](0021-triage-sets-ready-for-human.md), stands. Inert
until the publish job of `factory-issue-triage.yml` passes the caller's
`TRIAGE_READY_FOR_AGENT_DAILY_CAP` and holds `actions: write`, and the
maintainer sets that variable to a positive integer.

## Context

ADR-0013 and ADR-0028 kept `ready-for-agent` with the maintainer until the
recommendations had proved right. Measured on 2026-12-14 over the 102 agents
issues created since 2026-12-06 (after ADR-0028):

- 29 got a `ready-for-agent` recommendation. The maintainer set the label on
  16 of them. All 23 of the 29 that are resolved closed as completed; none
  closed as not planned or `wontfix`.
- The maintainer never set `ready-for-agent` against a different
  recommendation.
- 70 of the 102 got no triage comment at all. The causes (the turn cap fixed
  in #1423, bot-authored issues, issues opened by sessions) are not
  separated.

## Decision

Triage may set `ready-for-agent` itself in every repository that has an
implementer (agents, repo-maintenance, dotfiles), under a daily cap that is
the brake on the chain from issue to implementer to pull request, which may
then use the medium auto-merge tier of
[ADR-0038](0038-medium-auto-merge-tier.md).

1. **Opt-in per repository.** The caller's repository variable
   `TRIAGE_READY_FOR_AGENT_DAILY_CAP`. Unset, `0` or anything but a positive
   integer: a recommendation only, as before. A positive integer N: the
   publish job may set the label.
2. **When.** Only when the triage is complete (status `ok`), the
   recommendation is `ready-for-agent` under the ADR-0028 rules, the issue,
   re-fetched before the write, carries exactly `needs-triage`, and fewer
   than N `ready-for-agent` labels came from the bot in the last 24 hours.
   The bot then replaces `needs-triage` with `ready-for-agent`.
3. **A model-free count.** `GET /repos/{owner}/{repo}/issues/events`, which
   lists newest first: `labeled` events for `ready-for-agent` by
   `github-actions[bot]` within the last 24 hours. A failed fetch, or a page
   out of that order, fails closed: no label.
4. **Over the cap or after a failed count.** The issue keeps `needs-triage`
   and the recommendation; the comment says why and that the maintainer can
   set the label.
5. **Start the implementer.** A label set with `GITHUB_TOKEN` starts no
   `labeled` run, so publish dispatches the caller's `implementer-queue.yml`
   with `dry_run=false` on the default branch. A failed dispatch keeps the
   label, prints a warning and leaves the run green; the queue's hourly run
   is the fallback, and the comment says so.
6. **Unchanged.** Only issues by `OWNER`, `MEMBER` or `COLLABORATOR` are
   triaged; `needs-info` and `ready-for-human` work as before; `wontfix`
   stays with the maintainer.

The rules live in `scripts/issue_triage_policy.py` (`daily_cap`,
`ready_for_agent_gate`), the count and the dispatch in
`scripts/issue_triage_ready.py`, called from `issue_triage.py publish`.

## Considered options

- **Keep `ready-for-agent` with the maintainer.** Rejected: on the
  measurement above the maintainer added a click per issue and changed no
  outcome.
- **No cap.** Rejected: a wrong prompt or a burst of issues would start
  implementer runs and pull requests without a limit.
- **A cap counted from a file or a marker the bot writes.** Rejected: the
  label events already record every bot label, and a second record could
  drift from them.

## Consequences

- Up to N issues a day reach the implementer without the maintainer; the
  PR review and the merge stay the brakes after that.
- The cap is a soft bound: the count and the label write take no lock, and
  the publish job's concurrency group is per issue. Parallel triages of
  different issues can exceed N by the number running at once.
- The count includes every `ready-for-agent` the workflow bot set, from
  whichever workflow; today only the triage sets it.
- The implementer's contract stays what `implementer_contract.py` reads: the
  trusted issue body and comments, or a person's `## Agent Brief`. The draft
  brief in the bot's comment is not one.
- A caller needs `actions: write` in its permission cap for the dispatch;
  without it the dispatch fails and the hourly queue run starts the issue.
