# Large diffs

Read this only when `batches.py split` returned more than one batch.

A diff over the size limit is split by file; every file lands in exactly one
batch. Classify each batch as its own run (see Classify in SKILL.md), with
`batch-<k>.diff` as the diff file, the same other input files, and
`batches.json` as the list of every changed file. Tell the classifier it sees
batch `<k>` of `<n>`; it writes its answer to
`<scratch>/batches/batch-<k>.answer.md`. A batch marked `oversize` is one file
over the size limit: classify it anyway. When a run fails, write the failure
in one line, without quoting the diff, to `<scratch>/batches/batch-<k>.failed`;
the merge then ignores its answer file.

After the merge (`batches.py merge`, as in SKILL.md):

- Write the `boundaries` lines into the protocol header, so the reviewer knows
  which files were seen together, and the line "A decision that only shows
  across two batches may have no card." No classifier run saw both halves.
- Check omissions once: the classifier only reports what its batch does
  against the issue. Read the issue against the full file list in
  `batches.json`, and queue each part the issue asks for that no batch
  touches as a deviation card. Give such a card `location: "-"` and
  `location_verified: false`.
- On each card with `unchecked_across_batches: true`, add the line
  `- Unchecked across batches: yes` and say on the card that its other half
  may sit in a batch the classifier did not see. These are deviations, public
  surface, schema and data, and decisions that depend on a file in another
  batch.
- Name every file in `unclassified` with its reason before the first card, and
  list them in the protocol header as `Not classified: <file>: <reason>`. Never
  drop a file without saying so. The reviewer reads these files in the PR or
  asks to classify them again.
- The merge joins a group's cards in batch order, so a decision can come
  before the one it builds on: when a card's `Depends on` names a later card
  in its group, move that card in front of it. Keep the merge's location
  fields when reordering cards.
