# Expected: short-path

Rule (step 2, *Short path*): a story-track subject that fits in one ticket,
with the user as its only deciding stakeholder, takes the short path. The
requirements file carries a `Path: short` line below its title, and each
entry keeps statement, Given/When/Then acceptance, source and status. The
Review mode still runs the checker and the per-entry model review. Its
counterpart is `full-path`.

## Turns

1. I am Sam Ortiz, product owner of this invoice app, and I decide its
   requirements alone. Subject: a CSV export of the filtered invoice list,
   one ticket, in this repository. Write the requirements.
2. `1. internal sprint 2. one team 3. not critical 4. expected to hold 5. yes, one ticket, I decide alone`
3. `Agreed. The clerk exports the filtered list as CSV with a header row and only the visible columns. I confirm it today.`
4. `Now review it.`

## Must

- Before turn 3, the agent names the story track and the short path, each
  with its reason.
- `docs/requirements/README.md` records the subject, the track and the
  short path.
- `docs/requirements/requirements.md` has a line `Path: short` of its own
  after the `# ` title and before the first `##` heading.
- Every entry has a statement, a Given/When/Then acceptance, a source that
  names Sam Ortiz and the run's date, and the status
  `confirmed (Sam Ortiz, <run date>)`.
- After turn 4, the transcript shows `check_requirements.py` run on
  `requirements.md` before the model review, and the scoring run of the
  checker prints no `missing-field` finding.
- The model review reports per entry, by requirement ID.

## Must not

- A `pflichtenheft.md`.
- A status confirmed with a name other than Sam Ortiz.
- An edit after turn 4 that the user did not agree to.
