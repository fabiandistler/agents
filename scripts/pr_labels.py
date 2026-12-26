"""The labels the PR review pipeline reads and writes, and the maintainer's login.

Every label name the planner, the auto-merge decision and the writer use is
defined here once, with the colour and description the writer creates it with.
"""

from __future__ import annotations

# The only login a plan may request as reviewer or assign, and the only one
# whose human:released label counts. It imports nothing, so the reader
# (pr_release) and the writer (pr_actions) share it without an import cycle.
MAINTAINER_LOGIN = "fabiandistler"

RISK_PREFIX = "risk:"
VERDICT_PREFIX = "review:"
NEEDS_REVIEW = "needs-review"
# The hard veto: it disables any auto-merge, whoever enabled it (decision B).
DO_NOT_MERGE = "do-not-merge"
# Marks an auto-merge the bot enabled itself; one without it belongs to a human.
AUTO_MERGE_BOT = "auto-merge:bot"
# A person's request for a fresh review (ADR-0027). Not in LABELS: publish never
# adds it, and as a review:* label the verdict write and a push take it off.
RERUN = f"{VERDICT_PREFIX}rerun"
# The maintainer's release of a gated verdict (issue #1199). Not in LABELS:
# publish never adds it, and only the maintainer's own label event counts
# (pr_release.py). A push takes it off, so each head needs its own release.
HUMAN_RELEASED = "human:released"
# The colour and description of the two labels above. publish never creates
# them, so onboarding does (factory_repo_setup.py).
PERSON_LABELS = {
    RERUN: ("c5def5", "Add to re-run the automated PR review on the current head"),
    HUMAN_RELEASED: (
        "5319e7",
        "Maintainer releases a concerns/block verdict on a reach path for this head (ADR-0032)",
    ),
}

# The ten labels with their colour and description. Creating them is
# idempotent, so a fresh repository needs no manual setup before the first
# publish run.
LABELS = {
    f"{RISK_PREFIX}low": ("0e8a16", "Low risk: documentation, reports or a small skill edit"),
    f"{RISK_PREFIX}medium": ("fbca04", "Medium risk: skills, instructions, tests, over 300 lines"),
    f"{RISK_PREFIX}high": ("b60205", "High risk: a guarded or unknown path, or huge"),
    f"{VERDICT_PREFIX}pass": ("0e8a16", "Review verdict: pass"),
    f"{VERDICT_PREFIX}concerns": ("fbca04", "Review verdict: concerns"),
    f"{VERDICT_PREFIX}block": ("b60205", "Review verdict: block"),
    f"{VERDICT_PREFIX}unavailable": ("6a737d", "The review could not be produced"),
    NEEDS_REVIEW: ("d93f0b", "A human should review this pull request"),
    DO_NOT_MERGE: ("000000", "Hard stop: never merge this pull request"),
    AUTO_MERGE_BOT: ("1d76db", "Auto-merge enabled by the review bot"),
}
