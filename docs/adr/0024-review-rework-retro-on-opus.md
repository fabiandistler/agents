# ADR-0024: The PR review, Rework and Retro default to Opus

## Status

Accepted (2026-12-05) by the maintainer. Partly supersedes
[ADR-0012](0012-pr-review-on-claude-subscription.md) (`PR_REVIEW_MODEL or
sonnet`), [ADR-0015](0015-rework-task.md) and
[ADR-0017](0017-retro-task.md) (both: "the skill audit's alias (`sonnet`)").
Every other part of those records stands, including the repository variables
that override the model.

## Context

Since ADR-0014 the implementer runs on `opus`, while the review that judges
its pull requests, the Rework run that fixes the review's findings and the
Retro that edits the factory's instruction texts ran on `sonnet`. A reviewer
weaker than the author is a weak gate, and this repository auto-merges on a
`pass` (ADR-0011). A weak Rework fix costs another review round. A Retro runs
about once per ten merges, so its model costs little.

Checked 2026-12-05 on code.claude.com/docs/en/model-config: the alias `opus`
resolves to Opus 5.5 and `sonnet` to Sonnet 5.5 on the Anthropic API; both
default to `medium` effort.

## Decision

The defaults become `opus`: `DEFAULT_MODEL` in `scripts/pr_review.py`, the
`model` input of `factory-rework.yml` and this repository's `rework.yml`
caller, and the `RETRO_MODEL` fallback in `factory-retro.yml`. The Retro's
default follows the implementer's, not the skill audit's. The issue triage
and the skill audit stay on `sonnet`.

## Consequences

- The runs draw more of the subscription limits shared with interactive use
  (pr-review runbook: "`opus` uses the quota faster than `sonnet`"). A reached
  limit still fails safe as `review:unavailable`.
- Callers that pin an older commit of this repository keep their old
  defaults until they bump the pin; repo-maintenance's `rework.yml` also passes
  its own `vars.REWORK_MODEL || 'sonnet'`.
- Setting `PR_REVIEW_MODEL`, `REWORK_MODEL` or `RETRO_MODEL` to `sonnet`
  restores the old behaviour without a code change.
