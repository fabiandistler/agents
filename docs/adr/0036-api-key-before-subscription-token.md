# ADR-0036: The review and the triage try an API key before the subscription token

## Status

Accepted (2026-12-13). The maintainer chose this on 2026-12-13, with the
fallback to the subscription token over pausing until the next month.
It amends [ADR-0012](0012-pr-review-on-claude-subscription.md) and
[ADR-0013](0013-automated-issue-triage.md) for their credential only.
[ADR-0041](0041-workload-identity-federation.md) adds workload identity
federation before the key, behind a repository variable.

## Context

Since October 2026 a Max plan includes $100 of Claude API credits a month
(Ultra $200), granted to one linked Claude Console organization. They expire
at the end of each billing cycle and do not roll over. Anthropic's help
article, read 2026-12-13
(<https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans>):

- The credits cover the Claude API, the Agent SDK and `claude -p` "when you
  run them yourself with an API key from your linked Claude Console
  organization".
- They do not cover interactive Claude Code, extra usage, or runs started by
  the Claude Code GitHub Action, an IDE extension or the desktop app, which
  count as Claude Code usage even with `-p`.
- With no other credits in the organization, "API requests stop until your
  next monthly credits arrive". Usage is never charged to the plan.

The PR review and the issue triage call the pinned CLI with `--print` from
`scripts/pr_review_claude.py`, not through `claude-code-action`, so by that
wording they qualify. The implementer, Rework, Retro, Consolidation and the
skill audit run `claude-code-action` and do not. Both calls ran on
`CLAUDE_CODE_OAUTH_TOKEN`, so they spent the plan's usage limits while the
credits expired unused. The help article does not name a self-run `claude -p`
in GitHub Actions; that it counts is read from its wording, not confirmed.

## Decision

- **Optional secret `ANTHROPIC_API_KEY`.** `factory-pr-review.yml` and
  `factory-issue-triage.yml` accept it next to the required
  `CLAUDE_CODE_OAUTH_TOKEN`. A caller without it behaves as before.
- **Key first, token on failure.** `run_claude` runs the CLI on the key.
  When the CLI reports a failed call (a non-zero exit, an error result, no
  JSON, an empty answer), it logs one line with the CLI's reason and runs the
  same request once more on the token. A missing CLI, a timeout, a turn-limit
  stop (`error_max_turns`) or an answer that echoes a secret does not fall
  back: another credential would not help.
- **One credential per call.** Each attempt removes both variables from the
  CLI's environment and sets only its own, so the key call cannot silently
  run on the token, and the fallback cannot run on the key again.
- **Both secrets are refused in an answer**, as the token was.

## Considered options

- **Pause until the credits return.** Simpler, and the plan's limits stay
  untouched. Rejected by the maintainer: reviews and triage would stop for the
  rest of the month.
- **Auto-reload in the Console.** Rejected: usage beyond the credits would be
  charged with no cap.
- **Move the `claude-code-action` tasks to the key too.** Not possible: the
  credits do not cover the action.
- **Fall back only on a credit error (HTTP 400 with a balance message).**
  Rejected: the message wording is not documented, and a revoked key or a
  rate limit on the organization should fall back as well.

## Consequences

- A target repository adds the secret `ANTHROPIC_API_KEY`, created in the
  linked Console organization, and passes it in its `pr-review.yml` and
  `issue-triage.yml` callers. Without it nothing changes.
- When the credits run out, each call costs one failed key attempt before the
  token call: a few seconds, and one log line per run.
- A key call that fails after the model ran (an empty answer, output that is
  not JSON, an error result other than the turn limit) runs the whole request
  again on the token, so that run spends both budgets. Accepted: such results
  are rare, and telling them apart from a credential error needs error
  wording the CLI does not document.
- How much of the month $100 covers is not measured. The Console's usage page
  shows it; revisit the fallback once a month of runs is known.
- A 429 from the token after a failed key call still reaches `review-retry`
  (ADR-0029) as before.
