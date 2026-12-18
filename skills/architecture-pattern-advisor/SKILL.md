---
name: architecture-pattern-advisor
category: architecture
environments: coding
description: Guides choosing a repository's architecture — topology (monolith, modular monolith, microservices, serverless) or code organization (layered, by-domain, hexagonal, clean/onion). Use when picking or restructuring either, not for generic project setup.
---

# Architecture Pattern Advisor

The decision spans two independent axes that compose: **system topology** (how many deployable units) and **code organization** (how one unit is structured internally), for example *modular monolith + by-domain + hexagonal boundaries*.

## Workflow

Follow the steps in order.

### 1. Establish context

For an existing repo, inspect it read-only first: language, build system, current layout. Name the current pattern and its smells.

### 2. Diagnose — ask before recommending

Ask only the questions that discriminate for this project, preferably one multiple-choice question at a time, and wait for the answers before recommending. Candidate drivers: project type and language, team size, domain complexity, scaling and deployment needs, independent deployability, data-consistency needs, swappable external integrations, expected lifetime and change rate, operational maturity, and whether coding agents make most changes.

### 3. Recommend — up to three candidates per axis, topology first

Work the axes independently, topology first. Per axis:

- Every candidate gets a one-line definition and honest **Pros** and **Cons**.
- The **recommended option comes first**, labelled as recommended, with one "fits you because …" line grounded in the diagnosis answers.
- Include only candidates that genuinely fit. For a library, CLI or single R package there is no topology choice: skip that axis and say why.
- Close by stating how topology and code organization compose.

House defaults that override generic advice:

- Unsure on topology → **modular monolith**.
- Coding agents make most changes → favor by-domain or vertical slices with enforced module contracts and a short per-module README or AGENTS.md; avoid deep Clean/Onion layering that spreads one change across many directories.
- Framework-centric stacks (Shiny, Django) → follow the framework's convention instead of fighting it with heavy hexagonal layers.
- Thin CRUD app → layered by technical role is fine; by-domain or hexagonal structure costs more than it returns there.
- Add CQRS, event sourcing or event-driven overlays only when a concrete requirement demands them.

When candidates are close, weigh them against the 3–7 characteristics that matter; for an existing repo always include the status quo.

Let the user choose. If they pick against the recommendation, accept it and flag any consequence.

### 4. Record the decision as an ADR

Context, the decision drivers from step 2, the real options from step 3, consequences including the chosen option's downsides, and a review date.

### 5. Implement — scaffold or migrate

- **New repo:** scaffold the folder skeleton for the chosen pattern, adapted to the repo's name and language.
- **Existing repo:** an **incremental migration plan** (strangler fig): smallest first move, what moves where, build green at every step. Never a big-bang rewrite.
- Make the new boundaries enforceable: read `members/fitness-functions/SKILL.md` (via the `architecture` router) and add one check that fails CI when a module reaches into another module's internals. That skill picks the tool; do not choose it here.

### 6. Verify

The build/test command and the boundary check from step 5 pass. For a migration, confirm the first step is green before listing the rest.

## Once topology lands on microservices

Choose the style inside each bounded context with its business-logic pattern: the "Architecture follows the pattern" table in `members/ddd/SKILL.md`. Find bounded contexts with `members/ddd/SKILL.md`, cut and wire services with `members/microservices-design/SKILL.md` (both via the `architecture` router). This skill's only rule: extract from a modular monolith along module seams already proven by change-locality, never along technical layers.

## Related skills

Sibling sub-skills, each read via the `architecture` router:
- `members/ddd/SKILL.md` — domain boundaries unclear; bounded contexts must be found first.
- `members/microservices-design/SKILL.md` — services exist and their boundaries, communication or contracts need design or review.
- `members/logical-component-design/SKILL.md` — decomposing a new system or feature into named logical components.
- `members/c4-modeling/SKILL.md` — drawing the chosen architecture as Context, Container or Component diagrams.
- `members/coupling-cohesion/SKILL.md` — measuring whether an existing decomposition is sound.
