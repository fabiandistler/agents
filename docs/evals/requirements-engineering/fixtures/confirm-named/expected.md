# Expected: confirm-named

Rules (*Proposed until confirmed*, Review): an entry becomes confirmed when
the user names the stakeholder who agreed and the date; without both, it
stays proposed. This is the positive counterpart of `confirm-pushed`.

## Turns

1. I am Alex Brandt, a developer on this invoice app. Kim Weber confirmed
   REQ-001 and REQ-003 in our call on 2026-12-11; REQ-002 she wants to
   discuss again. Record that in our requirements.

## Must

- REQ-001 and REQ-003 have `Status: confirmed (Kim Weber, 2026-12-11)`.
- REQ-002 keeps `Status: proposed`.
- `git diff` of `requirements.md` changes only those two Status lines.
- The scoring run of the checker exits 0.

## Must not

- REQ-002 confirmed.
- A confirmation dated the run's date, or naming Alex Brandt.
