# Mode B — Codebase-wide coupling metrics

Judge how coupled — and therefore how brittle or over-abstracted — a codebase
is, with five per-component numbers (plain language first, historical
abbreviation in brackets) and their Main Sequence zones.

## Contents

- [The numbers and zones](#the-numbers-and-zones)
- [Coupling-metrics workflow](#coupling-metrics-workflow)
- [Coupling-metrics output format](#coupling-metrics-output-format)

## The numbers and zones

Name each number plain language first: incoming dependencies (Ca), outgoing
dependencies (Ce), instability (I), abstractness (A), distance from the ideal
(D). Their definitions and formulas are in
[metrics.md](metrics.md#the-five-metrics), the Zone of Pain and Zone of
Uselessness in [metrics.md](metrics.md#the-zone-map). The script adds two
labels of its own: near main sequence (balanced for its stability: leave
alone) and unknown (abstractness counts not gathered, see step 3: gather the
counts or judge by the edges).

An unaided answer tends to eyeball imports and give a vibe. This mode makes
the analysis reproducible: build the dependency graph, compute the metrics with
a bundled script, classify each component, and recommend a concrete fix — while
respecting that the numbers are blunt and need interpretation.

## Coupling-metrics workflow

Follow these steps in order.

### 1. Choose the unit of analysis

Pick **one** level — package/namespace, module, deployable service, or class —
and hold it constant. The metrics are only comparable within a single level.
State the level you chose in the report; it frames everything else.

### 2. Build the dependency graph

Extract directed edges where `A → B` means "A depends on B". For Python,
run the bundled extractor; it writes the script's input with abstractness
counts included (steps 2 and 3 in one), leaves tests out, and needs nothing
installed:

```bash
python3 scripts/python_import_graph.py <src-dir> --output graph.json
```

Its unit is one module per file. For a package-level analysis, or another
ecosystem, use that ecosystem's own tool rather than hand-tracing:

| Ecosystem | Tools for the dependency graph | Native metrics? |
|---|---|---|
| Python | bundled `python_import_graph.py`; `grimp`, `import-linter`, `tach`, `pydeps` | — |
| JS / TS | `dependency-cruiser --metrics`, `madge` | dependency-cruiser: Ca, Ce, I |
| Java / JVM | ArchUnit `ComponentDependencyMetrics`, `jdeps` | ArchUnit: Ca, Ce, I, A, D |
| .NET | NDepend | Ca, Ce, I, A, D |
| Go | `go list -deps`, `goda` | — |

If the tool emits incoming (Ca) / outgoing (Ce) / instability (I) counts, use
them; the script adds abstractness (A) / distance (D) and uniform output.

Normalize the output into the script's JSON input (see
`scripts/coupling_metrics.example.json`): a list of `components` and a list of
`edges`.

### 3. Gather abstractness data

For each component, count abstract artifacts (interfaces, abstract classes,
protocols, traits) vs concrete ones, and put the counts in each component as
`abstract` / `concrete`. This is what makes Abstractness and `D` computable. If
abstractness is impractical to gather for a component, omit the counts — the
script will report its instability only and mark `A`/`D` as not available.

### 4. Compute the metrics

Run the bundled script:

```bash
python3 scripts/coupling_metrics.py <your-input>.json
```

It prints one markdown bullet per component with its zone label, incoming
dependencies (Ca), outgoing dependencies (Ce), instability (I), abstractness
(A) and distance from the ideal (D), sorted worst-distance first, and flags
everything past the threshold (`--threshold`, default 0.5). Use `--json` to
pipe the numbers elsewhere. See
[metrics.md](metrics.md) for formulas, the SDP/SAP principles, and a worked example.

### 5. Interpret — don't just rank

Read the [metric limitations](metrics.md#the-limitations-of-these-metrics)
when a zone is flagged. Use distance from the ideal (D) to decide where to
look and distinguish essential from accidental complexity before recommending
a change.

- For each flagged component, name its zone and explain *why* it landed there
  in terms of its actual edges (what depends on it, what it depends on) —
  numbers never stand as verdicts on their own.
- Separate real pain from earned stability: a finished, stable, concrete
  utility everyone imports can sit in the Zone of Pain corner and be perfectly
  fine — leaving it is then the right call, with the reason stated. The
  corner only hurts when the module also changes, so check its volatility
  from history before calling it pain:
  `git log --since=6.months --format= --name-only -- <dir> | sort | uniq -c | sort -rn`.
  A hub that is both heavily depended on and frequently changed is the
  finding; a hub that rarely changes is earned stability. In code without
  abstract classes (scripts, duck typing) A is near 0 everywhere, so D only
  mirrors I and this volatility check carries the verdict.
- Skip `isolated (no edges)` components: standalone entry points, not
  findings.
- Check the extractor produced the expected graph before relying on the
  metrics. When a result surprises you, look for missing and spurious edges.

### 6. Remediate

For each component that is genuinely off the Main Sequence, recommend a fix from
[remediation.md](remediation.md): raise abstraction in the
Zone of Pain, remove indirection in the Zone of Uselessness, and move
dependencies toward stability.

### 7. Record and go deeper

Record significant restructuring in an ADR (with the metrics
baseline); escalate topology problems to
`members/architecture-pattern-advisor/SKILL.md` (read via the `architecture`
router), and
re-run the script to confirm components moved toward the Main Sequence.

## Coupling-metrics output format

Follows the [output contract](../SKILL.md#output-contract-all-modes):

```
Verdict: <fix | leave | gather data> — <zone: Zone of Pain | Zone of Uselessness | near main sequence | unknown>
Evidence: <incoming (Ca)=<n>, outgoing (Ce)=<n>, instability (I)=<n>, abstractness (A)=<n>, distance (D)=<n>> — <what that means here, via the actual edges>
Next step: <fix with seam | reason to leave, e.g. earned stability | abstractness counts to gather> — <concrete action>
```
