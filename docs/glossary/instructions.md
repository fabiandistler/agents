# Glossary: Instructions, guards and checks

The rules that steer every agent session and every change: instruction layers,
managed blocks, guards, ADRs and CI gates. Part of the
[glossary](../../GLOSSARY.md); terms here are canonical vocabulary.

## Instruction tier

One of the three layers in `instructions/`: always on, Claude path-scoped, and
on demand. The tier decides when a fragment enters an agent's context.

Not a synonym for a skill: a skill loads on a trigger, an instruction applies
to a session or a matching file.

## Managed block

A marker-delimited region that `install.sh` owns inside a file it does not:
the instruction block in an agent's global instruction file, or the
routed-member overrides in `~/.codex/config.toml`. The installer replaces or
removes only what lies between its markers. When the markers are unbalanced
(a hand edit), it leaves the whole file untouched.

## Instruction block

The managed block in an agent's global instruction file holding the
composed `instructions/` fragments. It is not a skill: skills load on demand,
an instruction block applies to every session. Content outside the markers is
never this repo's to touch.

## Pattern rules block

A marked section in a project's root `AGENTS.md` that the `ddd` skill writes
for one bounded context, between `<!-- BEGIN ddd:<context-slug> -->` and
`<!-- END ddd:<context-slug> -->`. It holds the coding rules of the
business-logic pattern chosen for that context and links the ADR that records
the choice.

Not a synonym for a managed block: the installer owns managed blocks in global
agent files; a pattern rules block lives in a project.

## Guard

A model-free pre-tool hook that blocks one kind of tool call it recognizes,
whatever the agent was told: the PR merge guard (`merge-guard`, `--merge-guard`) and
the secret read guard (`secret-guard`, `--secret-guard`). Claude Code gets
each from its hook-only plugin; `install.sh` installs it for Codex CLI and
opencode. It is a guardrail, not a security boundary. Learn:
[Guards](../usage.md#guards).

Not a synonym for an instruction: an instruction asks the agent, a guard
stops the tool call.

## ADR

An Architecture Decision Record under `docs/adr/`: one decision, its context,
the rejected options, and the consequences. The index is
[`docs/adr/README.md`](../adr/README.md).

Not a synonym for a how-to page: an ADR records why, not how to operate the
result.

## Check / CI gate

A gate that CI runs through `scripts/check_all.sh`, each with a stable name
shown by `--list`. Most are scripts under `scripts/`; some wrap pytest, prek,
or the installer smoke test. A `MISSING` tool counts as not run, never as
green.

Not a synonym for a review: a check decides what a script can decide; the
weekly skill audit handles judgement.
