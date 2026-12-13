# error-edges - 2026-12-13

Baseline before: `scripts/check_all.sh` -> 0 failed, 0 missing (all checks PASS, including
pytest, prek, bats; gitleaks was not skipped). After the run only this report and the run
record are added, so the status is unchanged.

**Tooling coverage:** no scanner for this job. Candidates came from `grep` over the 210
tracked `*.py` / `*.sh` files outside `vendor/`, `test/bats/`, `.claude/vendor/` and test
files, looking for `except` clauses, `|| true`, `2>/dev/null`, `check=False` and
`# noqa: BLE001`. Every `except` whose handler neither re-raises nor exits was read in
context (182 clauses), as were the shell `|| true` / `2>/dev/null` hits. ruff `BLE001`
(CI gate) covers broad `except` in `.py` files only.

**No PR with code changes.** The proposal below changes behavior.

## Re-check of the 2026-11-10 report

All five findings were filed and fixed: #730 (`loop.sh` agent exit status), #731 and #732
(`release_state.py`), #733 (`churn.py` unreadable file), #734 (`quick_validate.py`). The
code at each location now surfaces the error.

## Findings

| # | Where | What is swallowed | Impact when it fails | Proposal |
|---|---|---|---|---|
| 1 | `scripts/factory-repo-setup.sh:291` | `gh api "repos/$repo" --jq .visibility 2>/dev/null` discards gh's stderr, and every failure becomes `repository $repo does not exist or this gh login cannot reach it` (exit 3). | A rate limit (403/429), a network or proxy error, an SSO-authorization requirement or a token without the `repo` scope all read as "does not exist", so the maintainer chases a typo in `--repo` instead of the real cause. The sibling calls in the same stage (lines 307, 338, 381) let gh's stderr through, so this one is the odd one out. | Drop `2>/dev/null` so gh's own message precedes the `die` line, and keep the `die 3`. `test/factory_repo_setup.bats:120` matches the `die` text only, so it keeps passing. |

## Checked and not reported

- `scripts/factory-repo-setup.sh:155-178` (`set_secret`, `set_var`): they hide gh's error,
  but nothing in the script calls them; they are leftovers of the wizard template
  (`.claude/skills/wizard/template.sh`). Unused code is `semantic-duplication`'s question,
  not an error edge.
- `.claude/hooks/lint-on-edit.sh:42`: the first `prek run ... || true` is the autofix pass;
  the second run on line 43 reports any remaining finding and exits 2.
- `scripts/consolidation_dead_refs.py:151-159` (`_git` returns None on failure):
  `git_history` validates the repository first, and `_inside` keeps paths inside the root,
  so `git log -- <path>` has no realistic failure left; the fallback is "not dead".
- `scripts/pr_github.py:226-237` (`_protected_skills_file`): an unreadable list makes the
  risk policy protect every skill (docstring), which is stricter, not weaker. The same holds
  for `scripts/task_paths.py:72`.
- `scripts/implementer_blockers.py:46`, `scripts/implementer_queue.py:208-234`: an unreadable
  blocker or run counts as blocking or failed (fail closed).
- `scripts/check_pr_size.py:162`, `scripts/implementer_contract.py:221`,
  `scripts/implementer_queue.py:268`: only HTTP 404 is mapped to an answer; other statuses
  are re-raised.
- `skills/review-decisions/scripts/gather_inputs.py:438`: an unreadable `--from-json` marks
  every input unchecked with a reason, which the output reports.
- `scripts/pr_review_limit.py:86,120`, `scripts/pr_review_claude.py:128`,
  `skills/refactoring/scripts/git_history.py:79,100,115`: parsers and predicates whose
  failure branch is the answer.
- `scripts/pr_merge_guard.py:274` (and its plugin copies): left as is in the 2026-11-10
  report; unchanged.
