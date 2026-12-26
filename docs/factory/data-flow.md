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
| Artifacts `retro-context`, `consolidation-context` | Retro gate; Consolidation gate | the Retro model job; the Consolidation model job: the context file each follows |
| PR comment `<!-- pr-review-bot -->` | `publish`, through the handoff protocol module (`factory_handoff.py`) | `publish`, which edits only its own, Retro gate and the review's previous review (`pr_github_previous_review.py`), all through the module's reader |
| Issue comment `<!-- issue-triage-bot -->` | triage `publish`, through `factory_handoff.py` | triage `assess` through the module's reader: two automatic triages per issue |
| Issue comment `<!-- issue-triage-unavailable -->` | triage `publish` on an unavailable triage, through `factory_handoff.py` | triage `publish`, which edits its own instead of adding a second; never counted as a triage |
| PR comments `<!-- rework-round:<k> head:<sha> -->`, `<!-- rework-handoff head:<sha> -->`, `<!-- rework-queued head:<sha> -->` | Rework gate, through `factory_handoff.py`; Rework's `next` job edits a queue marker away | Rework gate (one per head; their count is the round), Retro gate, Rework's `next` job (the queue, and a round that pushed nothing), all through the module's reader |
| PR comment `<!-- conflict-merge main:<sha> head:<sha> -->` | Conflict merge gate (`conflict_merge_gate.py decide --write`), through `factory_handoff.py`, before any fix starts | Conflict merge gate, through the module's reader: one try per pull request and main commit |
| Artifact `conflict-merge-${{ matrix.fix.number }}` (`outcome.json`, `merge.bundle`, `check.log`) | Conflict merge fix leg (`conflict_merge_push.py classify`; the model's `submit` or `give-up`; then `bundle`, a plain step that reads `submit`'s `resolution.json`, runs the check command, commits and bundles); the push leg replaces it with `push-bundle`'s outcome | the push leg, which pushes only a `ready` outcome; `conflict_merge_gate.py outcome` checks it names the leg's pull request and commits, and after `checks-red` shows the outcome's `check` reason and the capped failure lines of `check.log` in the fix leg's run summary; the hand-off job (`conflict_merge_handoff.py`) hands off its final outcome; a person reads `check.log` |
| PR comment `<!-- conflict-merge-handoff head:<sha> -->` | Conflict merge hand-off job (`conflict_merge_handoff.py --write`), through `conflict_merge_policy.py`, last after the issue swap and `needs-review` | Conflict merge gate, through the module's reader: no try while it names the live head; a new head re-arms the pull request |
| Issue body `<!-- factory-failure:<hash> -->`, issue comments `<!-- factory-failure-run:<run id>/<attempt> -->` | Fix task, through `factory_handoff.py` | Fix task (dedupe; one record per run attempt), through the module's reader |
| Issue comment `<!-- audit-release sha256:<hash> -->` | `scripts/audit_release_pin.py` in the `pin-release` job of `implementer.yml` (agents only), as the workflow bot on a person's `ready-for-agent`, through `factory_handoff.py` | `implementer_contract.body_is_trusted` (implementer claim and queue, Retro, PR review linked issues), through the module's reader: an audit finding's body is the contract only while it matches the latest marker since the release |
| Issue body and issue comment `<!-- hand-part:<pr>/<section> -->` | hand-applied follow-up (`hand_part_follow_up.py`), through `factory_handoff.py`: one issue per section to add by hand, and its link comment on the source issue | the same script on a later run (dedupe: an issue or a link already written is not written again), through the module's reader |
| Labels `retro:done`, `auto-merge:bot`, `consolidation:done` | Retro gate; `publish`; Consolidation gate | Retro gate (counter); `hold`, `publish` (ownership); Consolidation gate (watermark: signals before it are spent) |
| Label `review:rerun` | a person | the PR review, which reviews the head again unless a bot added the label; `publish` takes it off ([ADR-0027](../adr/0027-review-rerun-label.md)) |
| Label `human:released` | the maintainer; `hold` takes it off on a push | `pr_release.py`, which counts only the maintainer's own label event after the head's push, for the review gate ([ADR-0032](../adr/0032-reach-concerns-human-release.md)) |
| Status `pr-review/verdict` | `publish`; `release` on the maintainer's `human:released` ([ADR-0032](../adr/0032-reach-concerns-human-release.md)) | the ruleset; `release`, which takes the verdict from the head's gated status |
| Issue state labels (`needs-triage` … `wontfix`) | triage `publish`, Fix task, implementer claim, Rework gate, all with the names from the handoff protocol module (`factory_handoff.py`) | triage `assess`, implementer claim and queue, onboarding check, through the module's names and its `state_labels` picker |
| Run name `implementer: issue #<n>` | the `run-name` of `implementer.yml`, as the handoff protocol module (`factory_handoff.py`) formats it; a structure test ties the two | Fix task, implementer queue, Retro gate, through the module's parser |
| `RUN FAILED: <reason>` in the run summary | model step | `agent_run_report.py`, whose `::error::` becomes the Fix task's signature |
| Review artifact `provider_status`; annotation `REVIEW UNAVAILABLE: provider limit (HTTP <n>)` | `pr_review.py` from the CLI's `api_error_status`; `publish` on its exit 8 for 429 or 529 | `publish`; the Fix task, which files nothing for a review red only from that annotation |
| Review artifact `card`; its faults stand in `findings` too | `pr_card.py`, in the form `pr_card_record.py` checks | `publish`, for the sticky comment, whose turn it is and auto-merge; Rework reads the findings ([ADR-0043](../adr/0043-reading-card.md)) |
| Review artifact `provider_limit`; sticky comment line `<!-- review-limit head:<sha> limit:<kind> resets:<time> -->`; PR comment `<!-- review-retry head:<sha> -->` | `pr_review.py` from the CLI's 429 message (`pr_review_limit.py`); `publish` and the sweep through `factory_handoff.py` | the review-retry sweep ([ADR-0029](../adr/0029-review-retry-after-usage-limit.md)) |

Only markers in comments by `github-actions[bot]` count, so quoting one
changes nothing. Events from `GITHUB_TOKEN` writes start no workflow: that is
why Rework listens to `workflow_run` instead of the verdict label, and why the
Fix task cannot chain into a fix. Where data is lost: artifacts expire; the
Fix task's per-workflow group keeps one waiting run, so a third failure
replaces the waiting one, which is never filed ([ADR-0016](../adr/0016-fix-task.md)).

`scripts/test_factory_data_flow_doc.py` fails when a marker of
`factory_handoff.py`, or an artifact that a `factory-*.yml` workflow uploads,
has no row here. It does not check labels, statuses or run names.
