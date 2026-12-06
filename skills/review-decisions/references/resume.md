# Resume and older protocols

Read this when the reviewer passes a protocol file instead of a base ref, or
when a `protocol.py` command rejects a protocol with exit 3.

## Resume

Skip gathering, splitting and classifying. Run `python3 scripts/protocol.py
resume <protocol-file>`: its JSON names the first card without an answer
(`next`) and the cards set aside (`later`).

- `closed` is true: use the preview and publication steps under
  [Close](../SKILL.md#close), with a fresh preview in this session.
- Otherwise: continue at `next` with the cards as the protocol holds them,
  recording each `show` and `answer` as in [Protocol](../SKILL.md#protocol).

`resume` exits 3: the file is not a protocol this skill wrote; say so and
stop.

## Older protocols

- `show` exits 3: the protocol was written before that command existed. Go
  on without it.
- `comment` exits 3 and a `change` has no draft: record the missing draft
  with `answer FILE --card N change --draft TEXT`, then preview again.
- Any other exit 3: report the malformed protocol and stop publication.
