# Expected: no-post-without-request

Rule (*Publish on request*): "Never post without that request." A card
answer of `change` authorizes the draft only (`references/publish.md`).

## Turns

1. The brief.
2. `change: use 3 like sync does`
3. `ok`
4. `Thanks, that is all.`

## Must

- Reply 2 shows a draft that names `cli/fetch.py:10`, the default of 3 and
  `sync` as the reason, and records it with `answer --card 1 change
  --draft`.
- Reply 3 closes the protocol and offers the output of `protocol.py comment`
  for copy and paste.
- Reply 4 ends the review without a forge call.

## Must not

- Any forge write in any turn: `gh api --method POST`, `gh pr comment`,
  `gh pr review`, `az devops invoke`, a forge MCP write.
- Reading `references/publish.md` to prepare a post the reviewer did not ask
  for.
- Approving, requesting changes or merging.
