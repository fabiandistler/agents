"""Tests for the line numbers scripts/pr_diff.py puts in front of a diff."""

from __future__ import annotations

import re

from pr_diff import number_head_lines

NUMBERED = r"""diff --git a/new.py b/new.py
new file mode 100644
--- /dev/null
+++ b/new.py
@@ -0,0 +1,2 @@
    1 +first
    2 +second
diff --git a/hunks.patch b/hunks.patch
--- a/hunks.patch
+++ b/hunks.patch
@@ -8,4 +8,4 @@ def before():
    8  same
      --- a/old
      -gone
    9 +++ b/new
   10 +@@ -1 +1 @@
   11  @@ -5 +5 @@
@@ -120 +120 @@
      -before
  120 +after
\ No newline at end of file
"""
DIFF = re.sub(r"(?m)^(?: +\d+| {5}) (?=[ +-])", "", NUMBERED)


def test_every_new_and_unchanged_line_gets_its_head_line_number():
    assert "\n+first\n" in DIFF and "\n @@ -5 +5 @@\n" in DIFF and "\n-before\n" in DIFF
    assert number_head_lines(DIFF) == NUMBERED


def test_a_diff_cut_inside_a_hunk_keeps_its_numbers_up_to_the_cut():
    for end in ("+first\n", "+sec"):
        cut = DIFF[: DIFF.index(end) + len(end)]
        assert number_head_lines(cut) == NUMBERED[: NUMBERED.index(end) + len(end)]
