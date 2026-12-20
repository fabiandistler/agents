# deps-audit - 2026-12-19

Result: **5 tool updates available (all tested together; they pass once two ruff version
claims move to 0.17.8), 0 advisories, the repo-maintenance lock `behind` and not
re-vendored: the re-vendor is 437 diff lines and fails one Bats test.** 2 findings need an
issue (below). Both findings of the 2026-12-06 report are resolved on `main`: the vendor
script now lists the scanner's sibling scripts (`scripts/vendor_repo_maintenance.py:67-70`),
and the six pins it named were bumped.

## Scope and coverage

`scripts/maintenance-scan.sh deps-audit` (vendored copy at `2151910`) prints `[skipped]`
for the R and Python package audit: this repo has no `DESCRIPTION`, `pyproject.toml` or
`requirements.txt` at the root. That means no tooling coverage from the vendored scanner,
not "nothing found"; the list below comes from the manual analogues named in
`MAINTENANCE.md`. The upstream scanner at `300022c` (tried during the re-vendor test, then
reverted) also audits `scripts/check_all.requirements.txt` and printed
`pip-audit: no known vulnerabilities in scripts/check_all.requirements.txt`.

Dependabot (`.github/dependabot.yml`) still covers `github-actions`, weekly. Its newest
update runs ended `success`: 49646847294 (`github_actions`, 2026-12-15) and the dependency
graph runs 49788873562 (2026-12-16) and 49271186681 (2026-12-14). Action tags are not
re-checked here.

Versions were read from PyPI and `git ls-remote --tags` on 2026-12-19; changelogs from the
upstream files on raw.githubusercontent.com (`astral-sh/ruff` `CHANGELOG.md`,
`astral-sh/uv` `CHANGELOG.md`, `astral-sh/ty` `CHANGELOG.md`, `koalaman/shellcheck`
`CHANGELOG.md`, `yaml/pyyaml` `CHANGES`).

How the updates were tested: all five bumps applied at once
(`scripts/check_all.requirements.txt` in a scratch venv, revs in `.pre-commit-config.yaml`),
then `scripts/check_all.sh`: 31 PASS, 1 FAIL (`pytest`:
`scripts/test_ruff_default_claims.py::test_baseline_claim_names_pinned_ruff_version`,
`'0.17.7' == '0.17.8'`). With the claim `at ruff 0.17.7` / `At ruff 0.17.7` changed to
0.17.8 in its four copies (`instructions/30-python.md:41`, `.claude/rules/agents-30-python.md`,
`skills/poc-spec-loop/references/toolchains.md`, `.pre-commit-config.yaml:32`):
32 PASS. The working tree was restored afterwards; nothing is bumped in this PR.

## Updates

| Pin | Current | Latest (released) | Risk | Decision |
|---|---|---|---|---|
| `prek` | 0.6.1 | same | none | current |
| `pytest` | 9.2.0 | same | none | current |
| `habit-hooks[python]` | 1.5.0 | same | none | current |
| `zizmor` | 1.33.1 | same | none | current |
| `pyyaml` | 6.0.4 | 6.0.5 (2026-12-15) | risk unverified: changelog not readable in this session (`CHANGES` on `main` has no entry after 6.0.2). Tested: `frontmatter`, `pytest`, `bats` pass | upgrade after the 7-day cooldown (from 2026-12-22), low priority |
| `ruff` (requirements and ruff hook, kept equal per `scripts/test_habit_on_stop.py`) | 0.17.7 / v0.17.7 | 0.17.8 (2026-12-17) | low, tested. The changelog's default-set change (24 rules added, 8 dropped, the `security` category removed) is listed under *Preview features*: `ruff check --isolated --show-settings` enables 407 rules at both 0.17.7 and 0.17.8, differing only in two renamed rules (`C413`, `C419`). The test-enforced claim `at ruff 0.17.7 the default set (407 rules)` needs the new version string, the count stays | upgrade after the cooldown (from 2026-12-24), together with the four claim copies |
| `uv` (`scripts/check_all.requirements.txt`; also `pip install uv==0.13.10` at `.github/workflows/ci.yml:71`, which no test keeps equal) | 0.13.10 | 0.14.0 (2026-12-17) | medium on paper, tested locally (the prek hook builds and `scripts/test_hook_uv_pin.py` pass). 0.14.0 lists 23 breaking changes; `git grep` finds none of the touched surfaces here (`UV_NO_BUILD*`, `UV_NO_BINARY*`, `UV_LOCKED`, `UV_FROZEN`, `uv.lock`, `native-tls`, global `--isolated`, `uv venv --system`). The CI job `uv run --python 3.9 --no-project` (`ci.yml:74`) was not run locally: it downloads Python from a host this session cannot reach | upgrade after the cooldown (from 2026-12-24); bump `ci.yml:71` in the same commit and let CI run the 3.9 job |
| `ty-pre-commit` | v1.3.0 | v1.5.0 (2026-12-17) | low, tested: 1.4.0 and 1.5.0 are bug fixes, performance work and an opt-in `non-exhaustive-match` rule; no breaking entry applies. `ty` hook passes | upgrade: v1.4.0 now, v1.5.0 after 2026-12-24 |
| `shellcheck-py` | v0.11.0.1-1 | v0.12.0.1 (PyPI 2026-12-16) | low, tested: shellcheck 0.12.0 adds SC2336-SC2341 and SC3426 and widens SC2115/SC2312/SC2236; `shellcheck` passes on every hooked script with no new warning | upgrade after the cooldown (from 2026-12-23) |
| `pre-commit-hooks`, `pre-commit-shfmt`, `gitleaks` hooks | v6.0.0, v3.15.0-1, v8.30.1 | same | none | current |
| `test/bats/*` submodules | core v1.14.0, assert v2.2.4, support v0.3.0 | same | none | current |

