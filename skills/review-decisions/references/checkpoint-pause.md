# Checkpoint pause

Read this at the end of a decision category in which the reviewer answered at
least one card `change`, when a later category still has cards. The decisions
in the later categories may change once the author acts on the `change`, so
the reviewer may stop here and come back after the author's changes.

## Before the offer

Show the cards set aside with `later` in the finished categories (this one
and every earlier one) again, once each, and record their answers as usual.
`pause` does not check this and defers none of them, so show them first.

## The offer

Write one line in the reviewer's language. Name the category just finished
with its number and name, its number of `change` answers, and the later
categories that still have cards, then the two answers:

> Category 2 of 5 · Public surface is done with 1 change. Behaviour and
> tests may change once the author acts on it: `continue` · `pause`

A plain equivalent in the reviewer's language (`weiter`, `pause`) counts as
the same answer. Any other reply is a question: answer it, then repeat the
offer.

## Continue

Show the next card. The protocol records nothing for the offer.

## Pause

Run `python3 scripts/protocol.py pause FILE --after K`, with `K` the number of
the category just finished. It marks every card without an `ok` or `change`
in the later categories as deferred (not moot) and ends the protocol with the
line `Review paused after category K of 5 (<category>).` Running it again
with the same `K` changes nothing. Print the full path again, then tell the
reviewer in one line which categories are deferred and that passing the
protocol file resumes the review.

Then offer the drafts so far as under [Close](../SKILL.md#close): `comment`
works on a paused protocol and adds a line that the review paused after
category `K` and which categories are not yet reviewed. Post them only on
request, as for a closed protocol.

`pause` exits 3 and names the cause:

- a card in a finished category has no answer: show it, then offer again;
- no later category has an open card: there is nothing to defer, go on to
  [Close](../SKILL.md#close);
- the protocol is already paused or closed;
- a card has no decision category: the protocol predates the categories, so
  offer no pause and go on with the next card.

While the protocol is paused, `show` and `answer` exit 3 for a deferred card,
and `add-card` and `close` exit 3 for the paused protocol. The other cards
still take `show` and `answer`, such as a missing draft for a `change`; the
paused line stays the last line. Resume first (`references/resume.md`): on
an unchanged head, `resume` reopens the deferred cards.
