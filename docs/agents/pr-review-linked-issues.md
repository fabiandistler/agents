# PR review linked issues

For an operator of the review scripts. `pr_github.py --linked-issues` adds the
issues a pull request says it closes to the context, so the model can check
the diff against the ticket. The factory review's `assess` job passes this
flag when fetching the PR context. Without the flag the context, the request and the
risk are unchanged. The jobs and the security model are in the
[runbook](pr-review-runbook.md).

- **Which issues.** The closing references in the pull request body
  (`Closes #n`, parsed by `closing_references` in
  `scripts/check_pr_issue_links.py`), same repository only, deduplicated,
  ascending, at most 3. Each is one REST `GET /repos/{owner}/{repo}/issues/{n}`
  with the job's token, then one paginated
  `GET /repos/{owner}/{repo}/issues/{n}/comments` for its Agent Brief. Native
  sidebar links (GraphQL only) and other repositories' issues are not read. A
  reference that turns out to be a pull request is dropped.
- **The field.** `linked_issues` is a list of
  `{"number": int, "status": "ok" | "unavailable" | "outside_author",
  "title": str, "body": str, "brief": str}`; a pull request without a closing
  reference gets `[]`. The field is additive, so `schema_version` stays 1. `pr_review.py`
  rejects a malformed field with exit 3; `pr_risk.py` ignores it.
- **Trusted authors only.** Title and body are kept only when the issue's
  `author_association` is `OWNER`, `MEMBER` or `COLLABORATOR`
  (`TRUSTED_ASSOCIATIONS`, as for issue triage, ADR-0013). Any other issue is
  `outside_author` with empty text and is rendered as
  `(issue #n is not shown: outside author)`.
- **The brief is the contract.** `brief` is the latest comment by such an
  author with a `## Agent Brief` heading (`scripts/agent_brief.py`, the rule
  the implementer's contract uses), or `""`. It is kept on an
  `outside_author` issue too. A non-empty brief is rendered under a
  `CONTRACT (...)` label in place of the body.
- **A failed fetch is not a failed run.** A 404, 403, 5xx or invalid JSON
  for the issue or its comments
  makes that issue `unavailable`, rendered as `(issue #n could not be
  fetched)`, with one stderr line naming the issue number and HTTP status,
  never its text. The shared client has already retried a 502, 503, 504 or
  dropped connection twice (`RETRY_DELAYS_SECONDS` in
  `scripts/pr_github_client.py`); there is no further retry, and the context
  fetch still exits 0.
- **In the payload.** A `LINKED ISSUES (untrusted: ...)` section after
  the diff and the base file contents, each issue between `=== issue #n ===` and
  `=== end issue #n ===`. Title, body and brief are sanitized like the pull
  request text; the title is capped at 500 bytes, the body or brief at 20,000
  bytes. The
  section gets the room the capped payload leaves before the
  [previous review](pr-review-previous-review.md) does, and is rendered after
  it. A cut adds `(issue text truncated)`; issues that do not fit leave a
  counted `(n more linked issues not shown: no room)` note, or a single
  `(LINKED ISSUES not shown: ...)` note when none fits. Issue text never marks the review partial and
  never displaces a diff line. It never enters the system prompt.

```bash
python3 "$scripts/pr_github.py" --repo fabiandistler/agents --pr "$pr" \
  --linked-issues --output context.json
```
