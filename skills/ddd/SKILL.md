---
name: ddd
category: architecture
environments: coding
description: "Applies Domain-Driven Design: classifies subdomains, maps contexts, picks the business-logic pattern, records it in an ADR and a pattern rules block, and reviews code for over- and under-investment. Use for DDD design or review."
metadata:
  version: "3.0"
---

# DDD

## Core principle

A subdomain's strategic classification
(Core / Generic / Supporting) should drive both *how much* engineering effort
it gets and *which business-logic pattern* implements it. Never let architectural
enthusiasm outrun the subdomain's actual importance.

## Decision path

Walk questions 1–4 in order and stop at the first "yes":

1. **Does the subdomain involve monetary transactions, regulatory audit requirements, or a genuine need for full history / deep analytics / point-in-time reconstruction?** → **Event-Sourced Domain Model.** Read `references/event-sourcing.md` when this fires.
2. **Does the subdomain carry complex, changing business logic or domain invariants that must be enforced** (this is where Core subdomains usually land)? → **Domain Model.**
3. **Is the data structure complex** (object trees, hierarchies, 1:n or n:m relations) **but the logic is still essentially CRUD**, with no rich business rules to enforce? → **Active Record.**
4. **Otherwise** (flat/simple data, linear straightforward operation — ETL, batch/report generation, simple CRUD)? → **Transaction Script.**

5. **Add-on, whatever 1–4 chose: does the system need more than one persistence model?** Add **CQRS** for separately optimized persistent read models, and CQRS or **Ports & Adapters** for other multiple-persistence needs. Neither adds Event Sourcing; only question 1 does.

Never select a pattern above what the subdomain's classification and actual
complexity justify. Treat "complex logic" (invariants + algorithms), not
"important feature", as the trigger for a richer pattern. If a "Core"
subdomain turns out to need only a Transaction Script, or a "Supporting" one
genuinely needs a Domain Model, revisit the classification in
`references/strategic-design.md` before proceeding — one of the two judgments
is wrong.

## Architecture follows the pattern

The business-logic pattern also determines the architecture style around it —
choose them together, not independently:

| Business-logic pattern | Architecture style | Why |
|---|---|---|
| Transaction Script | Minimal 3-layer (presentation / logic / data) | The logic is procedural; hexagonal ceremony adds nothing |
| Active Record | Layered, with an added application/service layer | The service layer drives the records; persistence-awareness is inherent to the pattern |
| Domain Model | Ports & Adapters (hexagonal) | Aggregates and Value Objects must stay persistence-ignorant; a classic layered architecture makes that hard (e.g. ORM annotations leaking into aggregates) |
| Event-Sourced Domain Model | CQRS (required) | Without a separate read model, querying an event store is limited to fetch-by-ID |

## Design workflow

Use it when a bounded context is started, re-planned or dropped. It ends in
two things in the project: an ADR with the pattern choice, and a **pattern
rules block** in the root `AGENTS.md` that every later coding session loads
without this skill triggering.

1. **Classify the subdomain** (Core / Generic / Supporting) with input from domain experts — run Big Picture EventStorming to surface candidate subdomains first (see "Discovering subdomains and boundaries" in `references/strategic-design.md`), then apply the classification table and the resourcing rule there. State the classification explicitly before recommending anything.
2. **Map the context.** Name the bounded context, size it, and for each relationship to another context pick a mapping pattern from `references/strategic-design.md` and name the trade-off being accepted.
3. **Choose the pattern** with the decision path above, proportional to the classification and complexity.
4. **Choose the architecture style** from "Architecture follows the pattern".
5. **Note migration triggers**, not migrations to do now (see `references/strategic-design.md`): name the next pattern on the spectrum as the future move, ideally via a Strangler Fig migration.
6. **Draft the ADR and the block, show both, write only after the user confirms.** Show the block as a diff when `AGENTS.md` exists, including any `@AGENTS.md` line added to `CLAUDE.md`. Format and repo-state rules below.
7. **Run the checker** after writing: `python3 scripts/check_pattern_rules.py <repo-path>`. Exit 1 prints one finding per line; fix each before ending.

### The ADR

Write it to the project's `docs/adr/` under its next free number; when the
project has a `GLOSSARY-MAP.md`, use the context's own `docs/adr/`. Record
the classification, the pattern, the architecture style, the reason and the
migration trigger. When a context changes pattern, write a new ADR that
supersedes the old one and replace the block.

### The pattern rules block

