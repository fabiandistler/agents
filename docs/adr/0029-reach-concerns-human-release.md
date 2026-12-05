# ADR-0029: Reach-path concerns wait for the maintainer's `human:released`

## Status

Proposed (2026-12-05). Decided by the maintainer in a grilling session on
2026-12-05; becomes Accepted when #1199 is implemented. Tightens the verdict
status of [ADR-0011](0011-pr-review-merge-exception.md) and reuses the
bot-sender rule of [ADR-0027](0027-review-rerun-label.md).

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

- **Reach paths.** One list in `scripts/pr_risk.py`: `.github/workflows/`,
  `scripts/pr_review_prompt.md`, `scripts/pr_risk.py`, `install.sh`,
  `scripts/install/`, `instructions/`, the `merge-guard` and `secret-guard`
  plugins and their scripts, and `scripts/check_*`.
- **Gate.** When a pull request touches a reach path and its verdict is
  `review:concerns` or `review:block`, `pr-review/verdict` is red until the
  label `human:released` is present. This holds for every author: factory
  runs and interactive sessions alike.
- **Only the maintainer releases.** A `human:released` label added by a sender
  of type `Bot`, or by any account other than the maintainer's, releases
  nothing.
- **A push revokes the release.** A new head removes `human:released`; the
  gate applies to the new head.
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
- The implementer may not edit `.github/workflows/`, so the workflow part of
  #1199 needs an interactive session or the maintainer.
