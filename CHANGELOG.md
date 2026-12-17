# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), versions follow
[Semantic Versioning](https://semver.org/). Releases are periodic, so `main`
can hold changes that no release lists yet.

## [0.6.0] - 2026-12-17

### Added

- PR review posts findings on matching lines in the GitHub diff. Findings
  without a matching line, or from a failed inline write, stay in the
  summary comment. Reruns on the same commit avoid duplicate inline
  reviews (#1540, #1557).
- PR re-review uses the previous review and the diff since that review to
  track unresolved warnings and distinguish them from warnings introduced
  by the latest changes (#1553, #1554, #1559).
- The documentation check verifies that the term lists in `GLOSSARY.md`
  match the headings in the glossary topic pages (#1558).

### Changed

- PR review, issue triage, the implementer, conflict merge and rework now
  load shared criteria from the pinned factory checkout. In jobs that
  operate in a caller repository, its instructions take precedence over
  the pinned criteria, within the job's harness rules (ADR-0042, #1539,
  #1541, #1542, #1544).
- The glossary is organized into topic pages with an index in
  `GLOSSARY.md`. The skill design page adds Axis, Seam and Recut
  (#1549, #1551).

### Fixed

- PR review includes issues linked through GitHub's closing relationships,
  including links absent from the PR description (#1560).
- PR risk classification handles diff paths that contain spaces (#1547).

## [0.5.0] - 2026-12-16

### Added

- Conflict merge: the factory can resolve conflicts with the default branch
  for open pull requests on `agent/`, `maintenance/` and `claude/` branches.
  Scheduled and manual runs can check and push a merge commit. A push to
  the default branch only plans. The workflow reports failures with check
  excerpts and hands unresolved pull requests back for human review
  (ADR-0040, #1464, #1465, #1466, #1467, #1494, #1500, #1503, #1505,
  #1508, #1509, #1514, #1517).
- Implementer: a session claim on an issue holds it out of the automated
  queue for 24 hours. The workflow also checks eligible early-stop cases
  before starting the model, including an existing pull request and a
  blocked issue or full queue (when the queue is enabled) (#1519, #1523).
- Release PR evals: build the release fixtures and run each case with
  `eval_case.py` (#1479).

### Changed

- **Breaking:** callers of the reusable PR review and issue triage
  workflows must grant `id-token: write` when updating their pins. GitHub
  can otherwise refuse to start the workflow. With federation configured,
  review and triage try it before the API key and subscription token.
  The `claude-code-action` tasks continue to use the subscription
  (ADR-0041, #1488, #1489, #1495).
- Issue triage can cap how many issues it promotes to `ready-for-agent`
  per day. When triage sets the label through automation, it dispatches the
  implementer queue explicitly so the issue can be picked up
  (ADR-0039, #1450, #1453, #1454).
- PR review supports opt-in auto-merge for eligible medium-risk pull
  requests with `PR_AUTO_MERGE=medium`, excluding skill scripts and skill
  frontmatter edits. The review budget increases from 10 to 40 turns
  (ADR-0038, #1443, #1445, #1448).
- The Python tooling pins move to ruff 0.17.7 and uv 0.13.10 (#1413).

### Fixed

- The implementer claims from the repository's configured default branch.
  The queue applies eligibility checks in the same order as the claim,
  clears merged pull requests as blockers and leaves runs that never
  started out of the failure count (#1458, #1480, #1484, #1485).
- Review retry reports a missing default branch instead of dispatching a
  workflow with an invalid ref (#1487).
- Factory GitHub reads retry transient server errors and dropped
  connections, including during linked-issue lookup (#1516, #1520).
- Retro can update the review prompt's snapshot, and PR review reads that
  snapshot's system prompt from the prompt it actually runs (#1522, #1531).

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

## Older releases

[Versions 0.1.0 and 0.2.0](CHANGELOG-archive.md) are in the changelog archive.

[Unreleased]: https://github.com/fabiandistler/agents/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/fabiandistler/agents/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/fabiandistler/agents/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/fabiandistler/agents/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/fabiandistler/agents/compare/v0.2.0...v0.3.0
