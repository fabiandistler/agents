"""Throwaway test for the #1471 live run of Conflict merge (ADR-0040).

It always fails, so scripts/check_all.sh is red after the conflict is
resolved and the task must hand the pull request off. Never merge it.
"""


def test_cm_live_run_hands_off():
    assert False, "throwaway: keeps check_all.sh red for the #1471 hand-off run"
