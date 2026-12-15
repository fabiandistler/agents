# Pattern Rules

The coding rules of each business-logic pattern, and the single source of
every pattern rules block. A block copies **Common** plus the section of the
pattern its context chose, verbatim. An Event-Sourced Domain Model block
copies Common, Domain Model and Event-Sourced Domain Model. Copy the lines
marked "(R)" only when the context is implemented in R.

The pattern *choice* these rules assume is made in SKILL.md; the
context-mapping *patterns* they reference are defined in
`strategic-design.md`.

## Contents

- [Common](#common)
- [Transaction Script](#transaction-script)
- [Active Record](#active-record)
- [Domain Model](#domain-model)
- [Event-Sourced Domain Model](#event-sourced-domain-model)

## Common

- **Publish domain events reliably via the outbox pattern** — write the event to an outbox table in the *same* transaction as the state change, then relay it. Never call the message bus directly inside the business transaction: that dual write loses the event when the second step fails.
  - ✅ `save(order); outbox.add(orderShipped); commit()`
  - ❌ `save(order); bus.publish(orderShipped)` in one method
- **Shared writable data is never allowed; read-only reference data is allowed if the consuming context owns its copy.** Integrate through contracts/events otherwise.
- **Never let an upstream model past the anticorruption layer.** Translate the foreign model at the boundary; no upstream type appears in this context's domain code.
- **Name code artifacts (classes, methods, modules) after the ubiquitous language of *this* bounded context.** One consistent language per context; the same term may legitimately mean different things in different contexts.

## Transaction Script

- **Treat any operation touching a DB *and* signalling a caller as a distributed transaction.** A single-row `UPDATE` whose success is reported over a network/process boundary can still corrupt state on retry.
- **Make write operations idempotent or guard them with optimistic concurrency (check-and-set).** Assume the caller may retry after a lost success-signal.
- **Never commit partially-updated state.** The whole operation succeeds or fails atomically.
- **Testing:** reversed pyramid — few unit tests, mostly integration and end-to-end tests.
- **Architecture:** minimal 3-layer (presentation / logic / data); the logic is procedural, so hexagonal ceremony adds nothing.

## Active Record

- **Treat any operation touching a DB *and* signalling a caller as a distributed transaction.** A single-row `UPDATE` whose success is reported over a network/process boundary can still corrupt state on retry.
- **Make write operations idempotent or guard them with optimistic concurrency (check-and-set).** Assume the caller may retry after a lost success-signal.
- **Never commit partially-updated state.** The whole operation succeeds or fails atomically.
- **Testing:** diamond — integration-heavy.
- **Architecture:** layered, with a service layer that drives the records.

## Domain Model

- **Commit exactly one aggregate instance per database transaction.** Needing to write two aggregates in one transaction means the boundaries are wrong — redraw them, or update the other aggregate in its own transaction from a domain event published through the outbox; don't span the transaction.
  - ✅ `unitOfWork.save(order); commit()`
  - ❌ `unitOfWork.save(order); unitOfWork.save(inventory); commit()`
- **Reference other aggregates by ID only, never by object holding.** Embedded object references smuggle a second aggregate into the boundary.
  - ✅ `private CustomerId customerId;`
  - ❌ `private Customer customer;`
- **Keep aggregates as small as their invariants allow.** Include only data that must be strongly consistent. If an eventually consistent copy of an entity cannot corrupt the aggregate's state, model it as a separate aggregate even when it is related.
- **Expose only the aggregate root as public API.** Mutate inner entities exclusively through a root command; never let callers reach a child entity directly.
  - ✅ `order.changeLineQty(lineId, 5)`
  - ❌ `order.getLines().get(0).setQty(5)`
- **Give every aggregate a version field and check-and-set on write.** Reject a commit whose read-version no longer matches (optimistic concurrency); a lost update here silently corrupts invariants.
- **Never model an entity as a standalone/top-level persistence object.** Entities exist only inside an aggregate.
- **Name domain events in the past tense** (`OrderShipped`, not `ShipOrder`) — they describe what already happened.
- **Wrap domain concepts in value objects instead of primitives (fight primitive obsession).** `Email`, `PhoneNumber`, `Money`, `CountryCode` — not `string`/`int`. Validate once at construction/parse, so no downstream code re-validates.
  - ✅ `Email.parse("...")` — invalid values can't be constructed
  - ❌ `void setEmail(String email)` with validation scattered at call sites
- **Give value objects equality-by-value and no identity field.** Adding an ID to something defined purely by its attributes (e.g. a color) is a bug source.
- (R) Represent an aggregate as an R6 class with private fields; expose access and state changes through methods on the aggregate root.
- (R) Call `private$validateInvariants()` with `checkmate` after every state change.
- (R) Represent value objects as immutable R6 classes. Mutating methods return a new instance.
- **Testing:** pyramid — mostly unit tests.
- **Architecture:** aggregates and value objects stay persistence-ignorant (Ports & Adapters); no ORM annotations in them.

## Event-Sourced Domain Model

Applies on top of every Domain Model rule above.

- **Store events as the source of truth; derive current state by projecting them.** Do not persist a mutable state row as the truth and treat events as a side-channel.
- **Make events immutable and append-only. Never update or delete an event** (except controlled data migration).
  - ✅ `append(PriceCorrected(...))` to correct data
  - ❌ `UPDATE events SET ...` / `DELETE FROM events` to correct data
- **Run every command as: load events → project to state → execute → append new events.** Don't mutate an in-memory state object and diff it.
- **Use CQRS:** without a separate read model, querying an event store is limited to fetch-by-ID.
- **Never change a published event's meaning; add a new event type or upcast on read.** Consumers may have stored or projected the old shape — a silent redefinition corrupts every downstream projection at once.
- **Handle personal data with crypto-shredding (per-subject key) or forgettable payloads, never by rewriting streams.** Encrypt each subject's payload fields under a per-subject key and erase by destroying the key, or keep personal data out of the event body behind a reference the store can forget. The stream stays append-only and every other projection keeps working.
  - ✅ `keys.destroy(subjectId)` to honor erasure
  - ❌ `DELETE FROM events WHERE subject_id = ...` to honor erasure

Source: Vlad Khononov, *Learning Domain-Driven Design* (O'Reilly, 2021).
