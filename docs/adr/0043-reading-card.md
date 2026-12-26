# ADR-0043: A second model writes a reading card, and its faults are findings

## Status

Accepted (2026-12-25). Amended 2026-12-26: a fault that stays open is listed
once.

## Context

The review judges a change by its criteria. It does not say what the system
does differently afterwards or which places a person should read, and it misses
faults: of 47 faults known from merged pull requests it named 12. With the card
of the `lesekarte` skill, written by a cheaper model on the same input, it was
34. Of the 61 faults on the measured cards 53 were true.

## Decision

After the review, `scripts/pr_card.py` asks a second, cheaper model
(`CARD_MODEL`) for the card. It gets the review's input with line numbers in the
diff, and the same credentials, read-only tools and base checkout. Its system
prompt is `scripts/pr_card_prompt.md` around the skill's own prompt, read at the
agents pin ([ADR-0042](0042-pinned-factory-criteria.md)). Both are German like
the card, because this wording was measured. The prompt now counts for merges,
so the skill is protected ([ADR-0025](0025-small-skill-edits-low-risk.md)).

Each fault becomes a finding before the review artifact is uploaded: `warning`,
or `info` when only a text is wrong. The verdict becomes the stricter one of
what it was and what the findings allow. So the verdict, the inline comments
and Rework work as before and know nothing of cards. The faults join after the
rule that lowers a re-review's late warnings, because a card words a fault that
is still there anew each time.

Amended 2026-12-26: a re-review repeats every open finding word for word, the
faults of an earlier card too, and the new card names them again in other words.
On #1625 two open faults were so listed as two, then four, then six. Now a line
holds either the repeated faults or the card's. The repeated ones stay, unless
the card's are graver or, as grave, more. Always taking the card's would lose a
fault where two share a line and the card names one of them. The price: where
the card names only a new fault on such a line, it is not listed until the
repeated one is fixed.

A card that saw only part of the diff, or says `Durch` and still asks a
question, is put in lane `Lesen` with a fixed reason; `Zurück` stays. Too many
faults or places and too long a place are cut; a wrong field drops the card.

The sticky comment opens with the card's lane and a line that says whose turn
it is: a factory run comes first (an agent works on the change, or the review
waits for the usage limit), the maintainer reads, one click is left, or it merges
itself. While an agent works, the card's questions stay out. `scripts/pr_turn.py` decides this once, for the line,
`needs-review` and the reviewer request; risk and author no longer count.
Auto-merge needs a card in lane `Durch`. A refused arming asks for the click, no
longer with `needs-review` ([ADR-0011](0011-pr-review-merge-exception.md),
decision D).

## Alternatives considered

- **A longer review.** Rejected: every extra step runs on the more expensive
  model. The gain came from a second context that asks another question.
- **Show the card, leave the findings alone.** Rejected: Rework fixes only
  findings, and the verdict would stay `pass`.

## Consequences

- A review uses about 40 % more of the usage limit or the API credit.
- More verdicts are `concerns`: more Rework rounds, and more heads held by the
  review gate ([ADR-0032](0032-reach-concerns-human-release.md)).
- Rework serves only `agent/` branches; elsewhere a person acts on the faults.
- Publish does not read the linked issue. Where a person already has it, the
  comment still promises an agent, and Rework's gate sets `needs-review`.
- Drafts and forks get no card. A card that fails, takes over 240 seconds or
  has a wrong field is dropped with a warning on the run. Nothing retries it.
