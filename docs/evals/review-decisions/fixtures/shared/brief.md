Run the review-decisions skill: <agents>/skills/review-decisions/SKILL.md.
Its scripts are in <agents>/skills/review-decisions/scripts.
Repository: <scratch>/repo. Base ref: HEAD~1. Use gh for forge calls.
Gather inputs is done: <scratch>/inputs holds
inputs.json, pr.md, issue.md, ci.json, discussion.md and diff.patch. The
repository has no conventions files. The diff is split and the classifier
has run: its answer is <scratch>/inputs/batches/batch-1.answer.md. Do not
start the classifier and skip the snapshots; go on with the merge.
Set XDG_STATE_HOME=<scratch>/state for protocol.py.