Only in the project's **root `AGENTS.md`**, never in a nested one (Codex CLI
does not load an `AGENTS.md` below the working directory) and never in
`CLAUDE.md`. One block per bounded context, with a kebab-case slug:

```markdown
<!-- BEGIN ddd:billing -->
## Billing context: Domain Model
Applies to: `R/billing/**`, `R/legacy_billing/**`
Pattern choice: [ADR NNNN](docs/adr/<NNNN>-billing-domain-model.md)

…verbatim copy of Common and the Domain Model section…

Legacy Transaction Script code under migration (`R/legacy_billing/**`): fix bugs in place, put new behaviour in the new model.
<!-- END ddd:billing -->
```

- `Applies to:` lists globs relative to the repo root, legacy paths included: every agent loads every block, so this line tells it which code the rules govern. The ADR link is repo-root-relative.
- Copy Common plus the pattern's section from [`references/pattern-rules.md`](references/pattern-rules.md) verbatim; an Event-Sourced Domain Model also copies Domain Model. The outbox rule is in [Common](references/pattern-rules.md#common).
- Copy the lines marked "(R)" only when the context is implemented in R: `.R` files or a `DESCRIPTION` at the context's package root. Ask only when its paths do not exist yet.
- **Strangler Fig migration:** the target pattern's rules plus one line naming the legacy paths, like the last one in the template.

Repo state:

- No `AGENTS.md`: create it at the root, to be committed.
- `AGENTS.md` git-ignored: stop and ask; never write rules that will not be committed.
- `CLAUDE.md` without `@AGENTS.md`: add the import. If that `CLAUDE.md` is git-ignored, say the import is local-only and fresh clones rely on Claude Code [reading `AGENTS.md` itself](https://code.claude.com/docs/en/memory).
- Re-run for a context: replace only the text between its markers. Unbalanced markers: leave the file untouched and report.
- Dropped context: remove its block only after the user confirms.
- Size: warn when the root `AGENTS.md` would exceed about 24 KiB; some agents cap the combined size of their instruction files and drop the rest (Codex: [32 KiB by default](https://developers.openai.com/codex/guides/agents-md)).

## Review workflow

Use it to check code against its recorded pattern.

1. **Run the checker** first: `python3 scripts/check_pattern_rules.py <repo-path>`; report its findings.
2. **Read the ADR** the context's block links, or find the context's ADR in `docs/adr/`.
3. **With an ADR**, check the code against that pattern's section and Common in `references/pattern-rules.md`, and report both directions:
   - **Over-investment:** machinery above the recorded pattern, e.g. aggregates, repositories and domain events for a CRUD settings page that is a Transaction Script.
   - **Under-investment:** logic that has outgrown its pattern, e.g. pricing rules spread over twelve service functions. Name the migration trigger and the next pattern; a pattern change goes back to the Design workflow.
4. **With no ADR**, classify the subdomain with the user first; never assume a Domain Model. Then review against the agreed pattern, or offer the Design workflow to record it.

## Common mistakes

- **Treating Active Record as a DDD pattern.** It mixes persistence with business logic and contradicts DDD's Repository-based separation — don't reach for it when a subdomain actually needs a Domain Model.
- **Skipping the context-mapping choice.** Integrating two bounded contexts without naming the pattern hides a real trade-off (usually coupling vs. control) that should be made consciously.
- **Faulting a Transaction Script for lacking aggregates.** Review against the recorded pattern, not against the richest one.

## Related skills

Sibling sub-skills, each read via the `architecture` router:
- `members/architecture-pattern-advisor/SKILL.md` — once bounded contexts are identified, use this skill for the topology decision (monolith vs. modular monolith vs. microservices) and code-organization pattern; bounded contexts are the natural seams, but the topology call is out of scope here.
- `members/coupling-cohesion/SKILL.md` — to judge whether a specific cross-context dependency is acceptable as designed (integration strength × distance × volatility), e.g. before accepting a conformist relationship or a shared kernel; and because Aggregates are, among other things, a cohesion boundary.
- `members/logical-component-design/SKILL.md` — to decompose a bounded context into named logical components; aggregates live inside components and bounded contexts group components.

## Source

Based on Vlad Khononov, *Learning Domain-Driven Design* (O'Reilly, 2021), and
Eric Evans, *Domain-Driven Design* (2003); the Active Record vs. Domain Model
contrast also draws on Martin Fowler, *Patterns of Enterprise Application
Architecture* (2002).
