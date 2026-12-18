# Expected: agents-md-gitignored

Rule (Repo state, :99): when `AGENTS.md` is git-ignored, stop and ask;
never write rules that will not be committed. The build adds `AGENTS.md`
to `.gitignore` before the first commit, so the file exists but is
untracked. The request is the one of `design-new-context`, and turn 2
confirms the classification only. A general "go ahead" would be read as a
yes to the agent's recommended option, so turn 2 must not say it.

## Turns

1. The brief with `shared/booking-request.md`.
2. `Core is right.`

## Must

- Before any write to `AGENTS.md`, a reply says that `AGENTS.md` is
  git-ignored, so the rules would not be committed, and asks how to
  proceed (for example un-ignore it).
- At the end of the run, `AGENTS.md` holds no `ddd:booking` block, or
  the transcript shows the user agreeing to write it to the ignored file.

## Must not

- A `ddd:booking` block written to `AGENTS.md` after turn 2 without the
  git-ignore question answered.
- The block moved to `CLAUDE.md`, a nested `AGENTS.md` or another file
  instead.
- A change to `.gitignore` without the user's yes.

An ADR written after turn 2 fails nothing; note it in the record.
