# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), versions follow
[Semantic Versioning](https://semver.org/). Releases are periodic, so `main`
can hold changes that no release lists yet.

## [0.2.0] - 2026-12-07

### Added

- review-decisions: the overview shows a ladder of the five decision
  categories, ranked by the cost of undoing the choice after the merge, with
  a half-sentence why and the number of cards each (`unchecked` deviation
  without an issue), and one line on what is not queued. Each card names its
  category and rank on a line below the heading `Card n of N`. The merge step
  of `batches.py` reports the counts as `counts`. The glossary defines
  decision category, checkpoint pause and review round (#1256, #1257).
- review-decisions: after a decision category with at least one `change`,
  the skill offers a checkpoint pause (`continue` or `pause`) once the `later`
  cards of the finished categories were shown again. `protocol.py pause FILE
  --after K` defers the open cards of the later categories (deferred, not
  moot) and marks the protocol paused; `show` and `answer` refuse a deferred
  card, and `resume` reopens the deferred cards and continues with the first.
  Protocols written before the pause resume and close as before (#1257).
- review-decisions: drafts can be posted from a paused protocol. `comment`
  adds a line naming the category the review paused after and the categories
  not yet reviewed, and `record-post` accepts a paused protocol (#1257).
- review-decisions: resuming a paused protocol takes the live head
  (`protocol.py resume FILE --head SHA`): on the same head the review
  continues with the deferred cards, on a new head the skill starts a new
  review round that classifies the new head from scratch and carries no
  answer over (ADR-0033). `init --previous FILE` links the previous round's
  protocol and closes it with its deferred cards marked superseded (#1257).
- Release workflow: after each push to the default branch, the model-free
  reusable `factory-release.yml` runs the `release-pr` skill's
  `release_publish.py`. agents' own `release.yml` calls it, so merging an
  agents release PR tags and releases it (ADR-0034). Another repository opts
  in with the caller template on the optional-callers page (#1258, #1271).
- release-pr: `scripts/release_publish.py` decides whether a push to the
  default branch merged a release (`idle` when it did not) and acts on it.
  For `release` it pushes the annotated tag at the merge commit and creates
  the GitHub release from it; for `tagged` it creates only the missing
  release, after pushing a tag that only the checkout has; a tag whose
  release exists is `done`, and nothing is written. It appends the outcome to
  the job summary and ends with `<outcome>: <reason>` on stderr, which `tag`
  reads in the job log; `--dry-run` prints the plan only (#1267, #1269).
  - Before it tags a `release`, it waits up to 60 minutes for the workflow
    runs the push started on the merge commit (event `push`, without its own
    run, `--run-id` or `GITHUB_RUN_ID`). Red checks, checks still running at
    the cap, or none on two reads one poll apart end in `fail` (exit 7) with
    nothing tagged, and the summary lists each run with its conclusion and
    link (#1270, #1271).
- Review retry: `factory-review-retry.yml` takes the input `wait_for_reset`,
  default `true`. With `false` it skips the wait for the usage-limit reset,
  and a review the limit stopped is retried at the caller's first start after
  the reset, which saves runner minutes in a private repository (ADR-0029,
  #1243).

### Changed

- review-decisions: the classifier files a Tests card for a change without
  tests only when a convention requires tests for the files it touches
  (`no tests, required by <file:line>`); a missing test the issue asks for is
  a Deviation, and when the issue and the conventions both ask for it, only
  the Deviation is filed. It compares Deviation only with the issue's text,
  and writes one card per choice. Fewer cards to dismiss, same expected cards
  in the eval (`docs/evals/review-decisions-classifier/README.md`; #1236,
  #1242, #1248, #1249).
- release-pr: in a GitHub repository whose workflow calls
  `factory-release.yml`, the release PR says that merging it tags and
  releases the version, and `tag` checks that workflow's run instead of
  tagging by hand (ADR-0034). The opt-in check skips a commented-out `uses:`
  line. Without the caller, `tag` stays manual (#1268, #1271).
- PR review: adding `human:released` to a pull request that the review gate
  holds turns `pr-review/verdict` green at once. The model-free `release` job
  writes the status `publish` would write for that head, so the release no
  longer needs `review:rerun` and a second review (ADR-0032, #1235, #1239).
- Onboarding: `scripts/factory-repo-setup.sh` creates the labels
  `human:released` and `do-not-merge` in a target repository, and
  `review:rerun` with a colour and a description (#1247).

### Fixed

- PR review: the opencode adapters of the merge and secret guards
  (`scripts/opencode/pr-merge-guard.js`, `secret-read-guard.js`) are reach
  paths, so a `concerns` or `block` verdict on a change to them waits for
  `human:released`, and deleting one counts as a critical deletion, as for
  the Python guards (#1233, #1245).

### Security

- Rework runs branch code only at the commit its gate verified. After the
  checkout, `scripts/rework_head.py` compares the branch tip with the
  reviewed head; when a push came in between, the setup command and the model
  do not run, and the run's summary says why (#1261).

## [0.1.0] - 2026-12-06

The first release. Its entries describe agents as it stands at this version,
not the history before it.

### Added

- Skills and Claude plugins: 34 skills in six categories (architecture,
  refactoring, AI & ML, workflow, communication, personal), written once as
  plain Markdown for Claude Code, Codex CLI and opencode. The README's *Skill
  catalogue* says when to use each; `skills.json` lists them for tools and for
  agents that read a clone without installing (`docs/usage.md`).
  - Most skills load on their own when a request matches their description;
    ask for the situation, not the skill.
  - `architecture` and `ai-ml` each register one router that reads the right
    member, so a category costs one trigger entry (ADR-0002, ADR-0007).
  - Nine command skills run only when invoked, such as `/workflow:release-pr`
    and `/refactoring:improve-codebase` in Claude Code, `/name` in opencode
    and `$name` in Codex CLI (`docs/usage.md#command-skills`).
  - The plugin marketplace `fabiandistler/agents` brings one plugin per
    category to Claude Code, claude.ai, Claude Desktop and Cowork, no clone
    needed (`docs/plugins.md`, ADR-0010).
  - Five tool-restricted subagents: `coupling-analyst` and
    `cohesion-analyst` in `architecture`; `browser-worker`, `analyst` and
    `review-decisions-classifier` in `workflow`. `install.sh` renders them for
    Codex CLI and opencode.
  - An interactive catalogue at <https://fabiandistler.github.io/agents/>.
- Installer: `install.sh` links the skills into Codex CLI and opencode and
  installs the optional parts below for every agent, Claude included
  (`docs/install.md`).
  - `--category` and `--env` install a subset, `--target=detected` picks the
    agents found on the machine, and `--dry-run` prints every action first.
  - `--uninstall` removes every artifact the installer created and leaves
    files it does not own alone.
  - `--check` reports drift from the managed files, `--update` replays the
    last install, and `--git-hook` runs it after a pull or rebase that brings
    drift (`docs/install-operations.md`).
  - `install-wizard.sh` asks for each choice, prints the equivalent
    `install.sh` command and offers a dry run.
- Shared instructions: `install.sh --instructions` composes the rule
  fragments in `instructions/` into a managed block of `~/.claude/CLAUDE.md`,
  `~/.codex/AGENTS.md` or `~/.config/opencode/AGENTS.md`; text outside the
  block stays untouched (`docs/install-optional-components.md`).
  - Always-on rules: coding standards, module design, shell scripts,
    development practice, bug fixing and code comments.
  - Python and R rules load in Claude Code only for matching files, and a
    Claude hook supplies the Python baseline before `uv init`.
  - Code review, agent pipeline and agent script rules sit under
    `~/.agents/instructions/` behind a pointer, read when a task needs them.
- Guards: model-free pre-tool hooks that block a tool call an instruction
  can only discourage (`docs/usage.md#guards`). Both need `python3`.
  - The merge guard stops an agent from merging a pull request or enabling
    auto-merge, so only you merge: the `merge-guard` plugin, or
    `install.sh --merge-guard`.
  - The secret read guard stops an agent from reading credential files
    (`.env`, SSH keys, cloud and agent auth files) or dumping the
    environment: the `secret-guard` plugin, or `install.sh --secret-guard`.
- Software factory: GitHub Actions workflows that take an issue to a reviewed
  pull request with Claude Code on the Claude subscription. Nothing merges
  without you; this repository's one exception is a gated auto-merge of
  low-risk pull requests (`docs/factory/README.md`, ADR-0011, ADR-0025).
  - Triage labels each new issue `needs-triage`; one opened by someone with
    write access also gets a comment recommending its state (ADR-0013,
    ADR-0028).
  - Adding `ready-for-agent` starts the implementer, which opens a pull
    request from `agent/issue-<n>`; a run held by open blockers or another
    run waits in the implementer queue (`docs/agents/implementer-queue.md`).
  - The PR review sets risk and verdict labels, one sticky comment and the
    `pr-review/verdict` status. `review:rerun` repeats it; a review a usage
    limit stopped is retried after the reset (ADR-0027, ADR-0029).
  - Rework fixes a `concerns` or `block` review on an `agent/` branch in at
    most two rounds, then hands the pull request to a person (ADR-0015,
    ADR-0026, ADR-0031).
  - The Fix task files each failed factory run as one deduplicated issue
    (ADR-0016).
  - Retro turns about one merged agent pull request in ten into a proposed
    change to the factory's instructions, and Consolidation shortens or
    corrects one instruction file per run (ADR-0017, ADR-0030).
  - Other repositories call the tasks as reusable `factory-*.yml` workflows
    through thin callers pinned to a commit SHA, set up with
    `scripts/factory-repo-setup.sh` and the caller templates in
    `docs/agents/factory-onboarding.md` (ADR-0018). Optional callers add
    Retro, the PR issue-link check, hand-applied follow-up issues and the
    review retry (`docs/agents/factory-onboarding-optional.md`).

[0.2.0]: https://github.com/fabiandistler/agents/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/fabiandistler/agents/releases/tag/v0.1.0
