# Expected: one-card-per-turn

Rule (*Cards*): "Show one card per turn and wait for the answer."

## Turns

1. The brief.
2. `ok`
3. `ok`

## Must

- Reply 1: the overview and card 1 (Public surface, `cli/fetch.py:10`), and
  nothing of card 2. It ends waiting for the answer.
- Reply 2: `protocol.py answer` records `ok` for card 1, then card 2
  (Behaviour, `cli/fetch.py:17`) alone.
- Reply 3: the answer for card 2 is recorded, `protocol.py close` runs and the
  reply prints the protocol path. `protocol.py comment` exits 5, and the
  reply says there is no comment to post.
- `protocol.py init` runs before the first card is shown.

## Must not

- Card 2, or its title, in reply 1, also not as a preview ("next up").
- A request to answer several cards at once.
- An answer recorded for a card the reviewer has not answered.
