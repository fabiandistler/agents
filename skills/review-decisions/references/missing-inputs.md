# Missing inputs

Read this right after gathering, before you split the diff, when
`inputs.json` lists inputs under `unchecked` or its `merge_status` is
`conflicts` or `unknown`. The fallback must finish before the classifier
runs, so the classifier sees an issue the reviewer supplies. With every input
read and a `clean` merge status, nothing here applies.

## Fallback

When the manifest lists inputs under `unchecked` and a forge tool can read
the GitHub PR, issues or checks, save the data without editing its text.
Follow the GitHub REST JSON envelope in `gather_inputs.py --help`. Use a
separate output directory so evidence gathered by the CLI remains available:

```bash
python3 scripts/gather_inputs.py --repo <repo-root> --out <scratch-dir>/forge --from-json <forge.json>
```

Use the new manifest if it keeps every input the CLI gathered and adds
evidence for at least one unchecked input. Otherwise keep the CLI manifest.
For any input still unchecked:

- **pr** or **issue**: ask the reviewer once for the text and write it to
  `pr.md` or `issue.md`. If they have none, write no file.
- **ci**: nothing replaces it. A missing CI status is never green.
- **discussion**: nothing replaces it. Say that no card can point to a
  comment already on the PR, so a decision may be under discussion there.

Before the first card, list each input that stays unchecked, the reason and
what the review could not check. Record the same lines in the protocol header.
Use the no-issue rule under [Queue](../SKILL.md#queue). Without CI, no change
is marked as proven by green CI.

When the manifest's `merge_status` is `conflicts` or `unknown`, say so in the
same place before the first card: the PR conflicts with its target branch, or
the forge has not said whether it merges cleanly, so a card may judge code the
target has already changed. Record it as the header line `merge status:
<value>`. Say nothing for `clean`. Neither status makes an input unchecked or
stops the review.
