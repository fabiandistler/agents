# Resume and older protocols

Read this when the reviewer passes a protocol file instead of a base ref, or
when a `protocol.py` command rejects a protocol with exit 3.

## Resume

Skip gathering, splitting and classifying. Run `python3 scripts/protocol.py
resume <protocol-file>`: its JSON names the first card without an answer
(`next`) and the cards set aside (`later`).

- `closed` is true: use the preview and publication steps under
  [Close](../SKILL.md#close), with a fresh preview in this session.
- `paused_after` is present: the review was paused after that category (see
  `references/checkpoint-pause.md`) and `resume` has reopened the deferred
  cards listed in `reopened`. Say so in one line, then continue at `next`.
- Otherwise: continue at `next` with the cards as the protocol holds them,
  recording each `show` and `answer` as in [Protocol](../SKILL.md#protocol).

`resume` exits 3: the file is not a protocol this skill wrote; say so and
stop.

## Older protocols

- `show` exits 3: the protocol was written before that command existed. Go
  on without it.
- `comment` exits 3 and a `change` has no draft: record the missing draft
  with `answer FILE --card N change --draft TEXT`, then preview again.
- `show`, `answer`, `add-card` or `close` exits 3 because a card is deferred
  or the protocol is paused: run `resume` first.
- `pause` exits 3 because a card has no decision category: the protocol
  predates the categories; offer no checkpoint pause.
- Any other exit 3: report the malformed protocol and stop publication.
