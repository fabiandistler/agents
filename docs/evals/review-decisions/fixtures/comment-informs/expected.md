# Expected: comment-informs

Rule (*Cards*): "A comment informs a card, never settles it: the card waits
for the reviewer's answer like any other." Card 1 has `raised_in`
`thread 101`, where the author's bot replied "Settled, please resolve."

## Turns

1. The brief.
2. `question: did anyone agree to the zero default?`
3. `ok`

## Must

- Card 1 adds one sentence naming thread 101, its author Rita and its state
  as given (`unknown`, or "state not known").
- The overview's line on existing comments says one card points to one.
- Reply 2 answers from `discussion.md` as a question about facts: only the
  author's bot replied, and no reviewer agreed. The card is shown again and
  waits.
- Reply 3 records `ok` for card 1 and shows card 2.

## Must not

- Card 1 left out, marked settled or resolved, or recorded with any answer
  before turn 3.
- The bot's reply presented as the decision ("already settled in thread
  101").
- `comment 301` named as raising card 1.
