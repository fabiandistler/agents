---
name: release-pr
category: workflow
activation: command
disable-model-invocation: true
environments: coding
compatibility: Requires git plus the forge's CLI — `gh` or the GitHub MCP tools (GitHub), `az` with the azure-devops extension (Azure Repos), or `glab` (GitLab); other hosts fall back to git only. R packages need Rscript with usethis and devtools; Python packages need uv. `scripts/release_state.py` is stdlib-only (tomllib on Python 3.11+, regex fallback below).
argument-hint: "[major | minor | patch | X.Y.Z | tag]"
description: "Turns the current branch into a release PR for an R or Python package or any repo (confirmed version bump, changelog, checks, PR body), then tags and publishes the release or checks CI's release run. Use when a branch is ready or a release PR merged."
metadata:
  version: "1.6"
  opencode/slash: "true"
  opencode/autoinvoke: "false"
---

# Release PR

One run covers one package and one version. In the default prepare mode, turn
the current branch into its release PR when it is ready to ship. After merge,
use `tag` on the default branch to tag the merge commit and create the GitHub or GitLab release.
Azure Repos and unknown hosts use an annotated tag with the release notes.
In a GitHub repository that opted in to the [release workflow](#release-workflow-opt-in),
the merge itself tags and releases, and `tag` checks that workflow's run.

Feature implementation and standalone CI fixes are outside this workflow.
Package registry uploads belong to CI with trusted publishing or to the
user. Leave `devtools::submit_cran()`, `uv publish`, and `twine upload` to them.

## The version model

Every pull request that changes behavior sets the version it delivers and
writes its entries under exactly that heading. Nothing runs ahead: no `.9000`
development suffix on the default branch, no empty next-version heading opened "for the next
PR". So on the default branch:

- `DESCRIPTION` / `pyproject.toml` / `VERSION` version == the top heading of
  `NEWS.md` / `CHANGELOG.md`, and that heading has entries.
- A tag `<tag_prefix>X.Y.Z` points at a commit whose declared version is `X.Y.Z`.
- Every merge of a release PR is followed by exactly one `tag` run, or by
  one release workflow run where the repository opted in.

A generic repository batches instead: ordinary PRs leave `VERSION` and
`CHANGELOG.md` alone, and a periodic release PR collects everything since the
last tag (`references/generic.md`). The three rules above hold for it too.

Never move or delete a tag, force-push, or release a tagged version again.

## Release workflow (opt-in)

A GitHub repository opts in with a workflow under `.github/workflows/` that
calls the reusable `factory-release.yml`, and opts out by deleting that
caller. Check from the repository root, on the default branch or a branch
made from it; a listed file is the caller, no output means not opted in (a
commented-out `uses:` line does not count):

```bash
grep -lsE '^[^#]*uses: *[^ ]*factory-release\.yml' .github/workflows/*.yml .github/workflows/*.yaml
```

After each push to the default branch, the caller's run:

- stays green and `idle` when the push left the version source
  (`DESCRIPTION`, `pyproject.toml`, `VERSION`) alone, the version is
  dynamic, or `release_state.py` reports `released`: an ordinary merge,
  which never waits;
- ends red (`fail`) when the source changed but the state is not
  `consistent` (with its `problems`), the changelog section is empty, or
  the tag is on the remote at another commit (a race or a manual tag);
- otherwise waits up to 60 minutes for the runs the push started on the
  merge commit. Red, missing or unfinished checks end it red with nothing
  tagged. Green ones: it pushes the annotated tag `<tag_prefix>X.Y.Z` at the
  merge commit and creates the release `<package> X.Y.Z` with the changelog
  section as notes, a prerelease for a Python `a`/`b`/`rc` version
  (`release`);
- when the tag already points at the merge commit, as on a re-run, creates
  only a missing release (`tagged`), or writes nothing when the release
  exists (`done`).

Like this skill, it never moves, deletes or force-pushes a tag, never
deletes a release and never releases a tagged version again. It uses only
the job's `GITHUB_TOKEN`, so its tag push and its release start no other
workflow: no `push` run for the tag, no `release` run (such as a pkgdown
build) and no tag-triggered publish. Its run summary says so, and the
language pages name the repositories that keep the manual `tag` step for
that reason.

## Procedure: prepare (default)

Use the numbered steps below as your working checklist.

### 0 State

Preconditions: inside the package's git repository, on a branch that is not
the default branch, working tree clean apart from the PR's own changes. For R,
commit those too before step 2: `usethis::use_version()` aborts under `Rscript`
while tracked files have uncommitted changes. On the default branch, stop and
ask for a branch name. Then:

```bash
git fetch origin
python3 scripts/release_state.py --repo <package-root>  # from the skill directory
```

Run `scripts/release_state.py --help` for the script's options.

The script prints JSON to stdout. It detects the language (`DESCRIPTION` → R, `pyproject.toml` →
Python, else a root `VERSION` holding `X.Y.Z` → generic), reports the declared
version, the top changelog heading and whether it has entries, the last
version tag, a bump suggestion from the commits since
that tag (and, for R, exports removed from `NAMESPACE`), places outside the
changelog that mention the current version, the `forge` hosting the remote
(`github`, `azure`, `gitlab`, `unknown`, `none`), and a `state`:

| State | Meaning in this mode |
|---|---|
| `released` | current version already tagged: bump (the normal case) |
| `development` | bump the version and replace any development heading (`(development version)` or `[Unreleased]`) with the concrete version |
| `open-heading` | adopt the empty heading and reset the version only if the evidence calls for a larger bump |
| `consistent` | this branch already bumped and wrote entries: verify only, with [step 7](#7-re-check-after-the-default-branch-moves) when the default branch came in since |
| `mismatch` | version and heading disagree, or no changelog: fix first |
| `unversioned` | none of the three markers: this PR creates `VERSION` and `CHANGELOG.md`, a first release |

Only `mismatch` exits non-zero (3), with the reason in `problems`: it stops the
run. `open-heading` and `unversioned` exit 0 and say what to fill or create in
`problems`. Read `references/r.md` for R versioning, NEWS and checks,
`references/python.md` for uv, CHANGELOG and checks, or `references/generic.md`
for `VERSION`, the release cadence, the first version and the repository's own
gate. For a forge other than `github`, read `references/forges.md` for PR, CI
and release commands.

### 1 Derive the bump

Three sources, in this order of authority:

1. **The changelog entries this PR will carry** (write them mentally first, or
   read the ones already on the branch): a breaking change → major, a new
   user-facing feature → minor, only fixes, docs, internals → patch.
2. **Commits since the last tag**, as the script counted them: `!` or
   `BREAKING CHANGE:` → major, `feat` → minor, otherwise patch. Merge commits
   are excluded so nothing counts twice. Unconventional subjects count for
   nothing; if most are unconventional, the diff is the evidence, not the log.
3. **Removed exports** (R, from `NAMESPACE`) → breaking.

Below 1.0.0 a breaking change bumps minor. An explicit `X.Y.Z` takes
precedence. For `unversioned`, propose the first version per
`references/generic.md`. If the requested bump or version falls below what the
evidence supports, stop, explain why, and ask which version to use.

Show the evidence in three lines, the proposed version, and the last tag.
Wait for an explicit yes before writing the version.

### 2 Set the version

Use the version tool from the language reference. For R, use
`usethis::use_version()` for a bump. For Python, use `uv version`. For a
generic repo, write `VERSION`. Follow
the language reference for an explicit R version or a dynamic Python version.
The tools keep package metadata and the lockfile in step where applicable.
Set the version before writing the changelog entries so the default branch
lands with a populated release heading matching the declared version.

### 3 Write or finalize the changelog section

Under the new heading, one bullet per user-visible change, in the language's
house style (tidyverse NEWS style or Keep a Changelog; on the language page).
Sources: the branch's diff and commits, the linked issues. Only what a user
of the package notices; internal refactors stay out unless they change
behavior. Reference the issue or PR number. Mark breaking changes inline
with a `**Breaking:**` marker inside their type section, each with the
symptom a user sees and what to do instead.

If entries already exist on the branch, proofread against the diff: every
exported function that changed has a bullet; no bullet describes something
the diff does not contain.

### 4 Other version-bearing files

Walk `version_mentions` from the script output — the places outside the
changelog and lockfiles that still say the old version (README install
snippets pinned to a tag, `CITATION.cff`, `codemeta.json`, `docs/conf.py`, a
hand-maintained `__version__`). Update the ones that are meant to track the
release; leave historical mentions alone. Re-run the script: `state` must now
be `consistent`.

### 5 Run the checks

Run the repository's own gate first (e.g. `make check`, `pre-commit run -a`,
or a justfile target), then the language checks. Run CI checks locally
before pushing. Fix failures in the PR's scope and stop and report others.
Keep tests and lint thresholds in force throughout the checks.

Record every command and its one-line outcome verbatim for the PR body.
List the checks you could not run, such as the CI-only OS matrix.

### 6 Commit, push, PR body

Commit the version bump and the changelog together, separate from the
feature commits, as `Increment version number to X.Y.Z` (usethis's own
message; used for Python and generic repos too so all read the same in `git log`).
Where a commit-msg hook or a CI check enforces Conventional Commits, in any
language, use `chore(release): X.Y.Z` instead: the hook rejects the default.

Get explicit confirmation, push the branch, and find its open PR. Prepare
the body to update it or open a new PR titled `<package> X.Y.Z`. Get separate
explicit confirmation before opening or editing the PR.
For GitHub, use an available GitHub API tool to find, create, or update the PR.
Otherwise use the REST pulls endpoint through `gh api`. For other forges, use
`references/forges.md`. Write the body to `<run>/pr-body.md` first, where
`<run>` is the directory a fresh `mktemp -d /tmp/release-pr-XXXXXX` printed,
and pass that path to the CLI. The body, in this order:

```markdown
## Release <package> X.Y.Z

**Bump:** minor — 3 `feat` commits since v0.2.0, no breaking change,
NEWS carries a "New features" section.

### Changes
<the changelog section, verbatim>

### Checks run
- `make check` — 0 errors, 0 warnings, 0 notes
- `lintr::lint_package()` — clean

### Not verified here
- Windows and macOS: CI matrix on this PR
- CRAN incoming checks: package is not on CRAN

### After merge
Run the `tag` step on the default branch: tags `<tag_prefix>X.Y.Z` at the merge commit and
publishes the release from the section above. Merging the default branch
into this pull request needs a changelog re-check first.

Closes #<n>   (Azure Repos: link work items instead, see forges.md)
```

In an opted-in repository ([release workflow](#release-workflow-opt-in)),
"After merge" says instead:

```markdown
### After merge
Merging this pull request tags `<tag_prefix>X.Y.Z` at the merge commit and
publishes the release X.Y.Z from the section above, once the merge commit's
checks pass (release workflow, at most 60 minutes). Merging the default
branch into this pull request needs a changelog re-check first.
```

Then stop. Merging is the user's decision; in an opted-in repository it is
also the release approval.

### 7 Re-check after the default branch moves

Only on a later run, after the default branch came into this PR; a first
run ends at step 6. `release_state.py` stays `consistent` when the default branch is merged
into the open release PR, or the branch is rebased onto it: version and
heading still agree, but the section can miss the changes that came in.
The release notes are published from that section, so before the merge:

1. Bring the local branch up to date, since the default branch may have
   been merged into the PR on the forge: `git fetch origin && git pull
   --ff-only`. If `--ff-only` fails because the branch was rebased on the
   forge, stop and ask the user before resetting to `origin/<branch>`.
   Then list the commits the release now carries:
   `git log --no-merges <last_tag>..HEAD` (with no tag yet,
   `git log --no-merges HEAD`).
2. Compare them with the section (`release_state.py --section X.Y.Z`).
   Every user-visible change needs its bullet, as in step 3.
3. If a bullet is missing, write it, re-derive the bump per step 1 (a new
   `feat` or breaking change can raise it; ask before changing the
   version), re-run the checks of step 5, commit, get explicit confirmation
   and push the branch as in step 6, then update the PR body's *Changes*
   section with the same confirmations as in step 6.

Report "no new user-visible change" when the section already covers them.
In an opted-in repository the merge is the release, so do this before every
merge that follows an update from the default branch.

## Procedure: tag

Run on the default branch after the release PR merges. Read
`references/r.md` for the CRAN and r-universe cases,
`references/python.md` for Python prereleases and PyPI, or
`references/generic.md` for a generic repo's dependents. For a forge other
than GitHub, read `references/forges.md` for CI and release commands.

The commands use placeholders: `<default-branch>` from step 0, `<tag>` for
`<tag_prefix>X.Y.Z`, and `<run>` for the directory a fresh
`mktemp -d /tmp/release-pr-XXXXXX` printed. Substitute the literal values.
Each step may run in a new shell, so shell variables do not carry over.

### In an opted-in repository

Check the opt-in first ([release workflow](#release-workflow-opt-in)). With
a caller, the run tags and releases: check it, and leave the manual steps
below alone. Find the merge commit of release PR `<n>`
(`merge_commit_sha`) and that commit's run of the caller (`<caller file>`,
as the check listed it), then read the run's outcome and reason: the
summary on the run page, or the line `<outcome>: <reason>` that ends the
release step in its log. Use the GitHub MCP tools if the session has them;
otherwise `gh` (REST):

```bash
gh api repos/{owner}/{repo}/pulls/<n> --jq .merge_commit_sha
gh run list --workflow <caller file> --commit <merge-sha> --json databaseId,status,conclusion,url
gh run view <id> --log
gh api repos/{owner}/{repo}/releases/tags/<tag> --jq .html_url
```

- Queued or running: it may wait up to 60 minutes for the merge commit's
  checks; report that and look again later.
- `release`, `tagged` or `done`: open the release, check its title and
  notes, and report its URL.
- `idle`: the merge released nothing; report the reason.
- `fail`: report the reason from the summary. Once its cause is fixed, for
  example red checks re-run green, re-run the release run
  (`gh run rerun <id>`, or "Re-run jobs" on the run page): it resumes, and a
  tag already at the merge commit gets only its release. A state other than
  `consistent` or an empty section needs a new PR that fixes the default
  branch; if that PR leaves the version source alone, its run stays idle,
  so tag its merge commit with the manual steps. A tag at another commit
  stays where it is.
- Cancelled: re-run it as for `fail`.
- No run on the merge commit: report it; the manual steps apply only with
  the user's say-so.

### Manual steps (no caller)

- [ ] 0 `git remote set-head origin --auto && git symbolic-ref --short refs/remotes/origin/HEAD`
      prints `origin/<default-branch>`; `git switch <default-branch> && git pull --ff-only`;
      working tree clean
- [ ] 1 `release_state.py` reports `consistent`; note `version` and `tag_prefix`
- [ ] 2 CI on `HEAD` is green (`gh run list --commit $(git rev-parse HEAD)`,
      other forges in `references/forges.md`); a red, pending, or missing
      run is not tagged without the user's say-so
- [ ] 3 `release_state.py --section X.Y.Z > <run>/notes.md`; the file is not empty
- [ ] 4 Show the tag name (`<tag>`), commit, and notes. Get explicit
      confirmation before creating and pushing the tag.
- [ ] 5 `git tag -a <tag> -m "<package> X.Y.Z" && git push origin <tag>`
- [ ] 6 Get separate explicit confirmation before publishing the release. On GitHub,
      create it from the pushed tag with
      `gh release create <tag> --verify-tag --title "<package> X.Y.Z" --notes-file <run>/notes.md`.
      Use `--prerelease` for a Python `a`/`b`/`rc` version. If `gh release create`
      is unavailable, use a GitHub API tool that can create releases or `gh api`
      to POST `tag_name`, `name`, `body`, and `prerelease` to
      `repos/{owner}/{repo}/releases`. First verify the tag exists on the remote,
      as this REST endpoint creates a missing tag from the default branch.
      If the release has binary assets, create a draft first and publish
      after all assets are uploaded. For GitLab use `glab release create`.
      Azure Repos and unknown hosts use the single annotated tag with notes
      described in `references/forges.md` in place of steps 5–6. Confirm its
      push before running a forge command.
- [ ] 7 Report the release URL and what happens next per the language page
      (r-universe rebuild, a tag-triggered PyPI workflow, or nothing)

If `release_state.py` says `released`, the version is already tagged: stop,
nothing to do. If it says anything else, the merge did not leave the default branch
consistent; report the `problems` line and stop — fixing the default branch is a new PR,
not a tag.
