# PR review previous review

For an operator of the review scripts. A re-review that does not know its own
earlier findings reviews the whole pull request again and can raise new
warnings on code it already passed (issue #1550). So the context can carry the
bot's review of an earlier head, and `pr_review.py` shows it to the model. The
jobs and the security model are in the [runbook](pr-review-runbook.md).

- **The field.** `previous_review` is
  `{"head_sha": str, "verdict": "pass" | "concerns" | "block", "findings":
  [{"path", "line": int | null, "severity", "message", "suggestion"}],
  "delta": str, "delta_status": "complete" | "truncated"}`: the reviewed
  commit, its verdict and findings, and the diff from it to the current head,
  cut to the files of the pull request's own diff. A first review has no such
  field, and its request is unchanged. The field is additive, so
  `schema_version` stays 1. `pr_review.py` rejects a malformed field with
  exit 3; `pr_risk.py` and the publish plan ignore it.
- **Source.** `pr_github.py` always fills the field
  (`scripts/pr_github_previous_review.py`); `fetch_context` only with
  `previous_review=True`, so the publish job's fetches make no extra call. It
  reads the review bot's sticky comment, which the context already holds
  (only the workflow bot's counts, `read_markers` in
  `scripts/factory_handoff.py`): its `Reviewed commit`, the verdict and every
  finding line, also inside a collapsed block.
- **Delta.** One REST `GET /repos/{owner}/{repo}/compare/{reviewed}...{head}`
  with the job's token resolves the comment's short SHA. Only an `ahead`
  answer is used, and only the files of the pull request's own diff are kept,
  so files a merge of the default branch brought in drop out. The delta is
  capped at 32 KiB; a cut, a file without a patch or GitHub's 300-file limit
  makes it `truncated`.
- **First review instead.** No field when there is no bot sticky, the sticky
  has no verdict (the review was `unavailable` or `skipped`), it names the
  current head (a `review:rerun` or review-retry asks for a fresh review), the
  branch was force-pushed (`diverged`), or GitHub cannot find the commit (one
  stderr line with the HTTP status).
- **In the payload.** A `PREVIOUS REVIEW (...)` section after the base file
  contents and before the linked issues, with the commit, the verdict, one
  line per finding and the delta up to `=== END OF DELTA ===`
  (`scripts/pr_review_previous.py`). The linked issues and the comments get
  the room the payload leaves first (`scripts/pr_review_reference.py`); the
  section takes what they leave. Within that, the findings take at most
  16,000 bytes (a line counts the rest) and the delta at most 32 KiB; a cut
  delta gets a note. Without room for the section, a one-line note says an
  earlier review exists; linked issues and comments that find no room get
  such a note too. A cut never marks the review partial, because the full
  diff is still reviewed. Findings and delta are sanitized like the rest of
  the payload and never enter the system prompt.
- **Severity.** The harness asks the model to omit resolved findings and
  reuse the message and severity of open findings. After parsing, a new warning
  becomes info unless both diffs add its line or delete an adjacent line.
  A warning also keeps its severity if it matches an earlier warning or blocker
  on the same path by line number or by message, ignoring case and whitespace. Blockers always keep their severity. The runner
  derives the verdict from the resulting findings: block for a blocker,
  concerns for a warning, and pass otherwise. The faults of the reading card
  join after this step, so it never lowers one ([ADR-0043](../adr/0043-reading-card.md)).
- **Line evidence.** The optional `previous_review.changed_lines` maps paths
  to the sorted intersection of changed head lines from the two GitHub patches.
  It is computed before cutting the delta for display. If a necessary patch
  is missing or incomplete, or either response reaches GitHub's file limit,
  the map is absent and the parser treats the answer like a first review: it
  keeps the model verdict, raised to concerns for a warning and to block for a
  blocker. A malformed model response still produces concerns at high risk.
