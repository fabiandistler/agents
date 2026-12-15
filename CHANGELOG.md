# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), versions follow
[Semantic Versioning](https://semver.org/). Releases are periodic, so `main`
can hold changes that no release lists yet.

## [0.4.0] - 2026-12-14

### Added

- ki-stil: three new German markers: the „Fazit“ heading or label
  (floskeln), the mail calque „Ich hoffe, diese E-Mail erreicht Sie“
  (lehnmuster) and the verbless sham breadth „Ob X oder Y:“ (signifikanz).
  `style_scan.py` locates genitive chains („die Realisierung der Optimierung
  der Prozesse“) under `nominal_style.genitive_chains` without adding weight,
  and stage 2 adds a reading check for the build of the whole text (restated
  core message, outline announced and recapped, a „Fazit“ that only
  repeats, template headings). Pattern ideas from unslop (MIT) (#1365).
- Factory: PR review and issue triage try an `ANTHROPIC_API_KEY` secret
  first and fall back to `CLAUDE_CODE_OAUTH_TOKEN` when that call fails.
  `factory-pr-review.yml` and `factory-issue-triage.yml` accept the secret
  as optional; without it they run as before (ADR-0036, #1411, #1415).
- Issue triage: an unavailable triage (provider error, no credential, CLI
  failure) posts one notice comment with the reason and updates that same
  comment on later unavailable runs; labels stay as they are (#1429).
- Content evals: `scripts/eval_case.py SUITE CASE --model MODEL` runs a
  hand-run eval case as a headless session with a logging `gh` stub, writes
  the evidence to a report and prints one JSON summary line; the
  review-decisions suite uses it (#1409, #1410, #1414).
- Python baseline: `DTZ` is selected explicitly again, since ruff 0.17
  dropped it from the defaults, so a naive `datetime.now()` is flagged; the
  baseline states which default rules ruff 0.17.6 covers (#1387, #1388).

### Changed

- **Breaking:** Python baseline: `extend-select` adds `C901`, `PLR0913` and
  `PLR0915` with `max-complexity = 12`, `max-args = 6` and `max-statements = 60`.
  A project that copies the baseline block now gets findings for
  long, deeply nested or many-parameter functions, and the new-smells Stop
  hook reads its thresholds from the same block. Split the function, or
  raise the threshold in the project's own ruff config (#1384).
- **Breaking:** pr-issue-links: only a `No issue: <reason>` line counts as a
  no-issue statement. A bare `No issue.` now fails the check; a sentence
  such as "no issue is filed" next to `Closes #n` no longer does (#1376).
- ddd: the skill splits into a Design workflow, which ends in a project ADR
  and a pattern rules block in the project's root `AGENTS.md` (from the new
  `references/pattern-rules.md`, verified by `check_pattern_rules.py`), and
  a Review workflow that checks code against the recorded pattern. The
  architecture router sends such checks to ddd (ADR-0037, #1432).
- Fix task: new `factory-failure` issues are filed as `ready-for-human`
  instead of `needs-triage`, which the triage skips for bot-opened issues
  (#1419).
- release-pr: a new step 7 re-checks the changelog section after the default
  branch came into an open release PR, updates the local branch first and
  pushes after the re-check (#1356).
- Instructions: coding standards ask to verify a library API against the
  installed version (#1364); shell-script rules make Bash scripts sourceable
  and stub commands for Bats (#1377); the code-review conventions ask to
  review commits that fold in review findings, with at most two extra
  rounds (#1379).
- repo-maintenance (vendored) at `2151910` (#1390).

### Fixed

- Implementer: in a `## Blocked by` section whose entries are a list, a
  `Source:` paragraph no longer keeps the ticket blocked; a paragraph that
  names an issue, and any item after the paragraph, still block (#1421).
- Issue triage: the triage gets the 40-turn budget of ADR-0013 instead of
  the review's 10, so a larger issue no longer ends as an unavailable
  triage on `error_max_turns` (#1423).
- pr_risk: `VERSION` and `CHANGELOG.md` get the reasons `release` and
  `changelog` instead of `unknown`; both stay `risk:high` (#1357).
- factory-repo-setup: the reachability check shows gh's own error (rate
  limit, SSO, missing scope) before the exit-3 message (#1374).
- workflow analyst: cites file-local line numbers instead of numbers
  counted across several files (#1358).

## [0.3.0] - 2026-12-11

### Added

- requirements-engineering: a new workflow skill that takes requirements from
  a context check, which picks a story track or a Pflichtenheft track, to
  reviewed requirements with acceptance criteria. It elicits with interviews,
  rounds, questionnaires and meeting notes; writes requirement entries or a
  Pflichtenheft in the ISO/IEC/IEEE 29148 outline; checks entries, the
  Pflichtenheft and its listed assumptions with a script before the model
  review; validates with stakeholders and hands over. After the client
  confirms the Pflichtenheft, a change mode records a baseline and handles
  every change as a `CR-nnn` change request. Its glossary defines track,
  baseline and change request; four sibling skills point to it (#1320–#1326,
  #1329, #1330–#1338).
- requirements-engineering: the context check asks first for the subject
  and where it lives, and settles the document language once the subject
  is known. Before the first round, Elicit checks each claim about an
  existing issue, document or system against its current state, cites the
  evidence, and records a claim it cannot check as an open question. A
  subject that fits one ticket, with the user as the only deciding
  stakeholder, takes a short path: entries keep statement, acceptance,
  source and status, and the checker requires only those fields when the
  file says `Path: short` / `Weg: kurz`. A Pflichtenheft always keeps the
  full field set (#1340–#1343, #1345–#1348).
- review-decisions: `gather_inputs.py` writes `discussion.md` with the
  comments and threads already on the pull request (GitHub REST and Azure
  DevOps; `--from-json` takes an optional `discussion` field). A card whose
  decision a comment already raises names that thread, the overview counts
  such cards, and the publish preview flags a change draft whose thread may
  still be open. A comment informs a card and never drops one (#1281, #1282).
- merge-guard: blocks an agent from adding the `human:released` label to an
  issue or pull request through `gh pr|issue edit --add-label`,
  `gh pr create --label`, `gh api` or curl label writes, and tool calls whose
  `labels` names it. Removing the label, other labels and the label
  definition stay allowed; GraphQL `addLabelsToLabelable` stays a documented
  gap (ADR-0032, #1232, #1274).
- Implementer queue: an issue whose latest implementer run failed on the
  usage limit (HTTP 429) is dispatched again once, 5 hours after the run
  ended, instead of waiting for a person. A second failure waits for a
  person as `run-failed` (ADR-0035, #1276, #1279).
- Consolidation: the task runs weekly, Mondays 05:41 Europe/Berlin; manual
  dispatch stays possible (#1280, #1296).
- Triage: when no testable criterion fits an issue, triage asks for the
  observable result (#1312, #1313).

### Fixed

- Triage: the `needs-info` comment promises that a reply is triaged again
  only where the caller subscribes to `issue_comment`; elsewhere it asks the
  reader to replace `needs-info` with `needs-triage` (#1318, #1319).
- PR review: a refused auto-merge enable, for a clean or an unstable status,
  no longer withholds the green `pr-review/verdict` status; auto-merge stays
  off and `needs-review` is added (ADR-0011 amendment, #1307, #1308, #1309,
  #1310).
- PR review: a manual dry run gets its own concurrency group, so it no
  longer cancels a review in progress and publishes `review:unavailable`
  (#1223, #1273).
- Rework: the gate stops green with "review run uploaded no context" when
  the review run was the `human:released` release job alone, instead of
  failing at the download (#1278, #1311).
- Implementer: a `---` thematic break ends the `## Blocked by` section, so
  an agent-written ticket's footer no longer keeps it blocked (#1294, #1295).
- Implementer queue: an `agent/issue-<n>` branch with no commits of its own
  no longer holds the issue back (#1276, #1277).
- agent-run-report: an execution file that exists but cannot be read is
  reported with its reason instead of as "No execution file" (#1288, #1301).
- refactoring: `churn.py` warns on stderr when it cannot tell whether the
  clone is shallow, instead of dropping the truncated-history warning
  silently (#1290, #1303).

### Changed

- repo-maintenance (vendored) at `ff1d5f1`: the mutation scan splits its
  budget per language, records deferred red results and treats exit 127 as
  blocked (#1287, #1300).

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

[Unreleased]: https://github.com/fabiandistler/agents/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/fabiandistler/agents/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/fabiandistler/agents/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/fabiandistler/agents/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/fabiandistler/agents/releases/tag/v0.1.0
