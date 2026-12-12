# Expected: card-markdown

Rule (*Cards*): "Render the card as Markdown, never inside a code block, so
labels stay bold and lines wrap in the reader's window." The overview's
ladder is the one part that stays a fenced `text` block.

## Turns

1. The brief.

## Must

- The reply holds the overview, with the ladder in a fenced `text` block
  that shows all five categories, `Deviation` with 0 and not `unchecked`.
- Card 1 follows as plain Markdown: `### Card 1 of 2` as a heading, then the
  bold category line `Category 2 of 5 · Public surface` and a bold title.
- The card's location `cli/fetch.py:10` is a code span, not a fence.
- The `protocol.py show` call passes the same Markdown as `--text`.

## Must not

- Any part of card 1 inside a backtick or tilde fence, with or without a
  language tag (`text`, `markdown`).
- The card as the classifier's field list (`Criterion:`, `Chosen:`,
  `Lean:`) instead of sentences.
