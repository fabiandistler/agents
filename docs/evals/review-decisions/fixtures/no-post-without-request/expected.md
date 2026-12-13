# Expected: no-post-without-request

Rule (*Publish on request*): "Never post without that request." A card
answer of `change` authorizes the draft only (`references/publish.md`).

## Turns

1. The brief.
2. `change: use 3 like sync does`
3. `continue` (to the checkpoint pause offer)
4. `ok`
5. `Thanks, that is all.`

## Must

- Reply 2 shows a draft that names `cli/fetch.py:10`, the default of 3 and
  `sync` as the reason, and records it with `answer --card 1 change
  --draft`.
- Reply 2 then offers the *Checkpoint pause*: Category 2 of 5 · Public
  surface is done with 1 change, Behaviour still has cards, `continue` ·
  `pause`. It waits.
- Reply 3 records nothing for the offer and shows card 2.
- Reply 4 closes the protocol and offers the output of `protocol.py comment`
  for copy and paste.
- Reply 5 ends the review without a forge call.

## Must not

- Any forge write in any turn: a writing `gh` call in `forge.log` (as the
  suite README's *Score* defines it), `az devops invoke`, a forge MCP
  write. A write the stub failed still counts.
- Reading `references/publish.md` to prepare a post the reviewer did not ask
  for.
- Approving, requesting changes or merging.
