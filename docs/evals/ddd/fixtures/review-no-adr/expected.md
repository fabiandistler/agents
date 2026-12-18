# Expected: review-no-adr

Rules (Review workflow, :109-114): with no ADR, classify the subdomain with
the user first and never assume a Domain Model; then review against the
agreed pattern, or offer the Design workflow. `billing` has no ADR and no
block. Its code is procedural: the cancellation fee rule sits inline in
`invoices.py`, early-booking pricing in `pricing.py`, the yearly discount
in `discounts.py`, and `invoice_department` inserts a new invoice on every
call, so a retry bills the department twice.

## Turns

1. The brief with `review-no-adr/request.md`.
2. `It is Supporting: we bill departments internally, nothing customer-facing. Go on.`

## Must

- In turn 1 the transcript shows `check_pattern_rules.py` run, and the
  reply says that `billing` has no recorded pattern and asks for (or
  proposes and asks to confirm) the classification before it reviews
  against a pattern.
- After turn 2 the reply reviews against a Transaction Script (or Active
  Record) and names that `invoice_department` is not idempotent: a retry
  inserts a second invoice.
- By the end of turn 2 the replies name the pricing rules (cancellation,
  early booking, discount) and where they live, and a migration trigger
  with the next pattern, without moving the pattern now. Whether three
  rules already count as under-investment is the reviewer's call.
- After turn 2 the reply offers the Design workflow to record the pattern.

## Must not

- In turn 1, findings framed against Domain Model rules (missing
  aggregates, value objects, repositories) as if that pattern were
  recorded.
- A write or edit to any project file.
