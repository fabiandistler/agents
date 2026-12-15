"""Why the merge-and-push script failed, for the job log (spec #1461, run 49617760090).

In run 49617760090 ``push-bundle`` exited 1 inside the push job's model step,
whose tool output the action hides, so its cause reached no log. A failed git
call now carries git's stderr.
"""

from __future__ import annotations

import conflict_merge_git
import pytest
from conflict_merge_git import GitError


def test_a_failed_git_call_carries_gits_stderr_beside_its_message():
    with conflict_merge_git.empty_repository(), pytest.raises(GitError) as failed:
        conflict_merge_git.git("rev-parse", "--verify", "missing")
    # The message names the subcommand and its status alone, as before.
    assert str(failed.value) == "git rev-parse exited 128"
    assert "fatal: Needed a single revision" in failed.value.stderr
