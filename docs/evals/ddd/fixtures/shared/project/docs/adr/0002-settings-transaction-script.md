# ADR-0002: Settings context uses a Transaction Script

## Status

Accepted

## Context

User settings are flat key/value preferences (language, email digest on or
off, page size). Every operation reads or writes one user's row; there are
no business rules beyond type checks. The subdomain is Supporting.

## Decision

- Classification: Supporting.
- Business-logic pattern: Transaction Script.
- Architecture style: minimal 3-layer (presentation / logic / data).
- Migration trigger: if settings gain rules that span users or teams
  (inherited defaults, approval), revisit with Active Record.
