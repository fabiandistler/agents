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
- **In the payload.** A `PREVIOUS REVIEW (...)` section after the base file
  contents and before the linked issues, with the commit, the verdict, one
  line per finding and the delta up to `=== END OF DELTA ===`
  (`scripts/pr_review_previous.py`). It takes the room the payload leaves. A
  delta that does not fit is cut with a note. A cut never marks the review
  partial, because the full diff is still reviewed. Findings and delta are
  sanitized like the rest of the payload and never enter the system prompt.
- **No level rule yet.** The prompt names the section as untrusted data and
  sets no rule for a re-review's levels; that is a later part of #1550.
