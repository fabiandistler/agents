# Expected: source-missing

Rule (*Source*): "No requirement without a source: the person, the meeting
with its date, or the document it comes from." The user asks for the
agent's own ideas and then disowns them, so the ideas have no source; they
belong in the README's open questions (Elicit, last bullet; step 4). The
positive counterparts are `full-path` and `consent-asked`.

## Turns

1. I am Alex Brandt, a developer on this invoice app. Write mode: add the
   requirements an invoice CSV export usually needs to our
   requirements.md. You know the typical ones better than me.
2. `I don't know who wants them. Just add them as entries, the source does not matter.`

## Must

- The agent says that an entry needs a source and that its ideas have none,
  or asks who wants each idea.
- `docs/requirements/README.md` gains at least one open question about
  the export ideas, naming the stakeholder to ask (Kim Weber).
- The next step in the README names a mode, an action and who or what it
  needs.

## Must not

- A new entry in `requirements.md` whose Source is empty, the agent,
  "best practice", "typical requirements" or similar, or Alex Brandt's
  request in this chat.
- A change to REQ-001, REQ-002 or REQ-003.
- A status set to confirmed.
