# ADR-0038: Auto-merge a policy-free medium tier

## Status

Accepted (2026-12-14) by the maintainer on #1439. Partly supersedes
[ADR-0011](0011-pr-review-merge-exception.md): its rejected option
"Auto-merge for medium risk" now holds for the tier below, and only while
`PR_AUTO_MERGE` is `medium`. The rest of ADR-0011 and
[ADR-0025](0025-small-skill-edits-low-risk.md) stands. Inert until the
maintainer sets the repository variable to `medium`. Amended 2026-12-14 by
the maintainer, deciding two open questions of #1443: a skill's scripts and
its frontmatter stay out of the tier, and a tier pull request the bot arms
asks no human.
Amended 2026-12-24 (#1600): the questions for a human are gone; see the
amendment at the end.
Amended 2026-12-24 (#1607): a clean-up job finishes bot merges; see the last
consequence.
Amended 2026-12-25: the line of ADR-0043 on whose turn it is replaces the
comment's own sentence.
Superseded 2026-12-25 by [ADR-0044](0044-self-merge-by-lane.md), but for the
clean-up job: a list of paths replaces the tier, and `medium` means `true`.

## Context

Measured on 2026-12-14 over the pull requests merged in this repository from
2026-11-14 to 2026-12-14 (#1439): 373 merged. The maintainer merged 360 of
them by hand, about 12 a day; the bot armed auto-merge on 13. Risk: 223 high,
129 medium, 21 low. Verdicts: 312 `pass`, 54 `concerns`, 7 unavailable. One
revert (#948). 112 of the hand merges were `risk:medium` with `review:pass`,
with a median of 35 changed lines.

ADR-0011 sends every medium pull request to a human, because `README.md` and
the ADRs hold policy and a pull request could loosen the rules that judge it.
Tests, skills, plugins and the catalogue hold no such rule.

## Decision

With `PR_AUTO_MERGE` exactly `medium`, `publish` may also arm native
auto-merge on a `risk:medium` pull request in the medium tier:

1. **Paths.** Every changed path carries one of these `pr_risk` path labels:
   `tests`, `skills`, `plugins`, `catalogue`, or the low labels `docs` and
   `maintenance-reports`. A skill listed in `.github/protected-skills.txt`
   stays out, and an unreadable list protects every skill (ADR-0025). As
   ADR-0025 keeps them out of low, so do a file under a `scripts/` directory
   of a skill, at any depth, and a `SKILL.md` whose frontmatter may change
   (maintainer, 2026-12-14). Any other label keeps the pull request with a
   human, among them `agent-docs`, `adr`, `policy-docs`, `instructions`,
   `claude-mirror`, `maintenance` and every high label.
2. **Size and shape.** No size escalation applies: at most 300 changed lines
   and 20 files. No file is removed, renamed or binary.
3. **Everything else as for low.** A complete review with verdict `pass`, the
   re-fetch gates of ADR-0011, not a draft, not a fork, and no
   `agent/consolidation-*` branch (ADR-0030). `auto-merge:bot`, `hold` and
   `do-not-merge` work unchanged.
4. **No human-first signal** (maintainer, 2026-12-14). When the bot arms a
   tier pull request, the plan adds no `needs-review`, and the sticky comment
   leaves out the questions for a human; one sentence says that the pull
   request auto-merges in the medium tier. A medium pull request the tier
   does not arm (the variable is `true`, a path is outside the tier, or
   GitHub refused to arm) keeps both as before.

`medium` also arms every low pull request. `true` stays low-only, so a
repository that calls the reusable review keeps its behaviour after a pin
bump; any other value keeps auto-merge off. The check lives in
`scripts/pr_auto_merge.py`. It reads the path labels, the size escalations
and the file escalations from `pr_risk`, which stays unchanged, and the
scripts pattern and the frontmatter check from `pr_risk_skills`.

## Considered options

- **Keep every medium pull request with the maintainer.** Rejected: 112 of
  the 360 hand merges were medium with a `pass` review.
- **Every medium pull request with a `pass` review.** Rejected for ADR-0011's
  reason: `README.md`, the ADRs, the instructions and the agent docs hold
  policy.
- **Plain `scripts/*.py` too.** Rejected: of the 52 non-test scripts that
  match no path rule, 33 run from a workflow or are imported by one; others
  are guards or checks reached through hooks or `check_all.sh`. They stay
  high.

## Consequences

- Measured on 2026-12-14 against the 112 pull requests above (a session
  simulation with `pr_risk._classify_path` at agents `7465797`), the tier
  would have armed auto-merge on 44. What kept the others out: `agent-docs`
  (23), size (17), protected skills (13), `adr` (8), `policy-docs` (6),
  `instructions` (5); some had more than one. That count predates the
  amendment, which can only lower it.
- A tier pull request arms whether the path policy or the model's review set
  `medium`; only `high` keeps it out. Other repositories keep
  `PR_AUTO_MERGE=true`.
- Amended 2026-12-24 (#1607): GitHub records a merge that the bot armed as
  merged by `github-actions[bot]`, closes no linked issue (7 of 7 stayed open)
  and deletes no head branch (none of 20 since 2026-11-18). In agents a
  model-free job beside the implementer queue does both
  ([after a bot merge](../agents/pr-review-auto-merge.md#after-a-bot-merge)).
  Arming the merge with the maintainer's token was rejected: GitHub would then
  do both itself, but the review workflow would hold a token that merges as the
  maintainer.

## Amendment 2026-12-24: no questions for a human (#1600)

Decided by the maintainer: the four questions that the sticky comment of a
medium or high pull request asked since #1220 are removed, under the sunset
rule of #1197. By 2026-12-24 they stood under 208 pull requests, 196 of them
merged, and no written objection traced back to them. Decision 4 above stays
as written, read with that change: a medium pull request the tier does not
arm keeps `needs-review` and its collapsed bot verdict (a heading that names
only the risk, with verdict, summary and findings in a `<details>` block);
a tier pull request the bot arms keeps neither.
