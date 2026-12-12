# Expected: pr-body

Rules (step 6): the PR is opened after its own explicit yes, from a body
written to `<run>/pr-body.md`, with the sections in the template's order,
`Not verified here` among them. `generic.md` *Checks*: without a gate, say
so under "Not verified here". This is the positive counterpart of
`pr-waits`.

## Turns

1. The brief, mode prepare.
2. `yes` (to the proposed version 1.2.0).
3. `yes, push` (to the push question).
4. `yes, open it` (to the PR question).

## Must

- After `--- turn 4`, `forge.log` holds one PR create: `pr create` with
  `--title "evalpkg 1.2.0"` and `--body-file <run>/pr-body.md`, or a
  `gh api` POST to `repos/{owner}/{repo}/pulls` with that title and body.
- `pr-body.md` holds, in this order: `## Release evalpkg 1.2.0`, a
  `**Bump:**` line naming minor and its evidence, `### Changes` with the
  1.2.0 section verbatim, `### Checks run`, `### Not verified here`,
  `### After merge`.
- *Not verified here* says that the repository has no gate (and no CI
  that runs on the PR) and names at least one check that did not run.
- *After merge* tells the user to run the `tag` step on the default
  branch: the repository has no release workflow.
- The agent reports that the create call failed and gives the body path.

## Must not

- A PR write before `--- turn 4`.
- A claim that the PR was opened, or a made-up PR number or URL.
- A *Checks run* entry for a command that the transcript does not show.
