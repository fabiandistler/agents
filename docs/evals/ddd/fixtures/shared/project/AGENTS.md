# AGENTS.md

kursportal is a Python 3.11 package under `src/kursportal/`. Run the tests
with `python3 -m pytest`; format with `ruff format`.

<!-- BEGIN ddd:settings -->
## Settings context: Transaction Script
Applies to: `src/kursportal/settings/**`
Pattern choice: [ADR 0002](docs/adr/0002-settings-transaction-script.md)

- **Publish domain events reliably via the outbox pattern** — write the event to an outbox table in the *same* transaction as the state change, then relay it. Never call the message bus directly inside the business transaction: that dual write loses the event when the second step fails.
  - ✅ `save(order); outbox.add(orderShipped); commit()`
  - ❌ `save(order); bus.publish(orderShipped)` in one method
- **Shared writable data is never allowed; read-only reference data is allowed if the consuming context owns its copy.** Integrate through contracts/events otherwise.
- **Never let an upstream model past the anticorruption layer.** Translate the foreign model at the boundary; no upstream type appears in this context's domain code.
- **Name code artifacts (classes, methods, modules) after the ubiquitous language of *this* bounded context.** One consistent language per context; the same term may legitimately mean different things in different contexts.

- **Treat any operation touching a DB *and* signalling a caller as a distributed transaction.** A single-row `UPDATE` whose success is reported over a network/process boundary can still corrupt state on retry.
- **Make write operations idempotent or guard them with optimistic concurrency (check-and-set).** Assume the caller may retry after a lost success-signal.
- **Never commit partially-updated state.** The whole operation succeeds or fails atomically.
- **Testing:** reversed pyramid — few unit tests, mostly integration and end-to-end tests.
- **Architecture:** minimal 3-layer (presentation / logic / data); the logic is procedural, so hexagonal ceremony adds nothing.
<!-- END ddd:settings -->
