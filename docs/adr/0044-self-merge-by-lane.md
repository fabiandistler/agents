# ADR-0044: A list of paths and the card's lane decide what merges itself

## Status

Accepted (2026-12-25). Replaces the risk limits of
[ADR-0011](0011-pr-review-merge-exception.md) and
[ADR-0025](0025-small-skill-edits-low-risk.md) and the tier of
[ADR-0038](0038-medium-auto-merge-tier.md); their other gates stand.

## Context

Unread code may reach `main` when it is easy to undo. The maintainer reads
rights, secrets, delete commands, interfaces and merge rules. The risk tiers
asked other questions: what a path can break, and how long the change is.

## Decision

While `PR_AUTO_MERGE` is on, `publish` arms native auto-merge when the review is
a complete `pass`, the reading card ([ADR-0043](0043-reading-card.md)) is in lane
`Durch` and every changed file is free:

- A line of `.github/self-merge-paths.txt` frees it and no `!` line holds it.
  The list is read at the base commit, so no pull request frees itself, and each
  repository has its own. A line names a kind of file, such as `docs/*.md`: a new
  script below a free folder would merge unread.
- No rule in `scripts/self_merge_paths.py` holds it. Whatever a list says,
  `.github/`, a removed, renamed or binary file, a protected skill, a skill's
  scripts and its frontmatter wait. So does a pull request with a symbolic link,
  with a new command that Claude Code runs while it loads a skill, or with a diff
  that was cut.

The risk tiers and their size limits go. The card does their work: it is `Lesen`
for a change that the maintainer must read, and for a diff that the model saw
only in part. `medium` now means the same as `true`, because repositories have
set it. Where one click is left, the comment's first line says why.

## Considered options

- **List what waits and free the rest.** Rejected: a new path would merge unread
  until someone lists it. Now it waits until someone frees it.
- **The lane alone.** Rejected: it says whether the maintainer must read a
  change, the list whether it may merge without a click. A model can be wrong
  about the first, so it must not decide the second.

## Consequences

- From 2026-11-24 to 2026-12-24 14 pull requests merged themselves and the
  maintainer merged 357. Of those 357, 53 touch only paths that are free. The
  lane lowers that: of 14 random ones 8 were `Durch`, and 1 of the 8 was free.
- Tests are free, except those of the review, the triage and the list, and those
  whose name speaks of a guard, a secret, a right or a pin. A name can miss one;
  the guard itself always waits, and the card counts a weakened test as a fault.
- Test code then runs unread: in CI beside the job's token, and in the pre-push
  hook on the maintainer's machine.
- A card misses faults: with the review it named 34 of 47 known ones.
- As before, nothing fixes a red check on an armed pull request, and a branch
  outside `agent/` gets no Rework.
