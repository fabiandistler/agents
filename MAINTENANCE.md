# MAINTENANCE - maintenance catalog

<!--
Source: prompt idea by Fabian Distler, 2026-09-01, developed with skill `idee-zu-artefakt`.
Run by: plugin `repo-maintenance`, skill `maintenance-run` - an external Claude Code
plugin, not part of this repository; its `references/jobs.md` holds the job details.
Reviewed 2026-12-01, then at every later review - see sunset condition below.
Bootstrapped fresh on 2026-09-28, replacing `ROOMBA.md` (the same catalog under the
plugin's former naming, from `repo-maintenance` v0.1.0 / skill `roomba-run`). Seven runs
of history, six reports and a ten-item backlog were deliberately discarded with it; they
remain in git history (`git show 58fc561^:ROOMBA.md`, `git log -- roomba/`) and in closed
PR #412. Two findings were carried forward into *Backlog* below.
-->

## Rules

1. **Exactly one job per run.**
2. **Job choice by relative overdueness:** `score = (today - last_run) / cooldown`.
   Highest score wins, `-` counts as infinite, ties go to catalog order.
   Reason: picking by absolute date, a 7-day job would take every slot.
   A job whose cooldown is `off` is retired: it is never due, and the asset-drift job
   does not propose it again. Retire a job instead of deleting its row.
3. **A job with an open maintenance PR is skipped** and counts as in progress.
4. **Every run ends in exactly one PR** on `maintenance/<job>-<YYYY-MM-DD>`, report-only jobs
   too. No commit to the default branch.
5. **Diff budget < 300 lines.** The rest goes under *Backlog*.
6. **Behavior is never changed.** Changes only to docs, dead exports, and test
   infrastructure - and only with identical check status before and after the run.

## What does NOT belong in this catalog

Anything a tool answers conclusively belongs in the CI gate, not in an agent run. A job that
regularly finds nothing when CI is green only burns rotation slots: retire it with the
cooldown `off` (rule 2).

| Once planned as a job | Runs in CI instead |
|---|---|
| security-footguns | `maintenance-gate` -> gitleaks; ruff `S113` via `ruff.toml` |
| dead-code (local vars/imports) | `ci.yml` -> `scripts/check_all.sh` -> prek's `ruff-check` hook (`F401`/`F841` are in the default set) |
| invisible characters in instruction files | `ci.yml` -> `scripts/check_all.sh` -> `instruction-unicode` (vendored `scripts/maintenance-instruction-unicode.py`) |

Only the open question stays in the catalog: `dead-exports` (exports across the package
boundary), retired for now - see *Retired jobs*.

## Preconditions per run

- Clean working tree, on the default branch, `git fetch` has run.
- Baseline recorded **before** the run - see *Baseline* below. This repo is neither an R
  package nor a Python package: there is no `R CMD check` step, and the `pytest` check
  runs the tests that live next to the scripts under `scripts/` and `skills/`, not a
  package test suite.
- Red or missing baseline -> report jobs only.

## Baseline

The baseline is `scripts/check_all.sh`, the same entry point CI calls, captured before the
run and reproduced identically afterwards (`scripts/check_all.sh --list` names the checks).
Tool versions are pinned in `scripts/check_all.requirements.txt` and
`.pre-commit-config.yaml`; ruff runs as a prek hook at the version pinned there. A check
reported `MISSING` counts as not run, never as green.

In a cloud session the check tools come from `.claude/hooks/session-start.sh`, which runs
only when the session starts inside this checkout. A routine with several repositories
starts in `/home/user`, so the hook never runs: `pytest` reports `MISSING`, and prek's
`gitleaks` hook fails trying to fetch Go from the blocked `go.dev` (routine run of
2026-10-28). Run the hook once by hand from the checkout root before the baseline, then
source its env file in every shell that runs a check, because each tool call starts a
fresh shell:

```bash
CLAUDE_CODE_REMOTE=true CLAUDE_PROJECT_DIR="$PWD" \
  CLAUDE_ENV_FILE="$HOME/.cache/agents-check-tools.env" .claude/hooks/session-start.sh
. "$HOME/.cache/agents-check-tools.env" && scripts/check_all.sh
```

`git push` is one of those shells: the pre-push hooks run `scripts/check_all.sh` with the
`python3` on `PATH`. From an unsourced shell that is the image's interpreter without
`pytest`, so the hook reports `MISSING pytest` and rejects the push. Push with
`. "$HOME/.cache/agents-check-tools.env" && git push …`; never fall back to
`git push --no-verify`.

Do not `pip install` the tools into the image's Python instead; the hook's venv is the
path that keeps them where `check_all.sh` looks. If the hook logs `MISSING go`, it then
exits non-zero at `prek install-hooks`, its last step, after the venv and the Bats
submodules are in place. That is expected: run the baseline and every commit with
`SKIP=gitleaks` (`. "$HOME/.cache/agents-check-tools.env" && SKIP=gitleaks
scripts/check_all.sh`), which keeps prek from building the hook, and say so in the
report. The gitleaks job of `maintenance-gate` still scans every pull request in CI.

The `ty` hook needs no such skip. prek builds it with the `uv` next to its own binary
before any `uv` on `PATH`, and the hook's venv gets the one pinned in
`scripts/check_all.requirements.txt`. The image's `/root/.local/bin/uv` 0.11.32 cannot
parse the hashed build constraints of `ty-pre-commit` v0.0.112 (`TOML parse error …
invalid type: map, expected a string containing a PEP 508 requirement`, routine run of
2026-12-11, #1354). If `prek install-hooks` fails with that error, the venv predates the
pin: run the hook again.

One standing caveat:

- On a WSL host ruff reports none of the `flake8-executable` rules (`EXE001`-`EXE003`)
  whatever the file's real mode - measured on this repo's ext4 checkout, where the bits
  are correct and the same ruff version flags 13 files in CI. A local baseline is blind to
  them, so CI decides them alone: never report "ruff is clean" from WSL.

## Jobs

| # | Job | Scanner | Output | Cooldown |
|---|---|---|---|---|
| 1 | `deps-audit` | yes | Report | 7d |
| 2 | `doc-drift` | no | PR | 14d |
| 3 | `dead-exports` | yes | PR | off |
| 4 | `error-edges` | no | Report | 14d |
| 5 | `test-flakiness` | yes | PR | off |
| 6 | `perf-quickwins` | no | Report | off |
| 7 | `asset-drift` | yes | Report | 30d |
| 8 | `semantic-duplication` | no | Report | 30d |

Open question per job (details in the external `repo-maintenance` skill's `references/jobs.md`):

1. **deps-audit** - Will these updates break me? The scanner delivers the list, the run
   delivers breaking-change risk from changelogs it has read, and a recommendation.
2. **doc-drift** - Do the docs still describe what the code does? Proven by running the
   examples. Only docs are touched.
3. **dead-exports** - Is this export really dead across the package boundary? Evidence per
   removal: git grep, NAMESPACE/`__all__`, vignettes, reverse deps, `git log -S`.
4. **error-edges** - Where does the code swallow an error silently? Report, no PR.
5. **test-flakiness** - Is the time, randomness, or network dependency intentional? Only the
   source of nondeterminism is replaced, never the assertion.
6. **perf-quickwins** - Measurably slow, or just ugly? No measurement, no finding.
7. **asset-drift** - Is the adapted copy a change to keep, or drift to resolve? The scanner
   compares each copy with `maintenance/assets.lock` and the installed plugin; only copies
   unchanged since their lock row are updated, adapted ones are reported with their diff.
8. **semantic-duplication** - Does this logic already exist elsewhere in a different shape?
   Also parameters no caller passes, single-implementation abstractions, pure wrappers.
   Evidence: both locations and a shared input with the same output. Report, no PR.

## Retired jobs

`dead-exports`, `test-flakiness` and `perf-quickwins` are retired (cooldown `off`) at the
2026-12-01 review, by the yield rule under *Sunset condition*. Yield of the last runs:
`dead-exports` 0 of 2 (2026-10-10, 2026-11-09), `test-flakiness` 0 of 2 (2026-10-17,
2026-11-22), `perf-quickwins` 0 of 1 (2026-10-24). The samples are small, so this is a
pause: the rows and open questions stay, and a cooldown brings a job back. The scanner
covers little of the first two here (`dead-exports` exits 3, `test-flakiness` scans only
the Bats suites), so most of their work was by hand. Data:
`docs/wiki/snapshots/2026-11-20-maintenance-cadence.md`.

## Notes on the pre-stages in this repository

`scripts/maintenance-scan.sh`, the two helpers it calls
(`scripts/maintenance-r-advisories.py`, `scripts/maintenance-new-deps.py`) and the two
detection scripts it sources (`scripts/maintenance-scan-update-automation.sh`,
`scripts/maintenance-scan-mutation.sh`) are vendored
from [fabiandistler/repo-maintenance](https://github.com/fabiandistler/repo-maintenance)
(`plugins/repo-maintenance/assets/`), and so are the invisible-character check
`scripts/maintenance-instruction-unicode.py` (same directory; `scripts/check_all.sh` runs it
as `instruction-unicode`, and its tests stay upstream in `tests/test_instruction_unicode.py`)
and the `check-file-tokens` prek hook (`scripts/hooks/check-file-tokens.sh`, from the
prek-hooks skill's references).
`vendor/repo-maintenance/lock.json` pins the upstream commit and each file's sha256 and
git mode. To update, run

```sh
python3 scripts/vendor_repo_maintenance.py --ref <commit>
```

and commit the vendored files and `vendor/repo-maintenance/LICENSE` together with the lock.
Scanner and hook fixes go upstream, then a re-vendor brings them here: the `vendor-lock` check in
`scripts/check_all.sh` fails on any local edit or mode change. `--check` compares the files
against the lock offline. It does not compare the lock against upstream, so after a merge
conflict in `lock.json`, re-vendor instead of hand-merging.

`deps-audit` owns updates to the files in `vendor/repo-maintenance/lock.json`.
When `asset-drift` lists those files, report them as "owned by the vendor lock".
Never run `update` or `copy` on them from `asset-drift`. Keep this job report-only
and leave `maintenance/assets.lock` absent.

These hooks skip the vendored files: `ruff-check`, `ruff-format` and `ty` skip the vendored
Python files (`ruff.toml`, `ty.toml`), and `shellcheck` and `shfmt` skip the scanner, the
two scripts it sources (`scripts/maintenance-scan-update-automation.sh`,
`scripts/maintenance-scan-mutation.sh`) and the token hook (`.pre-commit-config.yaml`). `trailing-whitespace` and `end-of-file-fixer`
still run on all of them, as they do upstream.

The scanner keys off `DESCRIPTION` (R) and `pyproject.toml` / `requirements.txt` (Python)
**at the repository root**, and this repo has none of them, at the root or below it.
`deps-audit` also lists pip requirement files at any depth (`requirements*.txt`,
`*.requirements.txt`, outside vendor and fixture directories). What each pre-stage covers
here:

- `deps-audit` exits 0 and finds one requirement file, `scripts/check_all.requirements.txt`.
  It prints `[skipped] no pyproject.toml or top-level requirements.txt -> outdated Python
  packages`, runs `pip-audit` on that file (`uvx pip-audit -r`; network), and checks that
  Renovate or Dependabot is configured. Outdated pins in that file stay a manual check (see
  the `deps-audit` row below).
- `dead-exports` exits 3 (`Nothing to scan.`).
- `test-flakiness` scans `test/`: this repo's Bats suites, without the vendored Bats
  libraries under `test/bats/`. The pytest files under `scripts/` and `skills/*/scripts/`
  are outside its reach.

The `[skipped]` outdated-package check and the `dead-exports` exit 3 mean "no tooling coverage", not
"nothing found". A run says so in the report and works through the analogue below by hand
instead of inventing findings.

The catalog-relevant analogues in this repository are:

| Job | What it means here |
|---|---|
| `deps-audit` | the pinned `rev:` values in `.pre-commit-config.yaml` and the pins in `scripts/check_all.requirements.txt` (prek, pytest, pyyaml, zizmor, ruff, habit-hooks, uv), and the release tags the `test/bats/` submodules are checked out at (Dependabot would move them to branch heads, so they stay manual). Also the two vendor locks, which only `deps-audit` notices going stale (the CI `vendor-lock` check is offline): `vendor/repo-maintenance/lock.json` (target: upstream `main`) and `.claude/vendor/mattpocock-skills/lock.json` (target: the newest release tag). Check them with `python3 scripts/vendor_repo_maintenance.py --check-upstream` and `python3 scripts/vendor_mattpocock_skills.py --check-upstream`: exit 0 `current`, exit 5 `behind` (both commits printed), exit 6 `ahead` (the target is an ancestor of the locked commit, as when the mattpocock lock sits past the newest tag for an in-progress skill the release lacks; no action, report it as "ahead, no action"), exit 1 upstream unreachable, ref unknown or locked commit missing upstream. A lock that is `behind` gets re-vendored at the printed upstream commit (`python3 scripts/vendor_repo_maintenance.py --ref <commit>`, or `python3 scripts/vendor_mattpocock_skills.py --ref <tag>`) and `scripts/check_all.sh` re-run; if a check then fails, the run reverts the re-vendor and puts the lock in the report instead. Exit 1 is reported as "not checked" with git's error, never as "current": the repo-maintenance upstream is private, so a session without read access to it cannot check that lock. Action tags are Dependabot's (`.github/dependabot.yml`), so a run should confirm that config still covers them rather than re-checking each tag by hand. Read each changelog from the upstream file on `raw.githubusercontent.com` (`https://raw.githubusercontent.com/<owner>/<repo>/<branch>/CHANGELOG.md`), which a cloud session can fetch (routine run of 2026-10-31: pytest, prek, ruff); its GitHub access may refuse third-party repositories ("GitHub access to this repository is not enabled for this session"), so do not depend on release pages. Only if the raw file cannot be read either, the report marks the update "risk unverified: changelog not readable in this session" instead of estimating a risk from the version number |
| `dead-exports` | skills present in `skills/` but not reachable via `skills.json`, a router, or `.claude-plugin/` |
| `test-flakiness` | the `pytest` fixture files under `skills/*/scripts/test_*.py` and the Bats suites `test/*.bats` |
| `asset-drift` | Run `python3 "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-assets.py" check --ci github` from the repo root. The only copy to assess is `.github/workflows/maintenance-gate.yml`, which reads `unknown` because it is adapted and has no lock row. Report its `diff -u` against the template, flag gate-weakening hunks and recommend which adaptations to keep. If the report mentions workflow security or lint, cite the gate header's reasons for their deliberate omission. List any paths in `vendor/repo-maintenance/lock.json` as "owned by the vendor lock" and leave their updates to `deps-audit`. |

## Backlog

Carried over from the 2026-09-28 `deps-audit` run (closed PR #412) when this catalog
replaced `ROOMBA.md`. Everything else from that catalog's backlog was discarded on purpose
and is recoverable from git history.

Empty: the one carry-over (unpinned `prek` in `ci.yml`) is resolved by
`scripts/check_all.requirements.txt`.

## Sunset condition

Review date 2026-12-01, then at every later review. A job's yield is counted per run: issues
filed from its report that a merged PR closed, plus its merged change PRs. A job whose last
three runs (all its runs, if it has fewer) yielded nothing is retired with the cooldown `off`.
The run records name each run's report and PR branch, so no extra tooling is needed. If every
job is retired, replace the plugin with a manual checklist and uninstall it.
