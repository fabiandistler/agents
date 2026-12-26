# PR review: reusable workflow and inputs

For the repository maintainer and for whoever writes a PR review caller in
another repository. The jobs, their credentials and the security model are in
the [runbook](pr-review-runbook.md#jobs-and-security-model); the decision to
host the factory as reusable workflows is
[ADR-0018](../adr/0018-reusable-factory-workflows.md).

`.github/workflows/factory-pr-review.yml` (`on: workflow_call`) holds the five
jobs. `.github/workflows/pr-review.yml` keeps the file name, the
`pull_request_target` and `workflow_dispatch` triggers, `permissions: {}` and
one job, `pr-review`, that calls it. The Actions UI and the jobs API therefore
list the jobs as `pr-review / hold`, `pr-review / assess`, `pr-review / review`,
`pr-review / publish` and `pr-review / release`. `release` runs only when a
person adds `human:released` ([review gate](pr-review-verdict-status.md#review-gate)).

- **Scripts.** A called workflow checks out the caller, so every job fetches
  `job.workflow_repository` at `job.workflow_sha` (the repository and commit
  of `factory-pr-review.yml`) into `$RUNNER_TEMP/factory`, outside the
  workspace and without a credential, and runs `scripts/pr_*.py` from there.
  The scripts always match the pinned workflow file. `publish` passes
  `dry_run` (as `WRITE`), `quiet_logs` and `fail_on_unavailable` to
  `pr_publish_step.py`, which turns them into `pr_publish.py` flags.
- **Permission cap.** The calling job grants the union of the called jobs'
  scopes: `contents`, `pull-requests`, `issues`, `statuses` and `id-token`
  (federation, ADR-0041), all `write`.
  Each called job asks for less; a caller that grants less breaks a job.
- **Secrets.** `CLAUDE_CODE_OAUTH_TOKEN`, required, and `ANTHROPIC_API_KEY`,
  optional and tried first
  ([ADR-0036](../adr/0036-api-key-before-subscription-token.md)), both passed
  by name under `secrets:`, never with `secrets: inherit`.
- **Contexts.** `github` and `vars` are the caller's, so each repository switches
  auto-merge on itself ([what it needs](pr-review-auto-merge.md#self-merge-list)).
- **Protected skills.** `assess` and `publish` read
  `.github/protected-skills.txt` from the caller's base commit
  ([ADR-0025](../adr/0025-small-skill-edits-low-risk.md)). A caller without the
  file protects every skill, so its small skill edits stay medium; a failed
  read never fails the run.

The defaults and a caller's example values are in
[factory inputs](factory-inputs.md); this table holds each input's effect.

| Input | Effect |
| --- | --- |
| `pr`, `dry_run` | The caller's dispatch inputs. A pull request event ignores both and writes. |
| `skip_head_prefixes` | Comma-separated head-branch prefixes (repo-maintenance: `maintenance/`). Such a pull request gets no model call, no publish and no hold, also on a manual run: `assess` reads the head branch from the fetched context (`scripts/pr_skip.py`), and the publisher aborts with `head_skipped`. |
| `standards_path` | Passed to `pr_review.py --standards`: a path in the caller's base checkout or an absolute runner path ([standards file](#standards-file)). |
| `fail_on_unavailable` | When `true`, `publish` writes `review:unavailable` as usual and then exits 8, so the run turns red. A `skipped` review (draft, fork) does not fail. When a provider limit (HTTP 429 or 529) made the review unavailable, `publish` first writes the error annotation `REVIEW UNAVAILABLE: provider limit (HTTP <n>)`, and the Fix task files no `factory-failure` issue for that run ([ADR-0016](../adr/0016-fix-task.md)). |
| `quiet_logs` | When `true`, neither the log nor the step summary holds the plan JSON, whose sticky comment carries the model's text. |
| `setup_command` | Runs with `bash -euo pipefail -c` in the caller's base checkout, in the `review` job only, before Claude Code is installed and without the model token. A failure fails the review, which publishes `review:unavailable`. The model never reads that checkout: it reads `pr-review-base`, checked out after this step ([ADR-0023](../adr/0023-pr-review-reads-the-base-tree.md)). |

This repository passes only `pr` and `dry_run`, so its review behaves as before
the extraction. Another repository's caller pins the reusable workflow to a
full commit SHA. The [factory onboarding runbook](factory-onboarding.md)
generalizes this example to every factory workflow, with the manual
steps and a read-only check of the target:

```yaml
jobs:
  pr-review:
    permissions:
      contents: write
      pull-requests: write
      issues: write
      statuses: write
      id-token: write
    uses: fabiandistler/agents/.github/workflows/factory-pr-review.yml@<full commit SHA>
    with:
      pr: ${{ inputs.pr || '' }}
      dry_run: ${{ inputs.dry_run != false }}
      fail_on_unavailable: true
      quiet_logs: true
    secrets:
      CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

## Standards file

The review loads the bodies of instruction fragments 20–60 and the on-demand
code review conventions from the same agents pin as the reusable workflow.
They follow the review harness in the system prompt. The harness governs
untrusted input, tool limits and the output format, and wins on conflict.

To add repository-specific rules, pass `standards_path` on the caller or
`pr_review.py --standards FILE` from the runner. The file's text follows the
pinned criteria under `## Repository standards`. Every system prompt byte
comes out of the 300,000-byte request budget. A long prompt first drops base
content and can then cut the diff. Only a diff cut marks the review partial.

- **Source.** Supply the repository standards from the base checkout or an
  installed copy, never from the pull request head. The script uses the path
  on the command line. The pinned criteria already include the review
  conventions. If repository-specific rules are spread across files,
  concatenate those rules into one standards file for the call.
- **Remove copied fragments before the pin bump.** A standards file that
  holds copies of the agents fragments counts them twice against the cap.
  A test keeps the pinned criteria at or below 32,768 bytes, so at least
  32,768 bytes minus the section heading remain for repository standards.
- **Cap and failures.** The standards file must contain valid UTF-8 text
  without NUL bytes and with at least one non-whitespace character. The pinned
  criteria and repository standards section together may use up to 65,536
  bytes. A missing, unreadable, invalid or oversized input stops the run with
  exit 3 and a reason on stderr before any model call.

- **The model-free reconstruction needs no `--standards`.** When the review
  job was skipped, the publish job runs `pr_review.py --context` without the
  model token. That yields `skipped` for a draft or fork and `unavailable`
  otherwise; standards cannot change either outcome. A pinned criteria source
  that cannot be loaded stops the review job with exit 3, and the
  reconstruction still publishes `unavailable`.

```bash
python3 "$scripts/pr_review.py" --context context.json \
  --standards standards.md --dry-run --output request.json
```

`--dry-run` reports `system_bytes` including the harness, pinned criteria, and any repository standards.
