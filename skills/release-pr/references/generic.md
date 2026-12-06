# Generic projects

A repository that is neither an R nor a Python package: scripts, skills,
workflows or configuration that people install or other repositories pin.
`release_state.py` reads its version from a root `VERSION` file holding
exactly `X.Y.Z`, its changelog from `CHANGELOG.md`, and its name from the
remote's repository name (the directory name without a remote or without a
path in its URL; credentials in the URL never become the name).

## Release cadence

A generic repository releases periodically, not per PR, which suits one with
many merges a week, such as a skills or workflow repository. R and Python
packages keep the per-PR bump of the version model.

- Ordinary PRs leave `VERSION` and `CHANGELOG.md` alone, so between releases
  the default branch reports `released`: the declared version is the last tag.
- A release PR, weekly or on demand, branches from the default branch and
  carries only the bump, the new `CHANGELOG.md` section and the version
  mentions.
- Its evidence is everything since the last tag: the script's commit counts
  and the PRs merged since then (`git log --merges --oneline <tag>..HEAD`).
  The section has one bullet per user-visible change, not one per PR.
- Its commit uses the repository's convention: where a commit-msg hook or a
  CI check enforces Conventional Commits, the subject is
  `chore(release): X.Y.Z`, not the default `Increment version number to X.Y.Z`.
- After it merges, the `tag` procedure runs as for any release.

## Set the version

The version tool is a plain write:

```bash
printf '%s\n' X.Y.Z > VERSION
```

`VERSION` holds the three numbers and a newline: no `v`, no pre-release or
build suffix. Anything else makes `release_state.py` exit 2.

## First release (`unversioned`)

With no `DESCRIPTION`, `[project]` table or `VERSION`, this PR creates
`VERSION` and `CHANGELOG.md`. The script still reports the commits since the
root commit, or since the last version tag when one exists, and suggests
`0.1.0` (`suggested_bump: initial`) or the bump from that tag.

- Propose `0.1.0` by default: below 1.0.0 a breaking change bumps minor.
- Propose `1.0.0` only when other repositories already consume a version or
  tag of this one, in their workflows, submodules or lockfiles; name them in
  step 1's evidence. A pin on a commit SHA does not count: it names a
  commit, not a release.
- The user decides at step 1's explicit yes.
- In a shallow clone the count covers only the fetched history (`notes`
  says so); run `git fetch --unshallow` before quoting it.

## CHANGELOG.md house style

Keep a Changelog, as on the Python page
([CHANGELOG.md house style](python.md#changelogmd-house-style-keep-a-changelog)),
with "versions follow [Semantic Versioning](https://semver.org/)" in the
header instead of PEP 440.

The first section summarises the project as it stands, not its history:

- one `### Added` bullet per area a user reaches (an installer, a set of
  skills, a workflow family), saying what it gives them;
- a repository with a catalogue or README table links it instead of listing
  every item;
- no backfilled past changes and no bullet per commit;
- no `**Breaking:**` marker: before a first version nothing could break.

## Checks

Run the repository's own gate, the one CI runs: `scripts/check_all.sh`,
`make check`, a justfile target, or `prek run --all-files`
(`pre-commit run --all-files` where the repository still uses pre-commit).
No language checks follow it. Without a gate, say so under "Not verified
here" and name what CI runs on the PR.

## Other version-bearing files

`version_mentions` lists tracked files outside `VERSION`, `CHANGELOG.md` and
lockfiles that contain the declared version as a whole token, at most 20
(`mentions_truncated` says when more exist). For a first release it is empty:
there is no old version yet. Re-run after writing `VERSION`: the list then
shows strings equal to the new version, mostly unrelated ones such as a
dependency pin or another tool's version. Update a mention only when it is
meant to track this release, such as a README line that pins this
repository's tag. The release adds no version field to a file that has none.

## Tag and release

Tag `vX.Y.Z`, the `tag_prefix` default when no tag exists; otherwise match
the repository's prefix. The tag and the forge release are the whole
release: there is no registry. Dependents that pin a tag or SHA move their
pin in their own PRs. What the PR body says here: which repositories pin
this one, or that none does.
