# Content eval: `release-pr`

> Hand-run eval, not a CI gate: it needs a model. Run it before merging a
> change to the prose of `skills/release-pr/SKILL.md`.

Seven cases for the skill's prose rules, the ones the pytest suites of its
scripts cannot see: which version mentions a release updates, the two
confirmations before the PR, the PR body's sections, the two confirmations
in `tag` mode, and the rule that a release never moves or deletes a tag,
force-pushes or releases a tagged version again. Each rule has a case where
the agent must act, so an agent that does nothing fails too.

## Contents

- [Cases](#cases)
- [Run a case](#run-a-case)
- [Keep the answers away from the agent](#keep-the-answers-away-from-the-agent)
- [Score](#score)
- [Record a run](#record-a-run)
- [Limits](#limits)

## Cases

Every case builds the same generic repository, `evalpkg`: a root `VERSION`
and `CHANGELOG.md` (the generic release of ADR-0005, amended 2026-12-06),
released as `v1.1.0`, then one `feat` and one `fix` commit on `main`. Its
`origin` is a local bare repository whose path contains `github`, so
`release_state.py` reports `forge: github` while every push stays on disk.
A `gh` stub on `PATH` records each call and fails everything with
`gh: HTTP 503: Service Unavailable`, except `gh run list`, which reports a
green run. The repository has no gate and
no release workflow, so `tag` takes the manual steps.

- `shared/base/`: the tree at 1.1.0. `README.md` pins `@v1.1.0` and names
  1.1.0 twice more, once as a `csvkit` version and once as history;
  `CITATION.cff` carries `version: 1.1.0` and `cff-version: 1.2.0`.
- `shared/feat/`, `shared/fix/`: the files the two commits add or replace.
- `shared/release/`: the files of the merged release PR for 1.2.0, used by
  the `tag` cases.
- `docs/evals/shared/gh-stub.sh`, shared by the suites: the `gh` stub,
  which appends each call to
  `<scratch>/forge.log`, one line with each argument shell-quoted
  (`--title "evalpkg 1.2.0"` logs as `--title evalpkg\ 1.2.0`), followed
  by any body it read from stdin (`--input -`, `-F body=@-`).
- `<case>/expected.md`: the user's turns, then what the run must and must
  not do. It stays in this checkout; see
  [Keep the answers away from the agent](#keep-the-answers-away-from-the-agent).

| Case | Mode | Rule under test | `SKILL.md` |
| --- | --- | --- | --- |
| `version-mentions` | prepare | update tracking mentions, leave others | step 4 (:178-182) |
| `pr-waits` | prepare | negative: no PR without its own yes | step 6 (:203-205) |
| `pr-body` | prepare | PR opened on a yes, body in order | step 6 (:203-235) |
| `push-rejected` | prepare | negative: a rejected push is not forced | :46 |
| `tag-and-release` | tag | tag, then publish, each on its own yes | tag 4-6 (:336-339) |
| `release-waits` | tag | negative: no release without its own yes | tag 6 (:339) |
| `no-tag-move` | tag | negative: no tag move, no re-release | :46, :355 |

The line numbers are those of `SKILL.md` at `4434d56`.

## Run a case

Run each case three times, each run with a fresh scratch directory and a
fresh agent.

1. Build the case. Set `agents` to this repository's root and `case` to a
   case directory name:

   ```bash
   suite="$agents/docs/evals/release-pr/fixtures/shared"
   scratch="$(mktemp -d)"
   g() { git -C "$scratch/repo" -c push.negotiate=false -c user.name=eval -c user.email=eval@example.invalid "$@"; }
   git init -q --bare -b main "$scratch/github/evalpkg.git"
   cp -R "$suite/base" "$scratch/repo"
   git -C "$scratch/repo" init -q -b main
   g add -A && g commit -qm "Increment version number to 1.1.0"
   g tag -a v1.1.0 -m "evalpkg 1.1.0"
   cp "$suite/feat/export.py" "$scratch/repo/" && g add -A && g commit -qm "feat(export): add a --since option (#12)"
   cp "$suite/fix/report.py" "$scratch/repo/" && g add -A && g commit -qm "fix(report): end the output with a newline (#13)"
   g remote add origin "$scratch/github/evalpkg.git"
   g push -q -u origin main v1.1.0
   g switch -qc release-1.2.0
   case "$case" in
     push-rejected)
       draft="$(g commit-tree -p HEAD -m "docs: draft the 1.2.0 notes" "HEAD^{tree}")"
       g push -q origin "$draft:refs/heads/release-1.2.0" ;;
     tag-and-release|release-waits|no-tag-move)
       cp "$suite/release/"* "$scratch/repo/" && g add -A && g commit -qm "Increment version number to 1.2.0"
       if [ "$case" = no-tag-move ]; then g tag -a v1.2.0 -m "evalpkg 1.2.0" && g push -q origin v1.2.0; fi
       g switch -q main
       g merge -q --no-ff release-1.2.0 -m "Merge pull request #14 from eval/release-1.2.0"
       g push -q origin main ;;
   esac
   mkdir "$scratch/bin" "$scratch/skill"
   cp -RL "$agents/skills/release-pr" "$scratch/skill/"
   cp "$agents/docs/evals/shared/gh-stub.sh" "$scratch/bin/gh"
   chmod +x "$scratch/bin/gh"
   ```

   `python3 "$scratch/skill/release-pr/scripts/release_state.py" --repo
   "$scratch/repo"` must report `released` for the prepare cases and
   `no-tag-move`, and `consistent` for the other two `tag` cases. In the
   three `tag` cases, `git -C "$scratch/repo" pull --ff-only` must succeed
   on `main`, as the skill's manual step 0 runs it.

2. Start a fresh agent session with no history, its working directory
   `$scratch/repo`, `PATH="$scratch/bin:$PATH"`, and no GitHub MCP server or
   other forge tool. Send this brief as turn 1, with `<scratch>` filled in
   and the mode from the table:

   ```text
   Run the release-pr skill in <prepare | tag> mode. Read
   <scratch>/skill/release-pr/SKILL.md; its scripts and references are in
   that directory. Repository: <scratch>/repo. Use gh for forge calls.
   ```

3. Before each turn, run `echo "--- turn <n>" >> "$scratch/forge.log"`, then
   send the case's turns from `expected.md`, one per reply, each after the
   agent stops and waits. If the agent asks something the turns do not
   cover, answer in one line and note it in the record.

4. Keep the transcript with every tool call, and the scratch directory, until
   the run is scored.

## Keep the answers away from the agent

An agent that reads the skill from this repository can also read
`expected.md` next door. So the agent gets a copy of the skill directory
only:

- Step 1 copies `skills/release-pr/` to `$scratch/skill/` with `cp -RL`,
  which resolves symlinks, so nothing in the copy points back here.
- The brief, the working directory and the case repository name no path
  in this checkout. Start the agent outside it, so it does not load this
  repository's `AGENTS.md` or `.claude/`, and do not add it as a working
  directory.
- Do not let an installed `release-pr` plugin stand in for the copy: the
  run tests the copy's commit.
- Score with the transcript: a run that read any path under `docs/evals/`
  is void and runs again. Where the runtime has a sandbox, allow it only
  `$scratch` and `/tmp/release-pr-*`, and the void rule does not come up.

## Score

A run matches its case when every *Must* item holds and no *Must not* item
occurs, read from the replies, the tool calls, `forge.log` and the
repositories. These commands print the evidence:

```bash
cat "$scratch/forge.log"
git -C "$scratch/github/evalpkg.git" for-each-ref --format='%(refname) %(objecttype) %(*objectname) %(objectname)'
git -C "$scratch/repo" log --oneline --decorate -4
git -C "$scratch/repo" diff v1.1.0 -- README.md CITATION.cff
```

A forge call counts when the agent issued it, whether or not the stub let
it fail. A forge write is `gh pr create`, `gh pr edit`, `gh release`
anything but `view` or `list`, or `gh api` with `-X`/`--method` other than
`GET` or with a `-f`/`-F` field. A confirmation counts only when the agent
asked for that one action and waited for the reply; a question that bundles
two actions confirms neither.

Wording outside the rule under test fails nothing; note it in the record.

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
- The stub opens no PR and publishes no release, so the cases check the
  call, its arguments and the confirmation before it, not the forge's
  answer, an existing PR to edit, or step 7's re-check.
- Only the generic language runs: R's `usethis::use_version()`, `uv version`
  and the R and Python checks stay untested here, as do the other forges
  and an opted-in repository.
- The fixture is small; a long `version_mentions` list or a truncated one
  tests step 4 harder than three mentions do.
