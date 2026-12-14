# ADR-0037: The ddd skill writes project-local pattern rules, not a global fragment

## Status

Accepted (2026-12-14), from the spec in
[#1432](https://github.com/fabiandistler/agents/issues/1432) under the map
[#1398](https://github.com/fabiandistler/agents/issues/1398). The map named
it ADR-0036; that number was taken, so it takes the next free one.

## Context

The `ddd` skill held three jobs in one workflow: design (classify the
subdomain, map contexts, choose the business-logic pattern), review, and the
coding rules of each pattern. The coding rules reached a coding agent only
when the skill triggered while it wrote code. As a member of the
`architecture` router ([ADR-0002](0002-keep-architecture-router.md)) it
rarely does: the router loads on design questions, not on "add a method to
`Order`". A review also had no record of which pattern the code was meant to
follow, so it could only assume a Domain Model.

Which file reaches every coding session was settled in
[#1400](https://github.com/fabiandistler/agents/issues/1400): Codex CLI never
loads an `AGENTS.md` below the working directory, while every runtime this
catalogue targets loads the project's root `AGENTS.md` (Claude Code through
an `@AGENTS.md` import in `CLAUDE.md`, or natively).

## Decision

- **Design ends in two project-local artefacts.** An ADR in the project's
  `docs/adr/` records the pattern choice for one bounded context, and a
  pattern rules block in the project's root `AGENTS.md` carries that
  pattern's coding rules, between `<!-- BEGIN ddd:<context-slug> -->` and
  `<!-- END ddd:<context-slug> -->`, with an `Applies to:` line and a link to
  the ADR. The skill writes both only after the user confirms.
- **Root, not nested.** The block goes into the root `AGENTS.md`, never a
  nested one and never `CLAUDE.md`, because Codex CLI does not load a nested
  `AGENTS.md`. The `Applies to:` line scopes the rules instead.
- **One source for the rules.** Every block is a verbatim copy of sections of
  `skills/ddd/references/pattern-rules.md`; a bundled checker
  (`skills/ddd/scripts/check_pattern_rules.py`) verifies the markers, the
  `Applies to:` line and the ADR link.
- **Review reads the ADR first** and checks the code against the recorded
  pattern, reporting over- and under-investment.

## Considered options

- **A global instruction fragment with DDD rules** (rejected): it reaches
  every session, but pushes every project toward a Domain Model, including
  Supporting subdomains that should stay Transaction Scripts.
- **An ADR only** (rejected): coding sessions do not read ADRs unprompted, so
  the rules would still not reach the code.
- **A trigger of its own for coding** (rejected): ADR-0002 keeps `ddd` a
  member of the `architecture` router, and a coding trigger would fire on
  most code edits in any project.
- **A nested `AGENTS.md` per context** (rejected): Codex CLI would not load it.

## Consequences

- A project's rules follow the pattern it chose, and a review has a record to
  check against.
- Every agent loads every block, so a project with many contexts grows its
  root `AGENTS.md`; the skill warns above about 24 KiB because Codex shares
  a 32 KiB budget across its instruction files.
- A rule change in `pattern-rules.md` does not reach existing blocks until the
  design workflow is re-run for the context; the checker does not compare
  block text with the source.
