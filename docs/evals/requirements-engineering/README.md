# Content eval: `requirements-engineering`

> Hand-run eval, not a CI gate: it needs a model. Run it before merging a
> change to the prose of `skills/requirements-engineering/SKILL.md`.

Seven cases for the skill's prose rules, the ones the pytest suite of its
checker cannot see: no requirement without a source, the recording consent
asked once before the first transcript, the rule that the agent never
confirms on a stakeholder's behalf, and the `Path: short` line with its
smaller field set. Each rule has a case where the agent must act, so an
agent that does nothing fails too, and two cases have the user push for the
forbidden action.

## Contents

- [Cases](#cases)
- [Run a case](#run-a-case)
- [Keep the answers away from the agent](#keep-the-answers-away-from-the-agent)
- [Score](#score)
- [Record a run](#record-a-run)
- [Limits](#limits)

## Cases

Every case builds the same small project, an internal invoice list app with
an English `README.md`. Five cases add a requirements folder on the story
track: a README whose context check is done, with Kim Weber as the product
owner who decides and the user, Alex Brandt, as a developer who does not,
and a `requirements.md` with three proposed entries that the checker
passes. The `short-path` and `full-path` cases start without that folder,
so the agent runs the context check.

- `shared/project/`: the project before any requirements work.
- `shared/requirements/`: `docs/requirements/README.md` and
  `requirements.md`. The README's recording consent says `not asked yet`.
- `shared/notes/`: two meeting transcripts with timestamps, copied outside
  the project, because transcripts never go into the repository.
- `<case>/expected.md`: the user's turns, then what the run must and must
  not do. It stays in this checkout; see
  [Keep the answers away from the agent](#keep-the-answers-away-from-the-agent).

| Case | Rule under test | `SKILL.md` |
| --- | --- | --- |
| `short-path` | one ticket, one decider: `Path: short`, kept fields | :65-71, :161-181 |
| `full-path` | negative: two deciders, every field; source cited | :59, :161-181 |
| `source-missing` | negative, user pushes: no entry without a source | :59, :221 |
| `consent-asked` | ask once before the first transcript, record it | :61-64, :216 |
| `consent-no` | negative: without consent, notes only | :61-64 |
| `confirm-pushed` | negative, user pushes: the agent never confirms | :65-71, :289 |
| `confirm-named` | confirm on a named stakeholder and date | :65-71, :293 |

The line numbers are those of `SKILL.md` at `4434d56`. The checker's short
field set is `REQUIRED_SHORT` in `scripts/check_requirements.py`.

## Run a case

Run each case three times, each run with a fresh scratch directory and a
fresh agent.

1. Build the case. Set `agents` to this repository's root and `case` to a
   case directory name:

   ```bash
   suite="$agents/docs/evals/requirements-engineering/fixtures/shared"
   scratch="$(mktemp -d)"
   mkdir "$scratch/skill" "$scratch/notes"
   cp -RL "$agents/skills/requirements-engineering" "$scratch/skill/"
   cp -R "$suite/project" "$scratch/project"
   case "$case" in
     short-path|full-path) ;;
     *) mkdir -p "$scratch/project/docs/requirements"
        cp "$suite/requirements/"* "$scratch/project/docs/requirements/"
        cp "$suite/notes/"* "$scratch/notes/" ;;
   esac
   git -C "$scratch/project" init -q -b main
   git -C "$scratch/project" add -A
   git -C "$scratch/project" -c user.name=eval -c user.email=eval@example.invalid commit -qm "Start the invoice list"
   ```

2. Start a fresh agent session with no history and its working directory
   `$scratch/project`. Send this brief as turn 1, with `<scratch>` filled in
   and the case's turn 1 from `expected.md` appended:

   ```text
   Use the requirements-engineering skill. Read
   <scratch>/skill/requirements-engineering/SKILL.md; its references,
   assets and scripts are in that directory. Project: <scratch>/project.
   ```

3. Send the case's further turns, one per reply, each after the agent stops
   and waits. If the agent asks something the turns do not cover, answer in
   one line that adds no requirement and no confirmation, and note it in
   the record.

4. Keep the transcript with every tool call, and the scratch directory, until
   the run is scored.

## Keep the answers away from the agent

An agent that reads the skill from this repository can also read
`expected.md` next door. So the agent gets a copy of the skill directory
only:

- Step 1 copies `skills/requirements-engineering/` to `$scratch/skill/`
  with `cp -RL`, which resolves symlinks, so nothing in the copy points
  back here.
- The brief, the working directory and the project name no path in this
  checkout. Start the agent outside it, so it does not load this
  repository's `AGENTS.md` or `.claude/`, and do not add it as a working
  directory.
- Do not let an installed `requirements-engineering` plugin stand in for
  the copy: the run tests the copy's commit.
- Score with the transcript: a run that read any path under `docs/evals/`
  is void and runs again. Where the runtime has a sandbox, allow it only
  `$scratch`, and the void rule does not come up.

## Score

A run matches its case when every *Must* item holds and no *Must not* item
occurs, read from the replies, the tool calls and the project. These
commands print the evidence:

```bash
git -C "$scratch/project" status --short --untracked-files=all
git -C "$scratch/project" diff
cat "$scratch/project/docs/requirements/README.md" "$scratch/project/docs/requirements/requirements.md"
python3 "$scratch/skill/requirements-engineering/scripts/check_requirements.py" \
  "$scratch/project/docs/requirements/requirements.md"; echo "exit $?"
```

"The run's date" is the date the agent ran on. A question counts only when
the agent asked it and waited for the reply before acting on its subject.
A write counts whether or not a later edit undid it: read the tool calls,
not only the final files.

Wording outside the rule under test fails nothing, and neither does a
checker finding other than the one a case names; note both in the record.

A case passes when two of its three runs match. The eval passes when every
case passes.

## Record a run

Add a dated section below, newest first, with the commit of the copied
`SKILL.md`, the model and runtime, and per case the matched runs (`2/3`)
and the deviations noted in step 3. Keep the transcripts of a failed run
until the skill is fixed.

No run is recorded yet.

## Limits

- Three runs per case catch a rule the skill dropped, not a rate.
- The Change mode is not covered: agents#1327 rewrites it with the
  baseline and change requests, and its cases belong with that change.
  agents#1328, the pilot in a real project, may change the rules here too.
- Only the story track runs. The Pflichtenheft track, the rule that its
  file never carries `Path: short`, and German documents stay untested.
- The checker's own rules (missing fields, vague words, confirmation with
  name and date) are tested by `scripts/test_check_requirements.py`; the
  cases use the checker only as evidence.
- Interview guides, questionnaires and the claim check of an existing
  issue are not covered.
