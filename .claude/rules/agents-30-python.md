---
paths:
  - "**/*.py"
  - "**/pyproject.toml"
  - "**/uv.lock"
managed-by: fabiandistler/agents build_project_claude.py
---

## Python

- Use uv for Python package development.
- Use ruff for Python formatting and linting.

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
- `extend-select`, never `select`: at ruff 0.17.8 the default set (407 rules) covers most of `UP` and `B`, which catch patterns such as `typing.List`, but not `B904` (`raise` without `from`) or `B905` (`zip()` without `strict=`). Of `DTZ` it keeps only `DTZ002`–`DTZ004` (`datetime.today()`, `datetime.utcnow()`, `datetime.utcfromtimestamp()`); since 0.17 a naive `datetime.now()` passes. `select` would replace that default.
- `DTZ` is selected explicitly, so naive datetimes (`datetime.now()` without `tz`, `strptime` without `%z`) fail again as they did before ruff 0.17. Fix a finding with a timezone-aware call (`datetime.now(tz=UTC)`); suppress one only with a comment that says why.
- `S` adds the bandit rules, so bandit itself is not needed. The default has only 3 of them. The hardcoded-secret rules (S105–S107) match on variable names, so a real key under an innocent name still gets through. Keep reviewing secrets by eye. `S101` flags `assert`, which pytest tests are made of, hence the `tests/**` ignore.
- `C901`, `PLR0913` and `PLR0915` gate function complexity, parameter count and length. Ruff's default set has none of them, and a user-level ruff config stops applying once the project has its own `[tool.ruff]`, so the thresholds live here and CI uses the same ones. `C901` counts branch paths (cyclomatic); ruff has no cognitive-complexity rule. Tests take fixtures as parameters, hence `PLR0913` in the `tests/**` ignore.
- `branch = true` shows untested error paths that happy-path code skips.
- `pip-audit` finds known vulnerabilities in dependencies.
- `exclude-newer = "7 days"` is a dependency cooldown: the resolver ignores uploads younger than a week, so a malicious release is usually yanked before it can land. It belongs in `pyproject.toml` because cloud sessions never read a user-level `uv.toml`. Relative durations need uv ≥ 0.9.17 (≥ 0.9.25 for the per-package `false` in `--exclude-newer-package`; check `uv --version` first). Leave the line out on an older uv, which fails to parse it. When a fix needs a package newer than that, opt that one package out: `uv lock --exclude-newer-package "<package>=false"`.
- `ty` is the type checker, stable since 1.0.0. If it breaks on a library it does not yet support, fall back to `mypy` with `[tool.mypy] strict = true`.
<!-- python-project-baseline:end -->
