# deps-audit - 2026-12-06

Result: **6 tool updates available (all tested together, 5 pass unchanged, shfmt reformats
3 files), 0 advisories, the repo-maintenance lock `behind` but not re-vendored: the
re-vendor breaks the scanner.** 2 findings need an issue (below). No tooling coverage from
the scanner; the list comes from the manual analogues named in `MAINTENANCE.md`.

## Scope and coverage

`scripts/maintenance-scan.sh deps-audit` (vendored copy at `ae6be8c`) prints `[skipped]`
for the R and Python package audit: this repo has no `DESCRIPTION`, `pyproject.toml` or
`requirements.txt`. That means no tooling coverage, not "nothing found". Its Dependabot
update-run check printed no `[finding]`: the newest completed Dependabot update runs
(46748769253, 2026-12-01; 45487358114, 2026-11-24; 44176005406, 2026-11-17) all ended
`success`. Dependabot (`.github/dependabot.yml`) still covers `github-actions`, weekly,
grouped; action tags are not re-checked here.

Versions were read from PyPI and `git ls-remote --tags` on 2026-12-06; changelogs from the
upstream files on raw.githubusercontent.com (`j178/prek` `CHANGELOG.md`,
`astral-sh/ruff` `CHANGELOG.md`, `astral-sh/ty` `CHANGELOG.md`,
`zizmorcore/zizmor` `docs/release-notes.md`, `mvdan/sh` `CHANGELOG.md`, `yaml/pyyaml`
`CHANGES`).

How the updates were tested: all six bumps applied at once (`scripts/check_all.requirements.txt`
in a scratch venv, revs in `.pre-commit-config.yaml`), then `scripts/check_all.sh`:
31 PASS, 1 FAIL (`prek`: only the `shfmt` hook, "files were modified by this hook").
The working tree was restored afterwards; nothing is bumped in this PR.

## Updates

