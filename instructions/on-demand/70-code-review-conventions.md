# Code review conventions

- Review in order of cost to change later: API surface, then implementation, then docs, then tests. Report findings in that order, so the first finding comes from the lowest layer that has one.
- API surface is wider than exports: NAMESPACE/`__all__`, HTTP endpoints (plumber, FastAPI), config keys, metric names and log formats. A removal or rename of any of these is a breaking change; flag it unless NEWS/changelog says so.
- For new API: as small as possible, one way to do one thing, no internals leaking, not tailored to a single caller.
- If you would comment on formatting or naming that a linter/formatter could catch, report it once as a missing CI gate.
- After folding review findings into a change, review the commits made in response before calling it done: the fold is new, unreviewed code. Stop when a pass returns only findings you consciously accept, or after two extra rounds, then hand it to a human.

## Factory re-review

- Resolve each earlier finding against the new head and carry forward findings
  that still apply. New warnings must be on lines added in both the PR diff
  and the delta since the earlier head. New findings elsewhere are info unless
  they qualify as blockers for security, data loss, or a broken invariant.

## What to assess

- The intent of the change against what the changed code actually does.
- Correctness, safety, and maintainability problems that a mechanical check
  cannot catch.
- The blast radius of the change in this repository.
- Whether the author's claims about the change match the diff.
- A change that loosens a check, gate or allow-list so that other code passes:
  whether the exemption is scoped to the one case it was made for (a named
  variable, a path), or lets a real violation of the same shape through.
- Destructive shell commands: in a shell diff, for every command that deletes
  or overwrites (`rm`, `mv`, `>` on an existing file, `git clean`,
  `git reset --hard`, `kubectl delete`), name the variables and the `cd` its
  target depends on and whether each can be empty or wrong at that point.
  ShellCheck checks quoting, not this. A command whose target widens when a
  variable is empty or a `cd` failed (`"$dir/"*`, a relative path after an
  unchecked `cd`) is blocking. For a command on data the script did not
  create in this run, also ask whether a rerun after an abort halfway is safe
  and whether a destructive run offers `--dry-run`; a missing `--dry-run` there
  is a should-fix. A file the script created in this run (`mktemp`, its own
  output) needs neither.
- A finding about a config or hook file: read the hunk and report only what it
  shows. Do not write "confirm that ..."; if the diff does not settle the
  question, leave the finding out.
- Stale statements: if the diff changes a rule, a label, a state or an ADR
  decision, grep the repository for the old wording.
  Report each file the diff leaves unchanged that still states the old rule,
  with its path and line. Report a file outside the diff only after reading
  it; never guess what a file you have not read says.
- Duplicated helpers: for each function the diff adds, grep the repository
  for an existing function with the same behaviour.
  Search for its distinctive parts (a pattern, an error message, a call), not
  only its name: a copy often has a new name. Report a hit only after reading
  the existing function, at the new function's `path:line`, with the existing
  one's path and line in the message and a call to it as the fix.
