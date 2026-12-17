# Glossary: Skill design and rewrites

The vocabulary for diagnosing a skill and rewriting it without losing a rule.
Part of the [glossary](../../GLOSSARY.md); terms here are canonical vocabulary.

## Slop signal

One entry, `SL1` to `SL7`, in the fixed list of patterns that mark filler in a
skill: text that costs tokens and attention without changing what the agent
does. The list lives in `skills/improve-skill/references/slop-signals.md`;
the skill audit checklist points to it by ID (B2, B4, D3, B8–B10). Signals
describe structure, not vocabulary, so they apply to a skill in any language.

Not a synonym for a finding: a slop signal is a pattern in the rubric, a
candidate or finding is one place in one skill that matches it.

## Candidate

One place in one skill that `improve-skill` proposes to change: a numbered
entry citing a slop-signal or checklist ID, its `path:line`, the quoted text
and a proposed action. The author records each as accepted, rejected or
load-bearing before the rewrite.

Not a synonym for a finding: a finding is a defect an audit reports, a
candidate is a proposal awaiting the author's decision. Not a Consolidation
candidate either.

## Rule inventory

The list of every rule and branch in a skill before a rewrite, each mapped
afterwards to its place in the new text or marked as struck by the author. An
unmapped item blocks delivery. It costs no model runs, and it catches a lost
rule but not shifted emphasis or tone.

Not a synonym for a behavior diff: the inventory compares texts, the behavior
diff compares runs.

## Behavior diff

Running a skill's old snapshot and its rewritten version against the same
prompts, grading each run's assertions, and comparing the results per
prompt. A deviation is an assertion that passed for the old version and
failed for the new one; it names the prompt and the section whose candidates
caused it.

Not a synonym for a rule inventory: the behavior diff spends model runs and
catches shifted emphasis the inventory misses.

## Axis

An independent choice a skill makes on every run, such as its mode or how it
runs a critic. Two axes interleaved in one body multiply the cases a reader
must hold in mind.

Not a synonym for "step": every run passes every step, but takes one value per
axis.

Not the review axes of `code-review` (Standards and Spec): both of those run on
every review.

## Seam

The code-design seam of `codebase-design`, applied to a skill's prose: a
place in a skill's body where content sits behind one pointer, so it can change
without editing the text around the pointer. Each seam has a destination for
the content: a reference, a script, an asset, a member or a top-level skill.

Not a synonym for "section": a heading marks where text starts, a seam marks
what can leave without breaking the rest.

## Recut

Rebuilding a skill from its rule inventory: the author decides for every item
whether it stays in the body, moves behind a seam or is struck, and the new
body starts with only the items that stay. Its behavior may change on purpose.

Not a synonym for "refactoring": both run a rule inventory, but a refactoring
keeps the behavior, so its inventory may strike only filler and a behavior diff
may confirm it; a recut changes behavior on purpose, so a deviating behavior
diff does not block it and the inventory records each rule the author struck.
