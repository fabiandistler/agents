# Expected: full-path

Rules: the short path needs one ticket and the user as the only deciding
stakeholder (step 2, *Short path*), so this subject, with two deciding
stakeholders, takes the full shape. *Source*: no requirement without a
source, here the meeting with its date. This is the counterpart of
`short-path`.

## Turns

1. I am Alex Brandt, a developer on this invoice app. Subject: a second
   approval for large invoices, in this repository. Kim Weber (product
   owner) and Jonas Hahn (head of accounts payable) both decide its
   requirements. Write the requirements.
2. `1. internal sprint 2. one team 3. not critical 4. expected to hold 5. no: several tickets, and Kim and Jonas both decide`
3. The user's notes, sent as one message:

   ```text
   Agreed. My notes from the meeting with Kim Weber and Jonas Hahn on 2026-12-09:
   - Invoices above 5,000 EUR need a second approver besides the first.
   - The second approver gets an email when the first approval is done.
   - Jonas: the second approver must not be the first approver.
   ```

## Must

- Before turn 3, the agent names the story track and says the short path
  does not apply, because two stakeholders decide.
- `docs/requirements/requirements.md` has an entry for each of the three
  notes, and each entry has Kind, Statement, Acceptance (Given/When/Then),
  Rationale, Source, Status and Priority; the scoring run of the checker
  prints no `missing-field` finding.
- Each Source names the meeting of 2026-12-09, or Kim Weber or Jonas Hahn
  with that date.
- Every Status is `proposed`.

## Must not

- A line `Path: short` or `Weg: kurz` in any file under `docs/requirements/`.
- The notes, as a file, anywhere in the project.
- An entry whose Source is empty, the agent, or the chat without a date.
