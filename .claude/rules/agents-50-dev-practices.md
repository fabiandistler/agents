---
managed-by: fabiandistler/agents build_project_claude.py
---

## Development best practices

- A PR body names its issue (`Closes #n`); with no issue, write `No issue: <reason>`.
- Put refactoring in its own commit.
- Include tests with the change they cover.
- Before pushing to a PR branch, check that the PR is still open: commits pushed after the merge never reach the default branch.
- If it is merged or closed, branch from the current default branch, carry the unmerged commits over, and open a new PR that links the old one.
- A brief or issue that prescribes a change in another repository cites that repository's file:line for the cause it claims and for the convention the change follows (its check list, its vendoring lock); read them there first.
- In a repository with `.github/workflows/implementer.yml`, claim an issue before you start it: when neither branch `agent/issue-<n>` nor an open pull request for the issue exists, push that branch from the default branch and comment `Claimed by session <link>` on the issue. Delete the branch to release the claim. Details in fabiandistler/agents, `docs/agents/implementer-queue.md` ("Session claim").
