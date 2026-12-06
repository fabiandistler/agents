# Software factory data flow

For a developer changing a factory task: which fact one run hands the next,
where it lives on GitHub, and who writes and reads it. The tasks and
workflows themselves are in the [architecture](architecture.md).

A runner keeps nothing, so every fact one run hands the next lives on GitHub:

| Carrier | Written by | Read by |
| --- | --- | --- |
| Artifacts `pr-context`, `pr-assessment`, `pr-review` | PR review `assess`, `review` | `publish`; the Rework gate, by run id |
| Artifact `rework-findings` | Rework gate | Rework model job, its only task list |
| Artifacts `issue-context`, `issue-triage` | triage `assess`, `triage` | triage `publish` |
| Artifact `run-summary` (90 days) | implementer | Retro gate |
| PR comment `<!-- pr-review-bot -->` | `publish`, through the handoff protocol module (`factory_handoff.py`) | `publish`, which edits only its own, and Retro gate, both through the module's reader |
| Issue comment `<!-- issue-triage-bot -->` | triage `publish`, through `factory_handoff.py` | triage `assess` through the module's reader: two automatic triages per issue |
| PR comments `<!-- rework-round:<k> head:<sha> -->`, `<!-- rework-handoff head:<sha> -->`, `<!-- rework-queued head:<sha> -->` | Rework gate, through `factory_handoff.py`; Rework's `next` job edits a queue marker away | Rework gate (one per head; their count is the round), Retro gate, Rework's `next` job (the queue), all through the module's reader |
| Issue body `<!-- factory-failure:<hash> -->`, issue comments `<!-- factory-failure-run:<run id>/<attempt> -->` | Fix task, through `factory_handoff.py` | Fix task (dedupe; one record per run attempt), through the module's reader |
| Issue comment `<!-- audit-release sha256:<hash> -->` | `scripts/audit_release_pin.py`, as the workflow bot on a person's `ready-for-agent`, through `factory_handoff.py` | `implementer_contract.body_is_trusted` (implementer claim and queue, Retro, PR review linked issues), through the module's reader: an audit finding's body is the contract only while it matches the latest marker since the release |
| Labels `retro:done`, `auto-merge:bot`, `consolidation:done` | Retro gate; `publish`; Consolidation gate | Retro gate (counter); `hold`, `publish` (ownership); Consolidation gate (watermark: signals before it are spent) |
| Status `pr-review/verdict` | `publish` | the ruleset |
| Issue state labels (`needs-triage` … `wontfix`) | triage `publish`, Fix task, implementer claim, Rework gate, all with the names from the handoff protocol module (`factory_handoff.py`) | triage `assess`, implementer claim and queue, onboarding check, through the module's names and its `state_labels` picker |
| Run name `implementer: issue #<n>` | the `run-name` of `implementer.yml`, as the handoff protocol module (`factory_handoff.py`) formats it; a structure test ties the two | Fix task, implementer queue, Retro gate, through the module's parser |
| `RUN FAILED: <reason>` in the run summary | model step | `agent_run_report.py`, whose `::error::` becomes the Fix task's signature |
| Review artifact `provider_status`; annotation `REVIEW UNAVAILABLE: provider limit (HTTP <n>)` | `pr_review.py` from the CLI's `api_error_status`; `publish` on its exit 8 for 429 or 529 | `publish`; the Fix task, which files nothing for a review red only from that annotation |
| Review artifact `provider_limit`; sticky comment line `<!-- review-limit head:<sha> limit:<kind> resets:<time> -->`; PR comment `<!-- review-retry head:<sha> -->` | `pr_review.py` from the CLI's 429 message (`pr_review_limit.py`); `publish` and the sweep through `factory_handoff.py` | the review-retry sweep ([ADR-0029](../adr/0029-review-retry-after-usage-limit.md)) |

Only markers in comments by `github-actions[bot]` count, so quoting one
changes nothing. Events from `GITHUB_TOKEN` writes start no workflow: that is
why Rework listens to `workflow_run` instead of the verdict label, and why the
Fix task cannot chain into a fix. Where data is lost: artifacts expire; the
Fix task's per-workflow group keeps one waiting run, so a third failure
replaces the waiting one, which is never filed ([ADR-0016](../adr/0016-fix-task.md)).
