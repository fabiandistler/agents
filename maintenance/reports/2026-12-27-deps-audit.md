# deps-audit - 2026-12-27

Result: **0 advisories, 0 findings that need an issue. The repo-maintenance vendor lock was
`behind` and is re-vendored in this PR (46 diff lines, `scripts/check_all.sh` green).** One
new release, `prek` 0.6.2, is still inside the 7-day dependency wait. Both findings of the
2026-12-19 report are resolved on `main`: the five check-tool pins and the four
`at ruff 0.17.8` claims were bumped, and the lock moved past `300022c`.

## Scope and coverage

`scripts/maintenance-scan.sh deps-audit` (vendored copy at `e28622f`) exited 0. It printed
`[skipped] no pyproject.toml or top-level requirements.txt -> outdated Python packages`
(no tooling coverage for outdated pins, not "nothing found"; the table below comes from the
manual analogues in `MAINTENANCE.md`) and
`pip-audit: no known vulnerabilities in scripts/check_all.requirements.txt`.

Dependabot (`.github/dependabot.yml`) still covers `github-actions`, weekly. The scanner's
Dependabot check passed. Its newest runs ended `success`: 51169275304
(`dependabot-updates`, 2026-12-22) and the dependency graph runs 51732653393 (2026-12-25)
and 51559233210 (2026-12-24). Action tags are not re-checked here.

Versions were read from the PyPI JSON API and `git ls-remote --tags` on 2026-12-27. The
prek changelog was read from `raw.githubusercontent.com/j178/prek/master/CHANGELOG.md`.

## Updates

| Pin | Current | Latest (released) | Risk | Decision |
|---|---|---|---|---|
| `prek` | 0.6.1 | 0.6.2 (2026-12-21) | low: the changelog lists a new JSON parser behind `check-json` / `pretty-format-json`, stricter `validate-config`, bug fixes; no breaking entry | inside the 7-day wait (`instructions/30-python.md:47`), eligible from 2026-12-28; no finding, no issue |
| `pytest`, `pyyaml`, `ruff`, `uv`, `zizmor` | 9.2.0, 6.0.5, 0.17.8, 0.14.0, 1.33.1 | same | none | current |
| `habit-hooks[python]` | 1.5.0 | same | none | current |
| hook revs: `pre-commit-hooks`, `ruff-pre-commit`, `ty-pre-commit`, `shellcheck-py`, `pre-commit-shfmt`, `gitleaks` | v6.0.0, v0.17.8, v1.5.0, v0.12.0.1, v3.15.0-1, v8.30.1 | same | none | current |
| `test/bats/*` submodules | core v1.14.0, assert v2.2.4, support v0.3.0 | same release tags. bats-assert also has `v2.2.5-0` (tagged 2026-12-21), a SemVer pre-release, not a release | none | current |

`.github/workflows/ci.yml:71` now installs the uv pin from `scripts/check_all.requirements.txt`,
so the second uv pin from the 2026-12-19 report is gone.

## Vendor locks

| Lock | `--check-upstream` | Action |
|---|---|---|
| `vendor/repo-maintenance/lock.json` | exit 5, `behind`: locked `e28622f`, upstream `main` `6689b67` | **Re-vendored in this PR** with `python3 scripts/vendor_repo_maintenance.py --ref 6689b67d4b63e4664863ab68c3c5f79399ca56ad`: `scripts/maintenance-scan-update-automation.sh` (new `ci_audit_check`, which reads the scheduled `maintenance-deps-audit` run through REST instead of `gh run list`; this repo has no `uv.lock`, so the path does not run here), a docstring line in `scripts/maintenance-instruction-unicode.py`, and the lock. 37 insertions, 9 deletions. `scripts/check_all.sh`: 31 PASS afterwards |
| `.claude/vendor/mattpocock-skills/lock.json` | exit 6, `ahead`: locked `4ae2317`, tag v1.3.2 `d1478fc` | ahead, no action |

## Advisories

None. `pip-audit` reports no known vulnerabilities in `scripts/check_all.requirements.txt`;
no advisory database covers the hook revs.

## No issue needed

- `prek` 0.6.2: inside the dependency wait, see the table. The next run of this job
  proposes it again.
- `issue_comment` workflows without `author_association` (jobs.md one-off check):
  `.github/workflows/issue-triage.yml`, `factory-issue-triage.yml`. Unchanged since the
  2026-12-06 report: leave as is.

## Baseline

`scripts/check_all.sh`, 31 PASS, 0 failed, 0 missing, before the run (hook run by hand as
`MAINTENANCE.md` describes; gitleaks built, no `SKIP`). `check_all.sh --list` names 31
checks; the 2026-12-19 report counted 32. After the re-vendor: 31 PASS, 0 failed, 0 missing.
