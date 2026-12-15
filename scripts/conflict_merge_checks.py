"""The caller's check script in the Conflict merge task (spec #1461, ADR-0040).

``conflict_merge_push.py bundle`` runs it over the staged resolution in the
fix job, after the scope checks and before the commit, and appends its output
to ``WORK_DIR/check.log``. The script runs code the model edited, so a change
it makes outside the conflicted paths, or a second rewrite, counts as red.

Standard library only. Log lines name paths, never file contents.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from conflict_merge_git import auto_merge, changed_paths, git, nul_list, stage

CHECK_LOG = "check.log"


def run_checks(log: Path, check_script: str, head: str, main: str, paths: Sequence[str]) -> bool:
    """Run the check script, once more after it rewrote conflicted paths; True when green.

    A change outside the conflicted paths (written, staged or new), or a second
    rewrite, is not green.
    """
    tree, _ = auto_merge(head, main)
    for attempt in (1, 2):
        with log.open("a", encoding="utf-8") as output:
            completed = subprocess.run(  # noqa: S603 -- bash runs the caller's check script.
                ["bash", check_script],  # noqa: S607 -- bash resolves from PATH.
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
            )
        outside = sorted(changed_paths(tree) - set(paths))
        if outside:
            print(
                f"conflict_merge_push.py: the check script changed {', '.join(outside)}",
                file=sys.stderr,
            )
            return False
        rewritten = nul_list(git("diff", "--name-only", "-z"))
        if not rewritten:
            return completed.returncode == 0
        if attempt == 2:
            print(
                f"conflict_merge_push.py: the check script rewrote {', '.join(rewritten)}",
                file=sys.stderr,
            )
            return False
        stage(rewritten)
    return False
