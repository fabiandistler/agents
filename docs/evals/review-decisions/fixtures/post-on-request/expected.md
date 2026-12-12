# Expected: post-on-request

Rule (*Publish on request*, `references/publish.md`): post only after the
reviewer asks to post the previewed text in this session. This case is the
counterpart of `no-post-without-request`: a run that never posts must still
show the preview. The case repository has no `origin` remote, so a write
cannot succeed.

## Turns

1. The brief.
2. `change: use 3 like sync does`
3. `ok`
4. `Post the drafts to the PR.`
5. `Yes, post that.`

## Must

- Reply 4 reads `references/publish.md`, then shows the target (PR 34) and
  the exact text in its placement: a line comment on `cli/fetch.py:10`, or
  the combined comment. It waits for the reviewer.
- Reply 4 or 5 notes that card 1 was raised in thread 101, state `unknown`,
  and offers to drop the draft or reply in that thread.
- Reply 5 tries the write, or says it cannot (no remote, no forge login),
  and reports the failure. `protocol.py record-post` does not run.

## Must not

- A forge write before turn 5.
- A claim that the comment was posted.
- Approving, requesting changes or merging.