| Pin | Current | Latest (released) | Risk | Decision |
|---|---|---|---|---|
| `prek` (`scripts/check_all.requirements.txt`) | 0.5.10 | 0.6.0 (2026-12-01) | low, tested. Breaking entries: `prek run <hooks> --hook-stage` exits 1 when no named hook matches the stage (#3105); `prek update --repo` validates every repo first (#3106); a non-empty `SSL_CERT_FILE`/`SSL_CERT_DIR` now makes prek trust only that bundle (#2964). `git grep` finds `--hook-stage commit-msg` only without hook names (`scripts/check_commit_msg.py:49`) and no `--repo`. The cloud session sets `SSL_CERT_FILE` to the proxy bundle; hook installs still worked. A local setup that points `SSL_CERT_FILE` at a private-CA-only file would break | upgrade after the 7-day cooldown (from 2026-12-08) |
| `pytest` | 9.2.0 | same | none | current |
| `pyyaml` | 6.0.3 | 6.0.4 (2026-11-20) | risk unverified: changelog not readable in this session (`CHANGES` on `main` has no entry after 6.0.2). Tested: `frontmatter`, `pytest`, `bats` pass | upgrade, low priority |
| `ruff` (requirements and ruff hook, kept equal per `scripts/test_habit_on_stop.py`) | 0.17.3 / v0.17.3 | 0.17.6 (2026-11-19) | low, tested: 0.17.4-0.17.6 are bug fixes, preview rules and rule changes. Two touch the default set: `F823` false-negative fix and `F841` ignoring `__traceback_hide__`; `ruff check` and `ruff format` pass unchanged | upgrade now (second report in a row) |
| `zizmor` | 1.32.0 | 1.33.1 (2026-11-22) | low, tested: 1.33.0 adds the `dangerous-checkout` audit; the `zizmor` check passes with it (no new finding) | upgrade now |
| `habit-hooks[python]` | 1.5.0 | same | none | current |
| `ty-pre-commit` | v0.0.95 | v1.2.0 (2026-12-05) | medium on paper, tested: 1.0.0 is the first stable release with a new generics solver and return-type inference; under the new versioning policy minor releases may add type errors. `ty` hook passes on v1.2.0. v1.0.0 leaves the 7-day cooldown on 2026-12-08, v1.2.0 on 2026-12-12 | upgrade after the cooldown (second report in a row) |
| `pre-commit-shfmt` | v3.14.1-1 | v3.15.0-1 (2026-12-01) | low, tested: formatter fixes for indentation, spacing and semicolons (#811, #953, #1015, #1148, #1445, #1457). It rewrites 3 files: `scripts/check_all.sh:305` (adds `;` before `fi`), `test/install_git_hook.bats` (4 continuation lines indented), `test/install_instructions.bats:61` (space before `)`). Formatting only | upgrade after the cooldown, with the 3 reformatted files in the same commit |
| `shellcheck-py`, `pre-commit-hooks`, `gitleaks` hooks | v0.11.0.1-1, v6.0.0, v8.30.1 | same | none | current |
| `test/bats/*` submodules | core v1.14.0, assert v2.2.4, support v0.3.0 | same | none | current |

## Vendor locks

| Lock | `--check-upstream` | Action |
|---|---|---|
| `vendor/repo-maintenance/lock.json` | exit 5, `behind`: locked `ae6be8c`, upstream `main` `bec896e` | **Not re-vendored.** `python3 scripts/vendor_repo_maintenance.py --ref bec896e...` rewrites only `scripts/maintenance-scan.sh`, which now sources `maintenance-scan-update-automation.sh` (deps-audit) and `maintenance-scan-mutation.sh` (mutation-survivors) from its own directory (upstream 367b438, d5e4c21). Neither is in `VENDORED`, so the scanner exits 3 on `deps-audit`; `scripts/check_all.sh` then fails `bats` (tests 225, 226: `No such file or directory`). Reverted per `MAINTENANCE.md`. See finding 1 |
| `.claude/vendor/mattpocock-skills/lock.json` | exit 6, `ahead`: locked `4ae2317`, tag v1.3.2 `d1478fc` | ahead, no action |

## Findings

### 1. The repo-maintenance re-vendor misses the scanner's new sibling scripts

- Where: `scripts/vendor_repo_maintenance.py:61-71` (`VENDORED`).
- Evidence: upstream `bec896e` moved the update-automation detection into
  `plugins/repo-maintenance/assets/maintenance-scan-update-automation.sh` (367b438) and
  added `maintenance-scan-mutation.sh` (d5e4c21); `maintenance-scan.sh:74-75` sources both
  via `SCRIPT_DIR`. A re-vendor copies only the five listed files, so
  `scripts/maintenance-scan.sh deps-audit` prints
  `scripts/maintenance-scan-update-automation.sh: No such file or directory` and exits 3,
  and `bats` fails tests 225 and 226. Until fixed, the lock stays `behind` and every
  `deps-audit` run reverts the re-vendor.
- Proposal: add both scripts to `VENDORED` (and to `.gitattributes` as
  `linguist-vendored`, which `scripts/test_gitattributes.py` checks), add them to the
  `shellcheck`/`shfmt` excludes in `.pre-commit-config.yaml` like the scanner, then
  re-vendor at `bec896e` or later. Check whether the Bats-test exemption comment the
  shell-script rule asks for is already in the upstream files.

### 2. Six check-tool pins are behind (ruff and ty for the second report)

- Where: `scripts/check_all.requirements.txt` (`prek==0.5.10`, `pyyaml==6.0.3`,
  `ruff==0.17.3`, `zizmor==1.32.0`), `.pre-commit-config.yaml` (ruff `v0.17.3`, ty
  `v0.0.95`, shfmt `v3.14.1-1`).
- Evidence: table above, all tested together against this repo. ruff and ty were "upgrade
  now" in the 2026-11-15 report and were not bumped (prek and pytest were).
- Proposal: one dependency PR, after 2026-12-08 for the releases still inside the 7-day
  cooldown: bump all pins, keep both ruff pins equal, commit the 3 shfmt-reformatted files
  with the shfmt bump. Or let Dependabot own them (a `pip` entry for `scripts/` and a
  `pre-commit` ecosystem entry), so this job stops carrying plain update work.

## No issue needed

- `issue_comment` workflows without `author_association` (jobs.md one-off check):
  `.github/workflows/issue-triage.yml`, `factory-issue-triage.yml`. Unchanged since the
  2026-11-15 report: the pair accepts only the issue's reporter on a `needs-info` issue and
  lets only issues by people with write access reach the model
  (`scripts/issue_triage_policy.py`). Leave as is.

## Advisories

None found. No advisory database covers the pinned tools here; none was queried beyond
the changelogs above.

## Baseline

`scripts/check_all.sh`, 32 PASS, 0 failed, 0 missing, before the run (hook run by hand as
`MAINTENANCE.md` describes; gitleaks built, no `SKIP`). With the re-vendor: 31 PASS,
1 FAIL (`bats`), so it was reverted. After the revert, with this report and run record: 32 PASS.
