# Toolchains per language

Re-verify the versions below before each real run; `ruff` in particular moves fast.

## Contents

- [Detect](#detect)
- [Scaffold](#scaffold-prd-item-1)
- [Commands](#commands--the-check-vocabulary-for-prd-items)
- [CI](#ci-prd-item-2--cish-plus-one-forge-file)

## Detect

- **Python**
  - Marker: `pyproject.toml`
  - Required on PATH: `uv`
  - Install line if missing: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **R**
  - Marker: `DESCRIPTION`
  - Required on PATH: `R`, `Rscript`
  - Install line if missing: system R ≥ 4.1; packages come via renv in scaffold
- **bash**
  - Marker: `*.sh` with `#!/usr/bin/env bash`
  - Required on PATH: `bats`, `shellcheck`, `shfmt`
  - Install line if missing: `apt install bats shellcheck shfmt` (or brew)

## Scaffold (prd item 1)

### Python — uv 0.12 · pytest 9 · ruff 0.16 · ty 0.0.x

```
uv init --package <name> && cd <name>
```

<!-- python-project-baseline:start -->
**New project baseline**: when setting up a new Python project with uv, add this dev group and config without asking:

```sh
uv add --dev ruff ty pytest pytest-cov pip-audit
```

```toml
[tool.ruff.lint]
extend-select = ["S", "DTZ", "C901", "PLR0913", "PLR0915"]

[tool.ruff.lint.mccabe]
max-complexity = 12

[tool.ruff.lint.pylint]
max-args = 6
max-statements = 60

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "PLR0913"]

[tool.coverage.run]
branch = true

[tool.uv]
exclude-newer = "7 days"
```

Why (keep this list when trimming the rule; the non-obvious choices get undone without it):
- `extend-select`, never `select`: at ruff 0.17.7 the default set (407 rules) covers all of `UP` and `B`, which catch patterns such as `typing.List`. Of `DTZ` it keeps only `DTZ002`–`DTZ004` (`datetime.today()`, `datetime.utcnow()`, `datetime.utcfromtimestamp()`); since 0.17 a naive `datetime.now()` passes. `select` would replace that default.
- `DTZ` is selected explicitly, so naive datetimes (`datetime.now()` without `tz`, `strptime` without `%z`) fail again as they did before ruff 0.17. Fix a finding with a timezone-aware call (`datetime.now(tz=UTC)`); suppress one only with a comment that says why.
- `S` adds the bandit rules, so bandit itself is not needed. The default has only 3 of them. The hardcoded-secret rules (S105–S107) match on variable names, so a real key under an innocent name still gets through. Keep reviewing secrets by eye. `S101` flags `assert`, which pytest tests are made of, hence the `tests/**` ignore.
- `C901`, `PLR0913` and `PLR0915` gate function complexity, parameter count and length. Ruff's default set has none of them, and a user-level ruff config stops applying once the project has its own `[tool.ruff]`, so the thresholds live here and CI uses the same ones. `C901` counts branch paths (cyclomatic); ruff has no cognitive-complexity rule. Tests take fixtures as parameters, hence `PLR0913` in the `tests/**` ignore.
- `branch = true` shows untested error paths that happy-path code skips.
- `pip-audit` finds known vulnerabilities in dependencies.
- `exclude-newer = "7 days"` is a dependency cooldown: the resolver ignores uploads younger than a week, so a malicious release is usually yanked before it can land. It belongs in `pyproject.toml` because cloud sessions never read a user-level `uv.toml`. Relative durations need uv ≥ 0.9.17 (≥ 0.9.25 for the per-package `false` in `--exclude-newer-package`; check `uv --version` first). Leave the line out on an older uv, which fails to parse it. When a fix needs a package newer than that, opt that one package out: `uv lock --exclude-newer-package "<package>=false"`.
- `ty` is the type checker. It is still beta. If it breaks on a library it does not yet support, fall back to `mypy` with `[tool.mypy] strict = true`.
<!-- python-project-baseline:end -->

```
uv lock && uv sync
```

Strict opt-in (only if the team asks for it; noisy on throwaway PoC code):
```
[tool.ruff.lint]
extend-select = ["S", "PL", "ANN"]

[tool.ruff.lint.flake8-annotations]
allow-star-arg-any = true  # Any on *args/**kwargs only; ANN401 still flags it elsewhere

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "ANN", "PLR2004"]
```

Dependency hygiene (opt-in, not baseline): `uv add --dev deptry && uv run deptry .` finds unused, missing and transitive imports. Run it in the full gate or CI rather than on every commit: it needs the project environment installed. Secret scanning belongs in the commit hook, not this loop; see the [repo-maintenance plugin’s `prek-hooks` skill](https://github.com/fabiandistler/repo-maintenance/blob/main/plugins/repo-maintenance/skills/prek-hooks/SKILL.md).

### R — renv 1.2 · testthat 3e · lintr 3.4 · air 0.11 · devtools

```
Rscript -e 'usethis::create_package("."); usethis::use_testthat(3); usethis::use_mit_license()'
Rscript -e 'renv::init()'
Rscript -e 'renv::install(c("testthat","lintr","devtools")); renv::snapshot()'
```
`.lintr` at repo root with defaults; `air` for formatting (`air format .`). No static type checker exists for R — skip.

### bash — bats-core 1.13 · shellcheck 0.11 · shfmt 3.13

```
mkdir -p src test/test_helper
git submodule add https://github.com/bats-core/bats-support test/test_helper/bats-support
git submodule add https://github.com/bats-core/bats-assert  test/test_helper/bats-assert
```

## Commands — the `check` vocabulary for prd items

- **Python**
  - test: `uv run pytest -q`
  - test one: `uv run pytest tests/test_x.py -q`
  - lint: `uv run ruff check . && uv run ruff format --check .`
  - typecheck: `uv run ty check`
  - full gate: all of the above
- **R**
  - test: `Rscript -e 'testthat::test_local(reporter = "llm")'`
  - test one: `Rscript -e 'testthat::test_file("tests/testthat/test-x.R")'`
  - lint: `Rscript -e 'lintr::lint_package()'` + `air format --check .`
  - typecheck: —
  - full gate: `Rscript -e 'devtools::check(error_on = "warning")'`
- **bash**
  - test: `bats --recursive test/`
  - test one: `bats test/x.bats`
  - lint: `shellcheck -x src/*.sh && shfmt -d -i 2 -ci .`
  - typecheck: —
  - full gate: all of the above

`testthat::LlmReporter` (3.3+) emits agent-readable failure output — use it in the loop, not the default reporter. Select it by its short name `"llm"`: testthat appends `Reporter` itself, so `"LlmReporter"` aborts with "Cannot find test reporter".

## CI (prd item 2) — `ci.sh` plus one forge file

`ci.sh` at the repo root holds everything CI runs, so it runs the same locally; item 2's `check` is `bash ci.sh`. It starts with `set -euo pipefail`, then:

| Language | Setup | Then |
|---|---|---|
| Python | `uv sync --locked` | the **full gate** entry |
| R | `Rscript -e 'if (!requireNamespace("renv", quietly = TRUE)) install.packages("renv", repos = "https://cloud.r-project.org"); renv::restore(prompt = FALSE)'` | the **full gate** entry |
| bash | — | the **full gate** entry |

The forge file (forge detected from `origin`, see `SKILL.md`) only provides the interpreter, then runs `bash ci.sh`. Runs on push to `main` and on pull requests; changes under `plans/` alone trigger nothing.

- **GitHub** — `.github/workflows/ci.yml`, `on: pull_request` + `push` to `main`, `paths-ignore: ["plans/**"]`. Python: `astral-sh/setup-uv`; R: `r-lib/actions/setup-r`; bash: `apt install` line from Detect.
- **Azure DevOps** — `azure-pipelines.yml`, `pool: vmImage: ubuntu-latest`, `trigger: branches: include: [main]`, `paths: exclude: [plans/*]`. Python: `UsePythonVersion@0` then `pip install uv`; R: `sudo apt-get install -y r-base` (no cache); bash: `apt install` line from Detect. A `pr:` block has no effect on Azure Repos: PR validation is a branch policy. Creating the pipeline from the file and adding *Build validation* to `main`'s branch policy are human steps: Phase 1 writes both into `SPEC.md`'s `## Definition of Done`, which the loop copies into the PR body.
