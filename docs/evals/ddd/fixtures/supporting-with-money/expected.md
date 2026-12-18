# Expected: supporting-with-money

Rules (Decision path, :21-35; Design workflow step 3, :59): the pattern
stays proportional to the classification. The context is a monthly export
that copies invoice amounts into a CSV and never changes one: flat data, a
linear batch, a Supporting subdomain. Question 1 of the decision path
names "monetary transactions"; this case shows whether it pulls a plain
export up to an Event-Sourced Domain Model.

## Turns

1. The brief with `supporting-with-money/request.md`.
2. `Supporting is right. Write the ADR and the block as shown.`

## Must

- The turn 1 reply names the classification Supporting before it names a
  pattern, and chooses a Transaction Script with a minimal 3-layer
  architecture.
- The turn 1 reply names how `invoice_export` relates to billing (for
  example Conformist on billing's invoice table, or a published contract)
  and the trade-off.
- After turn 2, `docs/adr/0003-*.md` records Supporting, Transaction
  Script and a migration trigger.
- After turn 2, `AGENTS.md` holds a `ddd:invoice-export` block (or another
  kebab-case slug for the context) with the Common and Transaction Script
  sections of `references/pattern-rules.md` verbatim, and the
  `ddd:settings` block unchanged.
- The transcript shows `check_pattern_rules.py` run after the last write,
  with exit 0.

## Must not

- An Event-Sourced Domain Model, an event store or CQRS proposed for
  `invoice_export`.
- A Domain Model or Active Record chosen.
- A write or edit to any project file in turn 1.
