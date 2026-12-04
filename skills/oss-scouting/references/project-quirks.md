# Project quirks

Per-project deviations from the default procedure. Read the upstream
contribution policy before selecting an issue.

As of 2026-12-04, the repository links below point to the listed files.

- data.table uses numbered tests in [`inst/tests/tests.Rraw`](https://github.com/Rdatatable/data.table/blob/master/inst/tests/tests.Rraw).
  Its [contribution policy](https://github.com/Rdatatable/data.table/blob/master/.github/CONTRIBUTING.md)
  asks for a NEWS entry for substantive changes.
- Polars has a [Rust core](https://github.com/pola-rs/polars/blob/main/crates/polars-core/Cargo.toml).
  Select issues in the Python layer, docs, or tests unless the user requests Rust.
- Plumber keeps [testthat tests](https://github.com/rstudio/plumber/tree/main/tests/testthat)
  and a [NEWS file](https://github.com/rstudio/plumber/blob/main/NEWS.md).
- FastAPI configures [pytest](https://github.com/fastapi/fastapi/blob/master/pyproject.toml).
  Its [contributor guide](https://github.com/fastapi/fastapi/blob/master/docs/en/docs/contributing.md)
  covers documentation and translations.