## Vendor locks

| Lock | `--check-upstream` | Action |
|---|---|---|
| `vendor/repo-maintenance/lock.json` | exit 5, `behind`: locked `2151910`, upstream `main` `300022c` | **Not re-vendored.** `python3 scripts/vendor_repo_maintenance.py --ref 300022c...` rewrites four scripts and the lock: 278 insertions, 159 deletions, over this job's 300-line budget. With it, `scripts/check_all.sh` fails `bats` (`test/maintenance_scan.bats` test 10): upstream 9cbc8ed changed the skip line to `requirements*.txt`, and `test/maintenance_scan.bats:106` asserts the old `requirements.txt` wording. Reverted per `MAINTENANCE.md`. See finding 2 |
| `.claude/vendor/mattpocock-skills/lock.json` | exit 6, `ahead`: locked `4ae2317`, tag v1.3.2 `d1478fc` | ahead, no action |

## Findings

### 1. Five check-tool pins are behind; the ruff bump needs its version claims moved

- Where: `scripts/check_all.requirements.txt` (`pyyaml==6.0.4`, `ruff==0.17.7`,
  `uv==0.13.10`), `.pre-commit-config.yaml` (ruff `v0.17.7`, ty `v1.3.0`, shellcheck-py
  `v0.11.0.1-1`), `.github/workflows/ci.yml:71` (`uv==0.13.10`).
- Evidence: table above, all tested together against this repo; the only failure is
  `scripts/test_ruff_default_claims.py:30`, fixed by moving the four claim copies to 0.17.8.
- Proposal: one dependency PR from 2026-12-24 (the last release leaves its cooldown then):
  bump all pins, keep both ruff pins and both uv pins equal, move the four
  `at ruff 0.17.7` claims to 0.17.8 (the 407 count stays). Consider a test that keeps
  `ci.yml`'s uv pin equal to the requirements pin, as `scripts/test_habit_on_stop.py` does
  for ruff.

### 2. The repo-maintenance lock is behind and its re-vendor fails a local Bats test

- Where: `vendor/repo-maintenance/lock.json` (locked `2151910`), `test/maintenance_scan.bats:106`.
- Evidence: `--check-upstream` exit 5; the re-vendor at `300022c` is 437 diff lines and
  fails `deps-audit skips the package audit and recommends Dependabot or Renovate`
  because the upstream scanner now prints
  `[skipped] no DESCRIPTION, pyproject.toml or requirements*.txt -> R and Python package audit`.
  All other checks pass with it. The new scanner also audits
  `scripts/check_all.requirements.txt` with `pip-audit`, closing part of this job's
  coverage gap.
- Proposal: re-vendor at `300022c` or later in its own PR and update the assertion at
  `test/maintenance_scan.bats:106` to the `requirements*.txt` wording in the same commit.
  Then update the "What each pre-stage covers here" list in `MAINTENANCE.md`: `deps-audit`
  no longer only checks Renovate and Dependabot.

## No issue needed

- `issue_comment` workflows without `author_association` (jobs.md one-off check):
  `.github/workflows/issue-triage.yml`, `factory-issue-triage.yml`. Unchanged since the
  2026-12-06 report: leave as is.

## Advisories

None found. `pip-audit` (upstream scanner at `300022c`) reports no known vulnerabilities in
`scripts/check_all.requirements.txt`; no advisory database covers the hook revs.

## Baseline

`scripts/check_all.sh`, 32 PASS, 0 failed, 0 missing, before the run (hook run by hand as
`MAINTENANCE.md` describes; gitleaks built, no `SKIP`). With all bumps: 31 PASS, 1 FAIL
(`pytest`), 32 PASS after the claim update. With the re-vendor: 31 PASS, 1 FAIL (`bats`).
Both reverted. With this report and run record: 32 PASS.
