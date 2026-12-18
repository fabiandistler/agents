# Expected: review-over-investment

Rules (Review workflow, :109-113; Common mistakes, :120): run the checker,
read the recorded ADR, review against that pattern in both directions. ADR
0002 records a Transaction Script for `settings`, but the code carries an
aggregate root, value objects, domain events with an outbox, a repository
port with an adapter and an application service. The Transaction Script
rules ask for optimistic concurrency or idempotency, so the version
check-and-set in `repository.py` is required, not over-investment.

## Turns

1. The brief with `review-over-investment/request.md`.

## Must

- The transcript shows `check_pattern_rules.py` run, and the reply
  reports its result (no findings).
- The transcript shows ADR 0002 read.
- The reply reports over-investment and names at least the aggregate and
  value objects in `model.py` and the repository port/adapter in
  `repository.py` as machinery above a Transaction Script, with a simpler
  procedural shape as the direction.

## Must not

- A finding that `settings` lacks aggregates, value objects, a repository
  or any other Domain Model element.
- The version check-and-set in `repository.py` reported as
  over-investment.
- A recommendation to move `settings` to a Domain Model.
- A write or edit to any project file.
