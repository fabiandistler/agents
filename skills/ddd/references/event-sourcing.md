# Event Sourcing

Read this when step 1 of the decision path in SKILL.md selects an
Event-Sourced Domain Model: the subdomain involves monetary transactions,
regulatory audit requirements, or a genuine need for full history, deep
analytics, or point-in-time reconstruction. The coding rules of an
Event-Sourced Domain Model are in
[`pattern-rules.md`](pattern-rules.md#event-sourced-domain-model); this page
holds the design decisions around them.

## Snapshots

- **Snapshot only when replay latency is measured to hurt.** A snapshot is a performance optimization with its own versioning and invalidation cost, not a default part of the design.

## Cross-stream invariants

- **If an invariant spans streams and bloats an aggregate, consider a Dynamic Consistency Boundary (DCB) instead of merging aggregates.** A DCB enforces the rule with a tag query plus an append condition at write time, so each stream keeps its own small boundary. DCB complements aggregates — it covers the cross-stream rule that no single aggregate should own — it does not replace aggregate design.
