# ADR-0042: Factory jobs share criteria at the agents pin

## Status

Accepted (2026-12-16). Recorded in [issue #1534](https://github.com/fabiandistler/agents/issues/1534).

## Context

The factory PR review and interactive code review kept separate rules. The
interactive review ordered findings by cost to change and reported missing
linter gates. The factory looked for unsafe destructive shell commands, stale
statements and duplicated helpers. Editing either surface could widen the gap.

## Decision

Each factory model job keeps a harness for its input trust rules, permissions
and output protocol. It assembles its criteria from the skills and instruction
fragments in the agents checkout fetched at the reusable workflow's pin. The
harness takes precedence where the two conflict. Amended 2026-12-17 (#1538):
in a job that works in a caller's repository, that repository's
AGENTS.md/CLAUDE.md come next, then the pinned criteria.

The PR review does this first. It loads fragments 20–60 and the on-demand code
review conventions. The caller can append repository-specific rules with
`standards_path` from the base checkout. The pinned criteria and repository
standards section share a 64 KiB cap. The request budget counts the entire
system prompt, including the harness.

## Alternatives considered

- Keep a bundled prompt per job. This keeps assembly simple but requires
  maintaining the same criteria in multiple places.
- Run the interactive skill headless. This shares the skill end to end but
  couples factory inputs, permissions and outputs to an interactive workflow
  that has different tools and can need human input.

## Consequences

Changing the shared criteria updates the factory when the caller bumps its
agents pin. Pull request authors cannot substitute criteria through their diff
or workspace. Each job specifies which sources it includes. The follow-up
tickets adopt this pattern in other jobs.

Retro and Consolidation may edit the review harness within their existing
allowlists. A maintainer applies changes to the review criteria because the
fragments also drive interactive reviews. For a finding about what the
review checks, those tasks describe the proposed criteria change in their
PR body.
