# semantic-duplication - 2026-12-05

Baseline before: `scripts/check_all.sh` -> 0 failed, 0 missing (29 checks PASS, including
pytest, prek with gitleaks, bats). After the run only this report and the run record are
added, so the status is unchanged.

**Scope.** The job has never run, so the scope is every function added or changed since the
catalog's bootstrap (2026-09-28): `git log --since=2026-09-28 --name-only -- '*.py' '*.R'`
lists all 277 tracked Python files (no R files). Excluded: symlinked plugin copies under
`plugins/*/scripts/` (they point at `scripts/`), the vendored repo-maintenance files, eval
fixtures, and test helpers (`test_*.py`, `*_testkit.py`).

**Method.** An AST pass grouped functions by name across files and by body after renaming
every identifier, then each candidate was read. Equivalence was checked by running the same
inputs through both sides (script below the findings), not by reading.

**No PR with code changes.** Merging duplicates changes call sites.

## Findings

### 1. OWNER/REPO argparse type defined five times

- `scripts/implementer_claim.py:344` `_repo_argument`
- `scripts/implementer_queue.py:237` `_repo_argument`
- `scripts/retro_gate.py:325` `_repo_argument`
- `scripts/skill_audit_gate.py:79` `_repo_argument`
- `scripts/rework_gate.py:233` `_repo`

All five are `if not REPO_PATTERN.fullmatch(value): raise argparse.ArgumentTypeError("must be
OWNER/REPO")`, with `REPO_PATTERN` imported from `scripts/pr_github_client.py:26`.

Evidence: inputs `fabiandistler/agents`, `a/b/c`, `noslash`, `" a/b"`, `"a/ b"`, `"a/b\n"`,
`-x/y` give the same result from all five (accepted, or `ArgumentTypeError` with the same
message).

Proposal: one `repo_argument` next to `REPO_PATTERN` in `pr_github_client.py`, imported by
the five scripts.

Not the same: `scripts/factory_onboarding_check.py:133` uses `REPO_PATTERN.match`, which
accepts `"a/b\n"` (the others reject it) and says `expected OWNER/NAME`;
`scripts/check_pr_issue_links.py:268` uses its own regex and raises `ValueError`.

### 2. Positive-integer argparse type defined twice

- `scripts/implementer_claim.py:350` `_issue_argument`
- `scripts/rework_gate.py:227` `_positive`

Both: `if not value.isdecimal() or int(value) < 1: raise argparse.ArgumentTypeError("must be
a positive integer")`.

Evidence: inputs `1`, `42`, `0`, `-1`, `01`, `+5`, `" 5"`, `abc`, `"١"` (Arabic-Indic
one), `""` give the same result from both.

Proposal: one shared `positive_argument` (same home as finding 1).

Not the same: `scripts/retro_gate.py:331` `_positive` checks `[1-9][0-9]*`, so it rejects
`01` and `"١"`, which the two above accept as 1. Folding it in would change its
behaviour; decide which rule is wanted first. `scripts/check_pr_issue_links.py:274` uses
`int()` and a different message.

### 3. `skill_texts` copied between two doc checks

- `scripts/check_dated_claims.py:64`
- `scripts/check_skill_paths.py:76`

Identical bodies: `unique_real_files(sorted([*skills_dir.rglob("SKILL.md"),
*skills_dir.rglob("references/*.md")]))`.

Evidence: on this checkout both return the same 101 paths in the same order.

Proposal: move it into `scripts/catalogue.py` beside `unique_real_files`, which both already
import.

Not the same: `scripts/check_table_width.py:61` `skill_texts` takes every `*.md` under
`skills/` (104 paths here), so it is a different file set under the same name.

### 4. `_client` copied between two fix-task scripts

- `scripts/factory_failure.py:83`
- `scripts/issue_triage.py:105`

Both return an injected client, else `GitHubClient(GITHUB_TOKEN)`, else raise
`MissingTokenError("GITHUB_TOKEN is not set")`; only the type hint differs.

Evidence: with no token both raise `MissingTokenError("GITHUB_TOKEN is not set")`; with an
injected object both return it unchanged; with `GITHUB_TOKEN=dummy` both return a
`pr_github_client.GitHubClient`.

Proposal: a `client_from_env(client=None)` in `pr_github_client.py`. Other scripts raise the
same message in different shapes (`pr_publish.py:118` `_token` returns the token, not a
client; `retro_gate.py:366` and `skill_audit_gate.py:106` print and exit), so only these two
would switch.

### 5. Optional-string reader duplicated inside `catalogue.py`

- `scripts/catalogue.py:371` `_optional_string` (one caller, line 203)
- `scripts/catalogue.py:417` `_manifest_optional_string` (callers at lines 251 and 254)

Same body; only the parameter names differ (`fields`/`source` vs `entry`/`location`), and
the first already accepts `Path | str` for the location.

Evidence: inputs `{}`, `{"k": None}`, `{"k": ""}`, `{"k": "x"}`, `{"k": 3}`,
`{"k": ["x"]}` give the same result from both (`None`, `None`, `None`, `"x"`, and
`TypeError("SRC: 'k' must be a string")` twice).

Proposal: drop `_manifest_optional_string` and call `_optional_string` at lines 251 and 254.

## Checked and not reported

- `_line_count` in `scripts/pr_github.py:71` and `scripts/pr_risk.py:190`: the first raises
  `FetchError` on a malformed count, the second returns 0 (documented: a malformed count has
  already made the risk high).
- `read_json` in `skills/review-decisions/scripts/protocol_text.py:105` (parses text, any
  JSON value) and `skim_proof.py:81` (reads a file, requires an object).
- `tracked_files` in `scripts/build_project_claude.py:102` (newline-split, fixed root) and
  `scripts/check_line_cites.py:68` (`-z`, caller's root): differ on paths with newlines.
- `paragraphs` in `scripts/check_skill_paths.py:117` and `scripts/check_skill_refs.py:143`
  return different shapes (numbered lines vs. spans from a start index).
- `check_gh_api`, `check_curl`, `check_argv`, `check_shell` in the three guards
  (`pr_merge_guard.py`, `default_branch_push_guard.py`, `secret_read_guard.py`): each checks a
  different rule; the shared parsing helpers are already imported from `pr_merge_guard.py`.
- `scripts/implementer_capacity.py:21` `runs_working_ahead` forwards to
  `agent_run_capacity.runs_working_ahead` and has one caller (`implementer_claim.py:300`), but
  it maps `ImplementerSetup` to the workflow and job, and the module also holds
  `MAX_WORKING_RUNS` used by three scripts. Not a pure wrapper.
- Test helpers repeat small fixtures (`run_gate` in five `test_check_*.py`, `json_response`
  in three testkits). Out of this job's scope (package functions); not judged.

## Evidence script

Run from the repo root with the check tools' Python
(`. "$HOME/.cache/agents-check-tools.env"`): it adds `scripts/` to `sys.path`, imports each
module, and calls both sides of every finding with the inputs listed above, printing the
return value or the exception class and message per side.
