# A Skill That Takes a Greenfield PoC to Production Through a Spec and TDD Loop

The catalogue has no `poc-spec-loop` skill. It took a greenfield R, Python or
bash proof of concept to production readiness in two gated phases: an
interactive spec (`SPEC.md` and `prd.json`), then a per-task TDD loop
(`assets/loop.sh`) with fresh context up to a pull request. It was removed
on 2026-12-24 (#1584), and this project keeps it out.

## Why this is out of scope

**It never ran against a real PoC.** Its own sunset rule
(`references/provenance.md`) said to delete it on 2027-03-01 if no second
real run had happened. `assets/loop.sh` had not run against a real PoC by
2026-11-20, and the teardown review on 2026-12-24 found no run since.

**It cost upkeep without use.** It carried its own loop script and test
modules, plus a copy of the Python project baseline that a CI check had to
keep equal to `instructions/30-python.md`, all for a workflow nobody ran.

## What would reopen it

A real PoC that needs the loop. Restore the skill from git history (the
parent of the commit that closed #1584) rather than writing it anew.

## Prior requests

- #1584: "Remove the poc-spec-loop skill"
