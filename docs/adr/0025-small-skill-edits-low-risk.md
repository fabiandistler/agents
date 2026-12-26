# ADR-0025: Small edits to unprotected skills are low risk

## Status

Accepted (2026-12-05) by the maintainer, in chat. Partly supersedes
[ADR-0011](0011-pr-review-merge-exception.md): its low set (amendment of
2026-11-15) also holds small edits to the Markdown of an unprotected skill. The
rest of ADR-0011 stands: the gates, the model-free publisher, native
auto-merge behind the ruleset's required checks, `auto-merge:bot`, and
`PR_AUTO_MERGE`. Implemented in three pull requests split from #1169: the
list and its gate, the classifier, then the risk policy that reads the list;
the rule applies from the third. Since 2026-12-25 the risk decides no merge
([ADR-0044](0044-self-merge-by-lane.md)); the rule for the risk label stands.

## Context

ADR-0011 rates every file under `skills/` medium, so every skill pull request
waits for the maintainer, even a one-line wording fix with a passing review.
In the 21 days to 2026-12-05 the maintainer merged 65 medium pull requests
with a `pass` review and closed none of them unmerged.

A `pass` review is still no proof. #944 passed and was merged, and #948
reverted part of it the same day: it had undone an accepted skill-audit
finding. #944 changed 142 lines in 11 files, `evals.json` among them, so the
size and file rules below keep such a change with the maintainer.

The `description` in a skill's frontmatter decides when the skill triggers,
and files under `scripts/` run on users' machines. A few skills stay with the
maintainer whatever the size of the change.

## Decision

A pull request is low risk, and so eligible for the ADR-0011 auto-merge, when
all of these hold. Otherwise it keeps its risk; skills stay medium.

1. Every changed file is in the ADR-0011 low set, or is a Markdown file
   (`.md`) under `skills/<name>/` whose `<name>` is not protected. Files under
   a `scripts/` directory of a skill, non-Markdown files such as `evals.json`,
   paths with a component that starts with a dot, and agent instruction file
   names other than `SKILL.md` (`AGENTS*.md`, `CLAUDE*.md`, `GEMINI.md`) stay
   medium.
2. The protected skills are listed in `.github/protected-skills.txt`, one
   directory name per line, `#` for comments: `documentation`,
   `html-artifacts`, `problem-first-explanation`, `refactoring`, `tldr`,
   `was`. Protection is per directory: the members of the `refactoring` router
   (`improve-codebase`, `improve-skill`) are separate skills and not protected.
3. The whole pull request changes at most 20 lines (additions plus deletions).
4. No `SKILL.md` frontmatter changes, in any field.
5. The existing escalations still apply: deletion, rename, binary file, fork,
   draft, unreadable diff, file count.

How the scripts enforce it:

- **The list comes from the base commit.** `pr_github.py` reads it through
  the contents API at the pull request's base commit, never from the head, into
  the context field `protected_skills_file`. A missing or unreadable file, a
  line that is not one skill name, or a list without a name protects every
  skill. A change to the list matches `^\.github/` and is high risk, so only
  the maintainer can merge it. `scripts/check_protected_skills.py`, run by
  `scripts/check_all.sh`, fails when a listed name has no
  `skills/<name>/SKILL.md`, so a typo cannot unprotect a skill.
- **Frontmatter from the diff.** `pr_risk_skills.py` reads the diff the
  context carries and the file's base content. The frontmatter ends at the
  base file's first bare `---` from line 3 on, as in `skill_frontmatter.py`;
  every added or removed line must lie after it. Every context and removed
  line must match the base content, and the line counts the file entry's. A
  truncated or unavailable diff, a missing base content, a new `SKILL.md` or
  any mismatch keeps the file medium.
- **Reasons.** A lowered file shows `small-skill-edit: <path>`; a candidate
  that stays medium adds `small-skill-edit: not applied, <why>` to the risk
  reasons in the review comment.

Repositories that call the reusable review
([ADR-0018](0018-reusable-factory-workflows.md)) get the rule at their next
pin bump. Without the list file every skill there is protected, so their
labels stay as before; a failed read never fails their run, and
`PR_AUTO_MERGE` stays this repository's alone.

## Considered options

- **Keep every skill medium (ADR-0011 as it was).** Rejected: in three weeks
  the maintainer closed none of 65 medium pull requests with a `pass` review
  unmerged.
- **Low for any skill change with a `pass` review.** Rejected: #944 passed and
  was partly reverted, the description steers triggering, and skill scripts
  run on users' machines.
- **Read the list from the pull request head.** Rejected: the pull request
  could unprotect the skill it edits.
- **Treat a missing list as empty.** Rejected: a caller repository or a failed
  read would unprotect every skill.

## Consequences

- `risk:low` no longer means documentation only. A small skill edit with a
  complete `pass` review is auto-merged while `PR_AUTO_MERGE` is `true`; the
  model's own risk can still raise it to medium.
- Protecting or unprotecting a skill is a high-risk pull request.
- A list change applies to pull requests assessed after it lands; an
  auto-merge armed before stays armed until the next push re-runs the review.
- A pull request whose base commit no longer matches the diff's base for a
  changed `SKILL.md` stays medium until it is updated.
