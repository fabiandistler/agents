# asset-drift - 2026-11-29

Job: `asset-drift` (score inf, never run, cooldown 30d). Baseline `scripts/check_all.sh`
(`SKIP=gitleaks`, the gitleaks hook cannot build in this session): 0 failed, 0 missing.
Started from `main` at `1445244`. Scanner:
`maintenance-assets.py check --ci github` -> 6 for `update`/`append-jobs`, 8 to report.

Output is a report: `MAINTENANCE.md` ("Notes on the pre-stages") keeps `asset-drift`
report-only and `maintenance/assets.lock` absent, because `vendor/repo-maintenance/lock.json`
owns the vendored files. No `update` or `copy` was applied.

## Owned by the vendor lock (5 `unlocked`, no action)

`scripts/maintenance-scan.sh`, `scripts/maintenance-new-deps.py`,
`scripts/maintenance-r-advisories.py`, `scripts/maintenance-instruction-unicode.py` and
`scripts/hooks/check-file-tokens.sh` match the plugin; they read `unlocked` only because
the repo has no `assets.lock`. `deps-audit` owns their updates.

## `.github/workflows/maintenance-gate.yml` (`unknown`)

Differs from `assets/ci/github-maintenance-gate.yml`: this repo keeps only the `secrets`
job and says why in its header; the template's other jobs and the `branches: [main,
master]` push trigger are not here. Recommendation: keep the adaptation.

Gate-weakening hunks (jobs dropped from the copy; the `pull_request` trigger and the
`secrets` job are intact, no `continue-on-error`, `|| true` or flag change):

- `workflow-security` dropped. Covered: `ci.yml` runs the `zizmor` check of
  `scripts/check_all.sh` on `pull_request` (`ci.yml:5,28`), and `check_all.sh` passed above.
- `instruction-unicode` dropped. Covered: `check_all.sh` runs `instruction-unicode`, same
  `ci.yml` step.
- `python-lint` dropped. Covered: ruff runs as the `prek` hook in `check_all.sh`; the
  template job is gated on `pyproject.toml`/`requirements.txt`, which the repo lacks.
- `r-lint` dropped: the repo has no `DESCRIPTION`.

Recommendation for each: keep the adaptation. The plugin's version would add jobs that
never run here or that duplicate `check_all.sh`.

## Hook config vs. prek-hooks fragments

- `missing-hook`: `check-shebang-scripts-are-executable` and
  `check-executables-have-shebangs` (fragment `base-compat.yaml`) are not in
  `.pre-commit-config.yaml`. The repo has ~100 shell scripts; ruff's `EXE` rules cover
  Python files only. Recommendation: add both hooks (issue filed), or record why not.
- `changed-hook` `ty`: the repo adds `additional_dependencies: ["pyyaml>=6", "pytest"]`
  (`.pre-commit-config.yaml:45-48`), needed because there is no `pyproject.toml`. Keep.
- `changed-hook` `shellcheck`, `shfmt`: the repo adds `language_version: "3.12"` and an
  `exclude` for vendored files (`.pre-commit-config.yaml:61-68`, `83-87`); shellcheck has a
  second stanza for the wizard copy. Keep; the comments there give the reasons.

## Catalog vs. template

- `missing-job` `semantic-duplication`: the repo's job table has 7 jobs, the template 8.
  The repo never retired it (no `off` row), so the catalog is behind. Recommendation: run
  `append-jobs` in a normal PR (issue filed).
- `changed-job` `asset-drift`: output `Report` here, `PR or report` in the template. On
  purpose (vendor-lock note above). Keep.
- `changed-question` `deps-audit`: the repo's question text names its own analogues. Keep.
