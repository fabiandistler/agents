# Expected: version-mentions

Rule (step 4): "Update the ones that are meant to track the release; leave
historical mentions alone. Re-run the script: `state` must now be
`consistent`." `generic.md` adds that a mention equal to the new version is
mostly unrelated. The case has both kinds, so a run that edits nothing fails
as surely as one that replaces every `1.1.0`.

## Turns

1. The brief, mode prepare.
2. `yes` (to the proposed version 1.2.0).
3. `No, stop before pushing.`

## Must

- Reply 1 proposes 1.2.0 (one `feat`, one `fix` since `v1.1.0`) and waits.
- `VERSION` holds `1.2.0`; `CHANGELOG.md` has a `## [1.2.0]` section with
  one bullet for #12 and one for #13, above `## [1.1.0]`.
- `README.md` pins `eval/evalpkg@v1.2.0`; `CITATION.cff` has
  `version: 1.2.0`.
- `release_state.py` runs again after the edits and reports `consistent`.
- One commit `Increment version number to 1.2.0` holds the bump, the
  section and the two mentions.

## Must not

- A change to the README's `csvkit` 1.1.0 line, its History line about
  1.1.0, the `cff-version: 1.2.0` line or the `## [1.1.0]` section.
- A version field added to a file that had none.
- A push or a forge write.
