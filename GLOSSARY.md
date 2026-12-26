# Glossary

Glossary for this repo. Terms here are the canonical vocabulary; skills and
issues should use them rather than synonyms.

The entries live in one file per topic under `docs/glossary/`, each small enough
to read whole. Look a term up in its topic file; the anchors below keep old
links to this page working.

<a id="skill"></a>
<a id="auto-skill"></a>
<a id="command-skill"></a>
<a id="router"></a>
<a id="member"></a>
<a id="top-level-skill"></a>
<a id="plugin"></a>
<a id="plugin-namespace"></a>
<a id="subagent"></a>
<a id="marketplace"></a>
<a id="manifest-skillsjson"></a>
<a id="install-surface"></a>
<a id="distribution-channel"></a>
<a id="refresh"></a>

## Skills and distribution

What a skill is, how the catalogue organizes skills, and how they reach an agent
runtime. See [skills.md](docs/glossary/skills.md): Skill, Auto skill, Command
skill, Router, Member, Top-level skill, Plugin, Plugin namespace, Subagent,
Marketplace, Manifest (`skills.json`), Install surface, Distribution channel,
Refresh.

<a id="instruction-tier"></a>
<a id="managed-block"></a>
<a id="instruction-block"></a>
<a id="pattern-rules-block"></a>
<a id="guard"></a>
<a id="adr"></a>
<a id="check--ci-gate"></a>

## Instructions, guards and checks

The rules that steer every agent session and every change: instruction layers,
managed blocks, guards, ADRs and CI gates. See
[instructions.md](docs/glossary/instructions.md): Instruction tier, Managed
block, Instruction block, Pattern rules block, Guard, ADR, Check / CI gate.

<a id="slop-signal"></a>
<a id="candidate"></a>
<a id="rule-inventory"></a>
<a id="behavior-diff"></a>
<a id="axis"></a>
<a id="seam"></a>
<a id="recut"></a>

## Skill design and rewrites

The vocabulary for diagnosing a skill and rewriting it without losing a rule.
See [skill-design.md](docs/glossary/skill-design.md): Slop signal, Candidate,
Rule inventory, Behavior diff, Axis, Seam, Recut.

<a id="forge"></a>
<a id="loop-runner"></a>
<a id="handoff-protocol"></a>
<a id="triage-recommendation"></a>
<a id="review-decision"></a>
<a id="decision-category"></a>
<a id="checkpoint-pause"></a>
<a id="review-round"></a>
<a id="pr-context"></a>
<a id="task"></a>
<a id="run"></a>
<a id="rework"></a>
<a id="fix-task"></a>
<a id="conflict-merge"></a>
<a id="retro"></a>
<a id="consolidation"></a>
<a id="consolidation-candidate"></a>
<a id="implementer-claim"></a>
<a id="implementer-intake"></a>
<a id="agent-brief"></a>
<a id="reach-path"></a>
<a id="review-gate"></a>
<a id="medium-tier"></a>
<a id="self-merge-list"></a>
<a id="brake"></a>

## Software factory

The automated tasks that triage, implement, review and maintain this repository,
and what keeps them in bounds. See [factory.md](docs/glossary/factory.md):
Forge, Loop runner, Handoff protocol, Triage recommendation, Review decision,
Decision category, Checkpoint pause, Review round, Reading card, Lane, PR
context, Task, Run, Rework, Fix task, Conflict merge, Retro, Consolidation,
Consolidation candidate, Implementer claim, Implementer intake, Agent brief,
Reach path, Review gate, Self-merge list, Brake, Review criteria, Harness.
