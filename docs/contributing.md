# Contributing

This page is the end-to-end checklist for changing this repository. The rules
behind each step are in [`skill-conventions.md`](skill-conventions.md); this
page only puts them in order. Vocabulary lives in
[`GLOSSARY.md`](../GLOSSARY.md), and the records of why the repo is shaped this
way are in the [ADR index](adr/README.md).

## Contents

- [Add a skill](#add-a-skill)
- [Change an instruction or plugin](#change-an-instruction-or-plugin)
- [Regenerate generated files](#regenerate-generated-files)
- [Run checks](#run-checks)
- [Open the pull request](#open-the-pull-request)

## Add a skill

1. **Create the skill directory and its frontmatter.** `name` must match the
   directory, `category` must be one of the six values in `CATEGORIES`
   (`scripts/catalogue.py`; `scripts/quick_validate.py` mirrors the list), and
   `description` must fit the budget described in
   [`skill-conventions.md`](skill-conventions.md). The other frontmatter
   fields (`activation`, `when_to_use`, `environments`, `targets`,
   `metadata.version`, `argument-hint`, `compatibility`) are documented there
   too.

   ```bash
   mkdir skills/<name>
   $EDITOR skills/<name>/SKILL.md
   ```

2. **Add eval prompts for an auto or router skill.** `skills/<name>/evals.json`
   needs at least three `should_trigger` prompts and one `should_not_trigger`
   prompt, plus an optional `expected_behavior`. Command skills are exempt and
   may skip the file; one that ships it gets the same shape check.

3. **Mark a command skill in every runtime.** Set `activation: command` and
   `disable-model-invocation: true`, add the opencode metadata, and commit the
   Codex sidecar:

   ```yaml
   activation: command
   disable-model-invocation: true
   metadata:
     opencode/slash: "true"
     opencode/autoinvoke: "false"
   ```

   ```yaml
   # skills/<name>/agents/openai.yaml
   policy:
     allow_implicit_invocation: false
   ```

   Add `argument-hint` when the command takes an argument, and add its
   `/<category>:<name>` line to the list in
   [`usage.md`](usage.md#command-skills); `scripts/check_docs.py` checks it.

4. **Link a new top-level skill into its plugin.** For a skill that is not a
   router member, create the relative symlink:

   ```bash
   ln -s ../../../skills/<name> plugins/<category>/skills/<name>
   ```

   Skip this when `targets:` excludes `claude`: the plugins are the Claude
   distribution, and `scripts/check_plugins.py` knows that rule.

5. **Do not link a router member.** A member stays a normal directory under
   `skills/` and carries the router's `category`. Membership is selected by
   `category` plus `activation: auto`: every auto skill in that category is
   nested, while command skills in the same category stay top-level.
   `scripts/build_routers.py` creates `skills/<router>/members/<name>` and the
   generated member table, so do not create either by hand, and do not add a
   plugin symlink for the member.

6. **Register a new router or category everywhere.** Create the router skill
   named after the category with `activation: router` and the
   `<!-- BEGIN generated:members -->` / `<!-- END generated:members -->`
   markers that `build_routers.py` fills; add the category to `CATEGORIES` in
   `scripts/catalogue.py`, the mirrored list in `scripts/quick_validate.py`,
   and the `CATEGORIES` string in `install.sh`; then add
   `plugins/<category>/.claude-plugin/plugin.json`, its `skills/` directory,
   and the marketplace entry.

7. **Add the catalogue row.** Append the skill to the table in `README.md`
   (`## Skill catalogue`) under the section matching its `category`. With a
   new category, add the section first. Router skills get no row; their
   members do. CI enforces this with `scripts/check_docs.py`.

8. **Update plugin descriptions when the scope changed.** The description in
   `plugins/<category>/.claude-plugin/plugin.json` and the matching entry in
   `.claude-plugin/marketplace.json` are separate hand-written copies. Keep
   them identical. No check compares the prose.

9. **Regenerate the generated files.** Run the three generators in the order in
   [Regenerate generated files](#regenerate-generated-files).

10. **Check and stage.** Run the skill-related subset, then stage the generated
    files as well as the source:

    ```bash
    scripts/check_all.sh --only manifest,routers,descriptions,frontmatter,docs,plugins,evals,project-claude,skill-refs,skill-paths,table-width
    git status
    ```

## Change an instruction or plugin

- **Instruction fragments** live in `instructions/`, named `NN-slug.md` and
  ordered by the numeric prefix. The 70 and 85 payloads live in
  `instructions/on-demand/`; 80's payload lives in
  `skills/llm-application-engineering/references/agent-pipelines.md`. Edit the
  source the pointer names, regenerate the `.claude/` mirror, then run
  `scripts/check_all.sh --only instructions,project-claude`. The on-demand
  payloads are not validated by `check_instructions.py`, so keep the pointer and
  the payload consistent by hand.
- **Plugins** are one directory per category plus the two hook-only plugins.
  The manifest is `.claude-plugin/marketplace.json`; each plugin has
  `.claude-plugin/plugin.json`, its `skills/` symlinks and optional `agents/`.
  `merge-guard` and `secret-guard` ship only `hooks/hooks.json` and must carry
  no skills or agents. After a change, run
  `scripts/check_all.sh --only plugins,project-claude`.
- **Plugin subagents** need YAML frontmatter with `name` matching the filename
  stem and a `description`. `install.sh` renders them into the Codex and
  opencode agent directories, and `build_project_claude.py` mirrors them into
  `.claude/agents/`. `scripts/check_plugins.py` pins the tool list of each
  read-only agent in `READ_ONLY_AGENTS` (`review-decisions-classifier`: Read,
  Grep, Glob and Bash, with no Write tool and no forge tool; it writes its
  one answer file through a Bash heredoc). Before merging a change to the
  `review-decisions-classifier` prompt, run its hand-run eval in
  [`evals/review-decisions-classifier/`](evals/review-decisions-classifier/README.md);
  before a change to `skills/review-decisions/SKILL.md`, run the content eval
  in [`evals/review-decisions/`](evals/review-decisions/README.md).

## Regenerate generated files

Run these from the repo root, in this order:

```bash
python3 scripts/build_manifest.py
python3 scripts/build_routers.py
python3 scripts/build_project_claude.py
```

`build_manifest.py` writes `skills.json`; `build_routers.py` writes the router
member symlinks and member tables; `build_project_claude.py` writes the
`.claude/` mirror. The prek commit hooks `build-manifest`, `build-routers` and
`build-project-claude` run them on a commit that touches a `SKILL.md`, an
instruction fragment or a plugin subagent. On drift a hook rewrites the files
and fails the commit; stage them and commit again. A deletion does not trigger
them, so regenerate by hand after removing a skill. Each generator has a
`--check` form, which is what CI runs.

## Run checks

Install the pinned check tools once, then run the whole list before opening a
pull request. `ci.yml` calls the same script, so this is CI's whole list:

```bash
pip install -r scripts/check_all.requirements.txt  # pinned prek, pytest, pyyaml, zizmor, ruff, habit-hooks, uv
scripts/check_all.sh          # one PASS/FAIL/MISSING line per check
scripts/check_all.sh --list   # the checks and the tools each needs
scripts/check_all.sh --only docs,doc-links,doc-urls,plugins  # the fast loop for a docs or plugin change
```

`--only` and `--skip` omit the other checks entirely; they are not reported as
skipped. The PR-only gates, such as `pr-issue-links` and `maintenance-gate`, run as
separate workflows, not checks inside `check_all.sh`.

A check whose tool is not installed is reported as `MISSING` and the script
exits 3, so a skipped gate never reads as green. Its last lines name the
missing tools and the command that installs each, because `git push` shows a
failed pre-push hook only as `failed to push some refs`. The checks need Python 3.11 or
later (CI uses 3.12). With `PYTHON` unset, `check_all.sh` takes the first 3.11+
of `python3`, `python3.14`, `python3.13`, `python3.12`, `python3.11` on `PATH`,
then the one `uv python find '>=3.11'` reports, so a host whose `python3` is
older (RHEL 9: 3.9, with `python3.12` as a package) needs no setting; install the
pinned tools with that interpreter's pip (`python3.12 -m pip install -r ...`,
the command its `MISSING` lines print). A set `PYTHON` always wins, and with
no 3.11+ found the run stops with exit 4 and a line that says so. That
interpreter alone is enough: `check_all.sh` puts a
temporary `python3` shim for it first on `PATH`, so the bare `python3` a
test starts is the same interpreter, and its scripts directory last, so the
zizmor and prek its pip installed are found. The mermaid check also needs Node.js
(`npx`). The bats check runs the shell script tests in `test/` with the bats-core, bats-support and
bats-assert submodules pinned under `test/bats/`; fetch them once per clone and
per worktree (`git worktree add` does not) with `git submodule update --init`
(installing the catalogue does not need them).

`build_manifest.py --check` runs first for a reason: the catalogue and plugin
checks read `skills.json`, so a stale manifest makes them answer from stale
metadata.

### Commit and push hooks

The hooks in `.pre-commit-config.yaml` are run by
[prek](https://github.com/j178/prek); they pin ruff, ty, shellcheck, shfmt and
the secret scanner. The shellcheck and shfmt hooks install under Python 3.12,
and the secret scanner builds with the Go on `PATH` (prek downloads a
toolchain only when none is found). Run `prek install` once and they fire on
every commit; `check_all.sh` runs them too, so a skipped hook fails the build
rather than landing on `main`. A clone runs only the hook types that
`default_install_hook_types` listed when `prek install` last ran, so run it
again after a pull adds one.

Besides the [regeneration hooks](#regenerate-generated-files), the install
adds:

- `conventional-commit-msg`: a commit-msg hook (`scripts/check_commit_msg.py`)
  that rejects subjects outside Conventional Commits.
- `new-smells`: runs `scripts/check_all.sh --only new-smells` when a commit
  stages a Python file, `.habit-hooks/accepted-findings.json`, `ruff.toml` or
  `instructions/30-python.md` (whose baseline block sets the smell
  thresholds), so a new design smell fails at the commit that adds it, with the same
  message as the check runner. In a checkout without the default branch the
  runner prints its `SKIP new-smells` line and the hook passes.
  `test/precommit_new_smells_hook.bats` pins its entry and `files:` filter.
- `check-file-tokens`: blocks a commit that stages a text file over 5000
  tokens (bytes / 4, so over 20000 bytes) and prints how to split it along
  its seams; mark a generated file `linguist-generated` in `.gitattributes`
  instead.
- Two pre-push hooks: `check-all-pre-push` runs
  `scripts/check_all.sh --skip prek,mermaid,bats`, and `bats-pre-push` runs
  `scripts/check_all.sh --only bats`. The bats hook runs only when a pushed
  file is one the suites read (its `files:` filter, pinned by
  `test/precommit_bats_filter.bats`). CI runs the full suite on every push.

`new-smells` and the pre-push hooks find their interpreter as above, or stop
with exit 4. Both pre-push hooks pass `--skip-passed`: they skip their checks when
`check_all.sh` just passed them on the tree being pushed, as recorded in its
pass stamp. `scripts/check_all.sh --help` states when a run writes the stamp
and when the skip applies. CI never passes the flag.

## Open the pull request

Commit subjects follow Conventional Commits; the `commit-msg` hook runs
`scripts/check_commit_msg.py`. Keep a refactor in its own commit, and include
tests with the change they cover.

Structure the PR body as *Summary*, *Evidence* and *Merge Danger*, the
template of the [`pr` skill](../.claude/skills/pr/SKILL.md);
`.github/pull_request_template.md` prefills those headings.

The PR body names its issue with `Closes #n`. When there is no issue, write
`No issue: <reason>`; the `issue-links` check accepts only a line that
starts with `No issue:` (outside code blocks); the phrase inside a sentence,
list item or bold text does not count. A "no issue" body must not contain a closing keyword
(close, fix, resolve and their inflected forms) before an issue reference
anywhere in its prose, quoted lines included: GitHub would close that issue on
merge, so the check fails. Mention a related issue as `Refs #n` or `(#n)`. A slice that leaves its issue
open writes `Part of #n` (or `Part of owner/repo#n`) instead of `No issue:`: the
check accepts it when the reference resolves to an issue, and GitHub does not
close that issue on merge. A cross-repository issue must be readable with the
check's token. Open the PR ready for review: only the human merges. The one exception is the
CI bot's auto-merge of gated low-risk PRs: docs, or a small edit to an
unprotected skill ([ADR-0011](adr/0011-pr-review-merge-exception.md),
[ADR-0025](adr/0025-small-skill-edits-low-risk.md)); an agent never merges.
