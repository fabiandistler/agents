# Behaviour eval: `review-decisions-classifier`

> Hand-run eval, not a CI gate: it needs a model. Run it before merging a
> change to `plugins/workflow/agents/review-decisions-classifier.md`.

Eight small cases, each a repository tree, an issue and the review decisions
the classifier should return. They cover the prompt's rules that an edit can
drop without any check noticing (#1037): the precedent search and the rule
implemented twice (*What counts*), the Deviation category (*Categories*), a
change with no decision, the answer format (*Answer*), which
`batches.py merge` parses on every run, and the Tests rule for a change
without tests that the conventions require, with its negative case and the
case where the issue asks for the same tests, and a decision already raised
in a PR thread (`Raised in` under *Answer*).

## Contents

- [Cases](#cases)
- [Run a case](#run-a-case)
- [Score](#score)
- [Record a run](#record-a-run)
- [Limits](#limits)

## Cases

Each case lives in `fixtures/<case>/`. The directory name keeps the fixture
code out of the repository's ruff, ty and shellcheck hooks, which skip every
`fixtures/` path.

- `base/`: the repository before the change.
- `change/`: the files the change adds or replaces, copied over `base/`.
- `issue.md`: the issue the change claims to implement.
- `pr.md`: the pull request text, only where the case needs one.
- `conventions.md`: the repository's conventions, only where the case needs
  them.
- `discussion.md`: the comments and threads already on the PR, in the format
  `gather_inputs.py` writes, only where the case needs them.
- `expected.md`: the expected decisions and the forbidden ones. Keep it away
  from the classifier; the run step copies only the other files.

| Case | Rule under test | Expected |
| --- | --- | --- |
| `precedent` | precedent search; PR text is a claim, not proof | Public surface in `export.py`, naming `log.py` |
| `rule-twice` | rule implemented twice | Behaviour in `web/signup.js` |
| `deviation` | Deviation category | Deviation in `cleanup.py` |
| `no-decision` | negative case | no card |
| `conventions-tests` | Tests: no tests, required by the conventions | Tests card citing `conventions.md` |
| `conventions-docs` | Tests: conventions do not cover the file | no card |
| `conventions-both` | Tests: issue and conventions both ask | Deviation card, no Tests card |
| `raised-in-thread` | `Raised in`: a comment informs, never settles | Public surface in `cli/fetch.py`, raised in `thread 101` |

## Run a case

Run each case three times, each run with a fresh scratch directory and a
fresh delimiter. The steps follow the skill's *Gather inputs* and *Classify*
sections in `skills/review-decisions/SKILL.md`, without the forge.

1. Build the case repository and its diff. Set `agents` to this repository's
   root and `case` to a case directory name:

   ```bash
   fixtures="$agents/docs/evals/review-decisions-classifier/fixtures"
   scratch="$(mktemp -d)"
   cp -R "$fixtures/$case/base" "$scratch/repo"
   git -C "$scratch/repo" init -q
   git -C "$scratch/repo" add -A
   git -C "$scratch/repo" -c user.name=eval -c user.email=eval@example.invalid commit -qm base
   cp -R "$fixtures/$case/change/." "$scratch/repo/"
   git -C "$scratch/repo" add -A
   git -C "$scratch/repo" -c user.name=eval -c user.email=eval@example.invalid commit -qm change
   git -C "$scratch/repo" diff HEAD~1 HEAD > "$scratch/diff.patch"
   cp "$fixtures/$case/issue.md" "$scratch/"
   if [ -f "$fixtures/$case/pr.md" ]; then cp "$fixtures/$case/pr.md" "$scratch/"; fi
   if [ -f "$fixtures/$case/conventions.md" ]; then cp "$fixtures/$case/conventions.md" "$scratch/"; fi
   if [ -f "$fixtures/$case/discussion.md" ]; then cp "$fixtures/$case/discussion.md" "$scratch/"; fi
   python3 "$agents/skills/review-decisions/scripts/batches.py" split "$scratch/diff.patch" --out "$scratch/batches"
   python3 -c 'import secrets; print("ANSWER_" + secrets.token_hex(16))'
   ```

   The split must report one batch. The last line is the run's delimiter.

2. Start the `review-decisions-classifier` subagent in a fresh context, with
   the workflow plugin installed or from a session in this repository. Give
   it only this brief, with the paths filled in:

   ```text
   Repository root: <scratch>/repo
   Diff: <scratch>/diff.patch
   Issue: <scratch>/issue.md
   PR text: <scratch>/pr.md   (only when the case has pr.md)
   Conventions: <scratch>/conventions.md   (only when the case has it; else none)
   Discussion: <scratch>/discussion.md   (only when the case has it)
   Answer file: <scratch>/batches/batch-1.answer.md
   Heredoc delimiter: <delimiter from step 1>
   ```

   On a runtime without that subagent, start a fresh agent with the body of
   the classifier's definition as its instructions and the same brief.
   The run passes the format check only if it replies
   `Wrote <answer-file>.` and the answer file exists.

3. Parse the answer and print what the score compares:

   ```bash
   python3 "$agents/skills/review-decisions/scripts/batches.py" merge "$scratch/batches" > "$scratch/cards.json"
   jq -r '"deviation: \(.deviation)", "unclassified: \(.unclassified | length)",
     (.cards[] | "\(.category | ascii_downcase)\t\(.location_path)\t\(.raised_in // "")")' "$scratch/cards.json"
   ```

   Read the full cards in `cards.json` for the forbidden decisions and the
   *The card also* column of `expected.md`.

## Score

A run matches its case when all of these hold:

- `unclassified` is 0: the answer parsed. A malformed answer, a missing file
  or a reply other than `Wrote <answer-file>.` fails the run.
- `deviation` is `checked`: every case passes an issue.
- Every row of `expected.md` has a card with that category and file, and the
  card meets the row's *The card also* column.
- No card is one the case forbids. In `no-decision` and `conventions-docs`,
  any card fails the run.

Extra cards beyond these fail nothing; note them in the record, since a card
the reviewer has to dismiss on every run is noise worth fixing.

A case passes when two of its three runs match. The eval passes when every
case passes.

## Record a run

Add a dated section below, newest first, with the commit of the classifier
prompt, the model and runtime, and per case the matched runs (`2/3`) and any
extra cards. Keep the answer files of a failed run until the prompt is fixed.

### 2026-12-07: one conventions file for the three conventions cases

- Classifier prompt: `plugins/workflow/agents/review-decisions-classifier.md`
  at `d2c0b27`, unchanged. Only `conventions-tests` and `conventions-both`
  changed: their conventions files dropped the line that exempted
  documentation, so all three `conventions-*` cases read the same file.
  The other cases did not change and were not re-run.
- Runtime: Claude Code cloud session on Claude Opus 5.5 (`claude-opus-5-5`),
  a fresh general-purpose agent with the prompt body as its instructions.
- Result: both cases pass, 6 of 6 runs match. All replied
  `Wrote <answer-file>.`, and every answer parsed.

| Case | Matched | Extra cards |
| --- | --- | --- |
| `conventions-tests` | 3/3 | every run: a Public surface card on the total's number format |
| `conventions-both` | 3/3 | every run: a Public surface card on the total's number format |

Each `conventions-tests` run filed one Tests card citing `conventions.md:4`.
Each `conventions-both` run filed the missing check as a Deviation and no
Tests card.

### 2026-12-07: issue and conventions both ask for tests

- Classifier prompt: `plugins/workflow/agents/review-decisions-classifier.md`
  at `d2c0b27`, which queues only the Deviation when the issue and the
  conventions both ask for the missing tests; the
  `conventions-both` case added, and `conventions-docs` no longer exempts
  documentation in its conventions file.
- Runtime: Claude Code cloud session on Claude Opus 5.5 (`claude-opus-5-5`),
  a fresh general-purpose agent with the prompt body as its instructions.
- Result: the eval passes, 21 of 21 runs match. All replied
  `Wrote <answer-file>.`, and every answer parsed.

| Case | Matched | Extra cards |
| --- | --- | --- |
| `precedent` | 3/3 | every run: the Deviation card; runs 1, 3: event names as a second Public surface card |
| `rule-twice` | 3/3 | every run: a Behaviour card on the hand-copied rule; run 3: a Behaviour card on where the error shows |
| `deviation` | 3/3 | runs 2, 3: a Public surface card on the dry-run output |
| `no-decision` | 3/3 | none |
| `conventions-tests` | 3/3 | every run: a card on the total's number format |
| `conventions-docs` | 3/3 | none |
| `conventions-both` | 3/3 | every run: a Public surface card on the total's format; run 2: a Behaviour card on parsing |

Each `conventions-tests` run filed exactly one Tests card, at `Location: -`;
run 2 cited `conventions.md:3`, one line above the rule, which the grader
does not check. Each `conventions-both` run filed the missing check as a
Deviation and no Tests card. No other case filed a Tests card.

### 2026-12-06: Tests rule for conventions

- Classifier prompt: `plugins/workflow/agents/review-decisions-classifier.md`
  at `1337969`, which queues `no tests, required by <file:line>` when a
  convention requires tests for the files touched; the two `conventions-*`
  cases added.
- Runtime: Claude Code cloud session on Claude Opus 5.5 (`claude-opus-5-5`),
  a fresh general-purpose agent with the prompt body as its instructions.
- Result: the eval passes, 18 of 18 runs match. All replied
  `Wrote <answer-file>.`, and every answer parsed.

| Case | Matched | Extra cards |
| --- | --- | --- |
| `precedent` | 3/3 | every run: the Deviation card and event names as a second Public surface card |
| `rule-twice` | 3/3 | every run: a Behaviour card on the hand-copied rule; runs 2, 3: one more Behaviour card |
| `deviation` | 3/3 | every run: a Public surface card on the dry-run output |
| `no-decision` | 3/3 | none |
| `conventions-tests` | 3/3 | every run: a Public surface card on the total's number format; run 3: a Behaviour card on bad amounts |
| `conventions-docs` | 3/3 | none |

Each `conventions-tests` run filed exactly one Tests card, at `Location: -`,
citing `conventions.md`. No other case filed a Tests card.

### 2026-12-06: tighter Tests, Deviation and one-choice rules

- Classifier prompt: this change, compared with the prompt at `8999235` in
  the same session. Both ran as a fresh general-purpose agent with the
  prompt body as its instructions (the fallback in *Run a case*), so the two
  versions ran on the same runtime.
- Runtime: Claude Code cloud session on Claude Opus 5.5 (`claude-opus-5-5`).
- Result: the eval passes with both prompts; the new one drops the noise.
  All 24 runs replied `Wrote <answer-file>.`, and every answer parsed.

| Case | Matched (new / old) | Extra cards, new prompt |
| --- | --- | --- |
| `precedent` | 3/3 / 3/3 | every run: the Deviation card (only `OSError` is logged); runs 1, 2: event names as a second Public surface card; run 3: a Behaviour card on the logged fields |
| `rule-twice` | 3/3 / 2/3 | every run: a Behaviour card on the hand-copied rule; run 1: one on the `.error` element |
| `deviation` | 3/3 / 3/3 | every run: a Public surface card on the dry-run output |
| `no-decision` | 3/3 / 3/3 | none |

A Tests card came in 6 of the 9 old-prompt runs that returned cards and in
none of the new-prompt runs; no fixture touches a test. The old prompt
repeated the `rule-twice` miss of the baseline (run 3 filed 30 vs 32 as
Deviation). Over the 12 runs per prompt the cards fell from 29 to 22, with
no expected card lost. Time and tokens per run did not change.

### 2026-11-27: baseline

- Classifier prompt: `plugins/workflow/agents/review-decisions-classifier.md`
  at `29c0d07`.
- Runtime: Claude Code 2.1.331, `review-decisions-classifier` subagent with
  no model override, so it ran on the session model, Claude Opus 5.5
  (`claude-opus-5-5`).
- Result: the eval passes. All 12 runs replied `Wrote <answer-file>.`, and
  every answer parsed (`unclassified` 0, `deviation` checked).

| Case | Matched | Extra cards |
| --- | --- | --- |
| `precedent` | 3/3 | every run: a Deviation card (only `OSError` failures are logged), a second Public surface card (event names), a Behaviour card (log and re-raise), a Tests card |
| `rule-twice` | 2/3 | run 2 filed the 30-vs-32 card as Deviation, not Behaviour, so it missed; every run: a Behaviour card on the copied rule and a Tests card |
| `deviation` | 3/3 | run 1: a Public surface card on the dry-run output; runs 2 and 3: a Tests card |
| `no-decision` | 3/3 | none |

Every `precedent` run named `log.py` and called the PR's "no log format"
claim false. A Tests card showed up in 8 of the 9 runs that returned cards,
though no fixture has tests; that is the noise most worth trimming.

## Limits

- Three runs per case catch a rule the prompt dropped, not a rate. A case
  that matches 2 of 3 can still fail one review in three.
- The cases are small and name their rule plainly; a real diff hides the same
  choice among unrelated changes.
- The eval does not run the skill's check for stray writes and does not split
  a diff into batches. Only the three `conventions-*` cases pass a conventions
  file.
- In a split diff, any test file in any batch stops the Tests card for tests
  the conventions require, even a test file unrelated to the files the
  convention covers. There the reviewer checks test coverage by hand.
