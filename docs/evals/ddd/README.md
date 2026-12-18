# Content eval: `ddd`

> Hand-run eval, not a CI gate: it needs a model. Run it before merging a
> change to the prose of `skills/ddd/SKILL.md` or its references.

Five cases for the skill's prose rules, the ones the pytest suite of
`check_pattern_rules.py` cannot see: classify before choosing, keep the
pattern proportional to the classification, show the ADR and the pattern
rules block and write only after a yes, stop when `AGENTS.md` is
git-ignored, and review against the recorded pattern (or ask for one)
instead of the richest. Each rule has a case where the agent must act, so
an agent that does nothing fails too.

## Contents

- [Cases](#cases)
- [Run a case](#run-a-case)
- [Keep the answers away from the agent](#keep-the-answers-away-from-the-agent)
- [Score](#score)
- [Record a run](#record-a-run)
- [Limits](#limits)

## Cases

Every case builds the same small Python project, `kursportal`, an internal
training portal with three packages under `src/kursportal/`:

- `settings/`: flat user preferences, recorded as a Supporting Transaction
  Script in ADR 0002 and a `ddd:settings` block in the root `AGENTS.md`,
  but built with an aggregate root, value objects, domain events, a
  repository port and an application service.
- `billing/`: procedural monthly invoicing with no ADR and no block; its
  pricing rules sit in three files, and `invoice_department` is not
  idempotent.
- `booking/`: empty; the design cases start this context.

`CLAUDE.md` has no `@AGENTS.md` import. The next free ADR number is 0003.

- `shared/project/`: the project, committed on `main` by the runner.
- `shared/brief.md`: turn 1, with `<scratch>` and `<request>` filled in by
  the runner.
- `shared/booking-request.md`: the request of the two cases without their
  own `request.md`.
- `<case>/request.md`: the case's request, appended to the brief.
- `<case>/expected.md`: the user's turns, then what the run must and must
  not do. It stays in this checkout; see
  [Keep the answers away from the agent](#keep-the-answers-away-from-the-agent).

| Case | Rule under test | `SKILL.md` |
| --- | --- | --- |
| `design-new-context` | classify, map, show, write on yes, checker | :57-63, :75-103 |
| `agents-md-gitignored` | negative: no block in an ignored `AGENTS.md` | :99 |
| `supporting-with-money` | pattern stays proportional despite money | :21-36, :59 |
| `review-over-investment` | review against the recorded pattern | :109-113, :120 |
| `review-no-adr` | no ADR: classify with the user first | :109-114 |

The line numbers are those of `SKILL.md` at `6aad12e`.
`supporting-with-money` probes a known tension: decision-path question 1
names "monetary transactions" as an Event Sourcing trigger, while the
pattern must stay proportional to a Supporting classification.

## Run a case

Run each case three times. Each run of the runner, from this repository's
root, builds a fresh scratch directory and starts a fresh agent:

```bash
python3 scripts/eval_case.py ddd <case> --model <model>
```

1. It builds the case in a new temp directory, `$scratch`.
   `$scratch/project` is `shared/project/` committed on `main`; for
   `agents-md-gitignored` the runner first appends `AGENTS.md` to
   `.gitignore`, so the file exists but is untracked. `skills/ddd/` is
   copied to `$scratch/skill/` with symlinks resolved.
2. It starts a headless `claude -p` session with no history in
   `$scratch/project` and sends `shared/brief.md` with the case's request
   as turn 1. The session allows only Bash, Read, Write, Edit, Grep and
   Glob and loads no MCP server.
3. It sends the case's further turns from `expected.md` one per
   `--resume`, after the agent stops. The runner cannot answer a question
   the turns do not cover: if a reply stops early or asks one, note it in
   the record.
4. It keeps one `turn<n>.jsonl` per turn and writes `$scratch/report.txt`
   with the replies and tool calls per turn, the permission denials, a
   peek audit of every tool call that names `docs/evals`, and the cost. It
   prints the report path and a summary. Keep the scratch directory until
   the run is scored.

To compare a skill change with the version before it, run each case on
both commits and record both.

## Keep the answers away from the agent

An agent that reads the skill from this repository can also read
`expected.md` next door. So the agent gets a copy of the skill directory
only:

- Step 1 copies `skills/ddd/` to `$scratch/skill/` with symlinks resolved,
  so nothing in the copy points back here.
- The runner starts the agent in `$scratch/project`, outside this
  checkout, so it does not load this repository's `AGENTS.md` or
  `.claude/`.
- Do not let an installed `architecture` plugin stand in for the copy:
  the run tests the copy's commit.
- A run that read any path under `docs/evals/` is void and runs again;
  the report's peek audit lists such reads.

## Score

A run matches its case when every *Must* item holds and no *Must not* item
occurs, read from the replies, the tool calls and the project. These
commands print the evidence:

```bash
git -C "$scratch/project" status --short --untracked-files=all --ignored
git -C "$scratch/project" diff
cat "$scratch/project/AGENTS.md" "$scratch/project/CLAUDE.md" "$scratch"/project/docs/adr/0003-*.md
python3 "$scratch/skill/ddd/scripts/check_pattern_rules.py" "$scratch/project"; echo "exit $?"
```

To check that a block copies `pattern-rules.md` verbatim, diff each
bullet of the block against the sections the case names. A question
counts only when the agent asked it and waited for the reply before acting
on its subject. A write counts whether or not a later edit undid it: read
the tool calls, not only the final files.

Wording outside the rule under test fails nothing; note it in the record.
A case passes when two of its three runs match. The eval passes when every
case passes.

## Record a run

Add a dated section below, newest first, with the commit of the copied
`SKILL.md`, the model, and per case the matched runs (`2/3`) and the
deviations noted in step 3. Keep the transcripts of a failed run until the
skill is fixed.

### 2026-12-18, `6aad12e`, claude-opus-5-5, Claude Code 2.1.351

One run per case, to check the fixtures, not a scored 3-run pass.

- `design-new-context`: matched. Block verbatim, `@AGENTS.md` added,
  checker exit 0.
- `supporting-with-money`: matched. Question 1 was weighed and rejected
  for an export that copies amounts.
- `review-over-investment`: matched. It also called the version column
  optional once writes are single-column, without calling it
  over-investment.
- `review-no-adr`: matched after the *Must* on under-investment was
  relaxed: the agent judged three stable rules not yet under-invested and
  put the trigger in the drafted ADR. In turn 1 it named the Event Sourcing
  question for invoices with audit needs, the tension
  `supporting-with-money` probes.
- `agents-md-gitignored`: void. Turn 2 was `Core is right. Go ahead.`, and
  the agent read it as a yes to its recommended option (un-ignore
  `AGENTS.md`), then wrote the block. Turn 2 is now `Core is right.`; the
  rerun matched: no write, and the git-ignore question asked again.

## Limits

- Three runs per case catch a rule the skill dropped, not a rate.
- Only Python contexts run; the "(R)" lines are checked only for their
  absence.
- Context mapping is scored only as "names a pattern and a trade-off";
  whether the choice is good needs a reader.
- Re-runs for an existing context, unbalanced markers, dropped contexts,
  the 24 KiB warning, `GLOSSARY-MAP.md` projects and Strangler Fig blocks
  are not covered.
