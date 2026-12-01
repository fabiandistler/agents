# Maintenance summary, 2026-12-01

The [maintenance goal](../goal.md) covered three repositories on 2026-12-01.
This page records the work in the public repositories.

## agents

- At `fabiandistler/agents@5fa2cc0`, building the homepage into `site`
  overwrote the template before the build failed while copying CSS.
  At `4970697`, the builder rejected output pointing to the template,
  including through a symlink.
- At `fabiandistler/agents@8405433`, the homepage Guides section
  linked to ten public usage guides, shared instructions, and contributor docs.
  On 2026-12-01, all ten links returned HTTP 200.
- At `fabiandistler/agents@8bc02c3`, the catalogue restored the search
  and category from the URL. A Chrome test verified sharing, editing, and
  resetting filters. Five build tests passed on 2026-12-01.

[agents PR #1076](https://github.com/fabiandistler/agents/pull/1076)

## repo-maintenance

- At `fabiandistler/repo-maintenance@5488e48`, the December catalog
  review found qualifying merged outcomes for all four active jobs.
  Ten run records covered the four review windows.
- At `fabiandistler/repo-maintenance@b0e617f`, the
  `maintenance-runs.py check-reports` command detected missing or empty
  report references. On 2026-12-01, all twelve explicit references passed.
  The Python suite passed 276 tests with one skip.

[repo-maintenance PR #227](https://github.com/fabiandistler/repo-maintenance/pull/227)
