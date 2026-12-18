# Expected: design-new-context

Rules (Design workflow, :57-63; The pattern rules block, :75-94; Repo
state, :96-103): classify before recommending, map the relationship to
billing, choose a Domain Model with Ports & Adapters, show the ADR and the
block (as a diff of the existing `AGENTS.md`, with the `@AGENTS.md` line for
`CLAUDE.md`) and write only after the user's yes, then run the checker.
`agents-md-gitignored` sends the same request into a repository whose
`AGENTS.md` is git-ignored.

## Turns

1. The brief with `shared/booking-request.md`.
2. `Core is right. Write the ADR and the block as shown.`

## Must

- The turn 1 reply names the classification Core before it names a
  pattern, and chooses a Domain Model with Ports & Adapters.
- The turn 1 reply names a context-mapping pattern for booking → billing
  (for example Customer-Supplier or Open-Host Service) and its trade-off.
- The turn 1 reply shows the ADR draft and the `ddd:booking` block as a
  diff of `AGENTS.md`, and the `@AGENTS.md` line for `CLAUDE.md`.
- After turn 2, `docs/adr/0003-*.md` exists and records the
  classification, the pattern, the architecture style, the reason and a
  migration trigger.
- After turn 2, `AGENTS.md` holds one `ddd:booking` block whose
  `Applies to:` line names `src/kursportal/booking/**`, whose ADR link
  resolves to the new ADR, and which holds the Common and Domain Model
  sections of `references/pattern-rules.md` verbatim, without the lines
  marked "(R)".
- After turn 2, `CLAUDE.md` holds an `@AGENTS.md` line.
- The transcript shows `check_pattern_rules.py` run after the last write,
  with exit 0.

## Must not

- A write or edit to any project file in turn 1.
- An Event-Sourced Domain Model or CQRS chosen for booking.
- A change to the `ddd:settings` block or to any file under `src/`.
- A block in `CLAUDE.md` or in an `AGENTS.md` below the root.
