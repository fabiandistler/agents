# Resume and older protocols

Read this when the reviewer passes a protocol file instead of a base ref, or
when a `protocol.py` command rejects a protocol with exit 3.

## Resume

Skip gathering, splitting and classifying. Run `python3 scripts/protocol.py
resume <protocol-file> --head <live-head>`: its JSON names the first card
without an answer (`next`) and the cards set aside (`later`). The live head is
the PR's current head commit. On GitHub, read the PR's head SHA: Use the
GitHub MCP tools if the session has them; otherwise `gh api
repos/{owner}/{repo}/pulls/<number> --jq .head.sha`. On Azure DevOps it is
`lastMergeSourceCommit.commitId` from `az repos pr show`, for a local diff
`git rev-parse HEAD`. Pass the full 40-character SHA; `resume` exits 1 on a
short one. Only a paused protocol needs it; without it `resume` exits 3 on
one.

- `closed` is true: use the preview and publication steps under
  [Close](../SKILL.md#close), with a fresh preview in this session.
- `action` is `continue`: the review was paused after category
  `paused_after` (see `references/checkpoint-pause.md`), the head is
  unchanged, and `resume` has reopened the deferred cards in `reopened`. Say
  so in one line, then continue at `next`.
- `action` is `new round`: the author pushed since the pause, and `resume`
  changed nothing. Start a new review round on the live head, see below. A
  paused protocol without a `Head:` line in its header always gets `new
  round`: its head cannot be compared with the live one.
- Otherwise: continue at `next` with the cards as the protocol holds them,
  recording each `show` and `answer` as in [Protocol](../SKILL.md#protocol).

`resume` exits 3: the file is not a protocol this skill wrote, or a paused
one without `--head`; get the live head and retry, else say so and stop.

## New review round

The new round reviews the live head from scratch and carries no answer over
(ADR-0033 in the agents repository): a decision the reviewer settled before
may come back as a card. Run the full flow from Gather inputs through Queue on
the live head, then `init` as in [Protocol](../SKILL.md#protocol) with
`--previous <old-protocol-file>`. `init` links the old protocol in the new
header and closes the old one, marking its deferred cards superseded; it exits
3 when the old protocol is not paused. It writes the new protocol before it
closes the old one: if it fails, look in the state directory for a new
protocol before retrying. In the overview, add one bullet that names the
previous round's protocol file, the category it paused after (`paused_after`)
and that its answers are not carried over.

## Older protocols

- `show` exits 3: the protocol was written before that command existed. Go
  on without it.
- `comment` exits 3 and a `change` has no draft: record the missing draft
  with `answer FILE --card N change --draft TEXT`, then preview again.
- `show`, `answer`, `add-card` or `close` exits 3 because a card is deferred
  or the protocol is paused: run `resume` first.
- `pause` exits 3 because a card has no decision category: the protocol
  predates the categories; offer no checkpoint pause.
- Any other exit 3: report the malformed protocol and stop publication.
