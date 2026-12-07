# ADR-0034: Merging an opted-in release PR tags and releases it

## Status

Accepted (2026-12-07) by the maintainer in spec #1258, which holds the
evidence below; recorded in #1260. The release script, the check wait and
the workflow follow in #1259, #1262, #1263 and #1264. Until a repository has
the caller, nothing changes. Partly supersedes
[ADR-0005](0005-release-pr-version-model.md) in opted-in repositories, where
the merge replaces the confirmed `tag` mode. Amends
[ADR-0018](0018-reusable-factory-workflows.md) with a release row.

## Context

- A release PR made with the `release-pr` skill ends in a manual `tag` step
  (ADR-0005): tag the merge commit, push the tag, create the GitHub release,
  each confirmed. Cloud chat sessions are refused both: the git proxy answers
  403 to a tag push, and `POST /releases` answers 403.
- On 2026-12-06 release PRs merged in eight repositories (agents, fmisc,
  apiGuard, c4r, lintrhelper, ki-code-review and two private ones). Their
  tags and releases waited about 18 hours, until the maintainer ran a local
  script; the releases appeared at 07:52-07:53Z on 2026-12-07.
- The merge is the last thing the maintainer does on purpose.
- Events triggered by `GITHUB_TOKEN` create no new workflow run, except
  `workflow_dispatch` and `repository_dispatch` (github/docs,
  `data/reusables/actions/actions-do-not-trigger-workflows.md` on `main`,
  read 2026-12-07).
- The hand-made releases of 2026-12-07 started the pkgdown `release` runs
  of apiGuard, c4r, fmisc and lintrhelper. Each had already built its site
  from the merge's `push` run. None of the eight repositories has a
  tag-triggered publish workflow.

## Decision

1. **The merge of the release PR is the release approval.** In an opted-in
   repository the release PR's body says that merging it tags and releases
   X.Y.Z. A repository opts in with a workflow that calls
   `factory-release.yml` and opts out by deleting it; without one, the
   skill's manual `tag` step applies as before.
2. **Token: the job's `GITHUB_TOKEN` only**, with `contents: write` (tag
   push, release) and `actions: read` (the wait). The tag push and the
   release start no other workflow. Revisit with a GitHub App when a
   tag-triggered workflow, such as a PyPI publish, appears in an opted-in
   repository.
3. **A merge is a release when** `release_state.py` reports `consistent`,
   the version is untagged, and the version source (`DESCRIPTION`,
   `pyproject.toml` or `VERSION`) changed in the pushed range.
4. **Before tagging, the run polls the merge commit's checks for at most 60
   minutes.** The checks are the workflow runs the push started (event
   `push`, head SHA of the merge commit), without the release run itself.
   Red, missing or unfinished checks end the run red, and a re-run resumes.
5. **Rollout: agents first, then fmisc.** repo-maintenance follows once it
   has a version; lintrhelper and the other repositories are out of scope.

The logic lives in a tested script beside `release_state.py`, which stays
the gate: the workflow refuses what the skill refuses, never moves, deletes
or force-pushes a tag, never deletes a release, and never releases a tagged
version again. A tag already on the remote at another commit ends the run
red with nothing written. The reusable workflow is model-free, holds no
secret, and queues runs per repository without cancelling them.

## Considered options

- **Approval.** A GitHub environment with required reviewers after the
  merge: one more click per release, which is the delay being removed, and
  its availability on private repositories is unverified. Keeping the
  skill's two confirmations: impossible from a cloud session, which caused
  the 18-hour wait.
- **Token.** Dispatching named follow-up workflows with `actions: write`:
  whether a tag works as the dispatch ref is unverified. A GitHub App owned
  by the maintainer via `actions/create-github-app-token`: a new app, key and
  variable per repository; the factory's Claude App token is revoked at the
  end of `claude-code-action` and is not offered without a model run. A
  fine-grained personal access token per repository: tied to the account,
  and it expires.
- **Recognition.** `consistent` and untagged alone: under the per-PR version
  model it would release every feature PR that bumps. A `release/` head
  branch or a `<package> X.Y.Z` title: the skill requires neither.
- **Wait.** None: drops the skill's CI check on the merge commit, and private
  repositories have no required checks. `workflow_run` on one named check
  workflow: repositories have several.
- **Rollout.** agents only. All eight at once: a private caller's checkout
  of agents is ADR-0018's open question 3, and one package's name differs
  from its repository's.

## Consequences

- No follow-up workflow starts from the tag or the release: no `push` run
  for the tag (agents' CI runs on tags too) and no `release` run, such as
  the pkgdown builds, which lose only a redundant rebuild on the evidence
  above. The run summary and the skill say so. A CRAN-bound R package and a
  repository with a tag-triggered publish workflow do not add the caller and
  keep the manual step.
- Private repositories pay for the wait in billed runner minutes; public
  repositories run free on standard runners, and agents and fmisc are
  public. An idle merge never waits.
- The opt-in is per caller: the workflow rolls out one repository at a time,
  and deleting the caller restores the manual step. A caller in another
  repository pins the workflow by full commit SHA (ADR-0018), so a change
  reaches it only through a reviewed pin bump.
- The failure signal is the red run and its summary. Like the other
  model-free workflows, it is not on the Fix task's watch list and opens no
  issue.
- A Python project with a dynamic version, a package below the repository
  root, Azure Repos and GitLab keep the manual step.

## Not verified

- That each repository accepts a `GITHUB_TOKEN` tag push, its default
  workflow permissions (the settings endpoint answered 403), and that the
  tag and the release start no workflow. agents' first release through the
  workflow (#1265) settles these before fmisc opts in (#1266).
- That GitHub accepts `queue: max` on the concurrency group. On 2026-12-07
  zizmor 1.33.1 and the SchemaStore workflow schema accepted it, and
  github/docs documents it for github.com; actionlint 1.7.12 knows neither
  `queue` nor `job.workflow_sha`, which every factory workflow uses. agents'
  first run settles it. If GitHub rejects it, the workflow drops it, and a
  cancelled pending run is re-run by hand, as the skill's `tag` procedure
  says.
- Behaviour under rebase-and-merge, and after a force-push to the default
  branch: the range rule then ends the run red, and the manual step applies.
- Whether a pkgdown site differs when built at a tag ref.
