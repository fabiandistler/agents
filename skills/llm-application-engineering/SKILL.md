---
name: llm-application-engineering
category: ai-ml
environments: coding
description: "Engineers LLM applications and agents: diagnoses bad output, designs evals, guardrails and architecture, and sets up production monitoring. Use when building or debugging an app or agent on top of an LLM."
metadata:
  version: "2.1"
---

# LLM Application Engineering

## When to use

- Model output is wrong and the fix (prompting, retrieval, finetuning) is unclear.
- An LLM app's architecture (context, guardrails, routing, caching, agents) is designed or reviewed.
- Production metrics or user-feedback signals need defining.
- A step needs implementing: prompts, an eval harness or judge, guardrails, finetuning, training data, or a UI that shows model output.

## References

Open the file for the topic you are implementing:

- [`references/evaluation.md`](references/evaluation.md): eval harness, LLM judges, agent evaluation, rollout experiments, production metrics and implicit feedback.
- [`references/agents-and-tools.md`](references/agents-and-tools.md): tool design, orchestration, context and retrieval, autonomy and escalation. When designing RAG over internal documents or SQL access, also read [Access and authorization](references/security.md#access-and-authorization): retrieval filters by the user's permissions, databases use grants.
- [`references/security.md`](references/security.md): guardrails, access and authorization, sandboxing, log redaction, red-teaming.
- [`references/adaptation-and-serving.md`](references/adaptation-and-serving.md): prompting, finetuning, training data, serving, cost caps.
- [`references/result-surface.md`](references/result-surface.md): any UI that shows model output (confidence, attribution, corrections, AI labelling, blocked output). For irreversible actions, apply the approval gate in [Access and authorization](references/security.md#access-and-authorization).
- [`references/agent-pipelines.md`](references/agent-pipelines.md): multi-stage or unattended pipelines; grader separation, code-review meta-grading, controlled external writes.

## Part A — The adaptation ladder

When a model fails at a task, climb this ladder one rung at a time, and only
when the current rung cannot fix the root cause: each rung adds complexity,
risk, and ongoing cost.

### The rungs, in order

| # | Technique | What it is |
|---|---|---|
| 1 | **Prompting** | Zero-shot task description first on reasoning models, with systematic versioning of prompts. |
| 2 | **Structured outputs** | Schema-constrained outputs or tool schemas for format failures — fix format without training. |
| 3 | **Few-shot prompting** | A few diverse canonical examples; skip step-by-step scaffolds on reasoning models. |
| 4 | **Stronger model** | A stronger model or enabled reasoning when the failure is capability, not knowledge. |
| 5 | **Cached long context** | Whole knowledge base in a cached prompt that fits the provider's documented context limit. Prefer retrieval for fact-seeking or freshness-critical data. |
| 6 | **Retrieval** | Hybrid plus contextual chunks plus rerank as the default, or agentic search, when the failure is missing information. |
| 7 | **Finetuning** | Used when the problem is *behavior* (irrelevant, unsafe responses), not missing knowledge or format. Largest boost combined with retrieval, at the highest complexity. |

### The diagnosis that gates every step up

Before moving to a higher rung, ask: **what kind of failure is this?**

- **Information failure** — the model is missing knowledge at inference time. Use retrieval or cached long context; more training data does not fix this.
- **Format failure** — the content is right but the shape is wrong → go to structured outputs.
- **Behavior failure** — the model knew it, but responded wrongly anyway → go to finetuning.

### Comparing two eval runs

Every rung-change decision rests on comparing two eval runs. Do it like this:

1. **Compare like with like.** Two scores are comparable only if eval-set
   version, rubric version and judge configuration (see "Pin judge
   configuration" in `references/evaluation.md`) are identical. After changing
   any of them, re-run the baseline on the new configuration — never compare
   against a number from an older run.
2. **Size the set before running.** Every 3× smaller difference needs roughly
   10× more items:

| Difference to detect | Paired items, ~50% power |
|---|---|
| 30% | ~10 |
| 10% | ~100 |
| 3% | ~1,000 |
| 1% | ~10,000 |

The table holds only for a paired comparison (about 20% of items flipping
between A and B) and finds a true effect of that size about half the time. For
80% power budget ~2× more; for two unpaired aggregates ~2.5–4× more per arm. If
the expected effect is ~1%, reframe the comparison around a more variance-rich
indirect metric (confidence calibration, latency) instead of end accuracy.

_Sources: Huyen, AI Engineering, Ch. 4; Miller, "Adding Error Bars to Evals",
arXiv:2411.00640._

### Error analysis first

Climb no rung without an eval in place. Start it from outputs, not from
metrics:

1. Sample about 100 traces from current behavior.
2. Take free-form notes on each trace (open coding).
3. Group the notes into a failure taxonomy (axial coding).
4. Count traces per category.
5. Fix cheap failures directly; write code checks or binary judges only for persistent categories.
6. Re-run the set on every change (CI).

## Part B — Progressive architecture: five build steps

Add a step only when its "Add it when" condition holds, even if you skip earlier
steps. A single-model app can add prompt caching without a router. The numbers
give the usual order.

- **1. Enhance and minimize context**
  - What it adds: Retrieval from text/image/tabular sources, tool outputs (web search, APIs); keep the smallest high-signal context — see Context engineering in `references/agents-and-tools.md`
  - Add it when: Always first — poor context is the most common cause of poor output
- **2. Put in guardrails**
  - What it adds: Input protection (prompt-injection detection, PII filtering) and output protection (hallucination/toxicity filters)
  - Add it when: As soon as real users can reach the system
- **3. Add router and gateway**
  - What it adds: Router sends each request to the right model (e.g. cheap model for simple queries); gateway unifies the interface across self-hosted models and APIs, centralizing load balancing, logging, caching, guardrails
  - Add it when: As soon as more than one model or provider is in use
- **4. Reduce latency with caches**
  - What it adds: Prompt cache for shared prefixes first; then exact cache for identical requests, semantic cache for similar ones; pick an eviction policy (LRU/LFU/FIFO). Order prompts static-first — system, tools, documents — dynamic content last; never interpolate timestamps or IDs into the prefix
  - Add it when: As soon as requests repeat, or individual calls are expensive
- **5a. Add predefined workflows**
  - What it adds: Chaining, routing, parallelization, orchestrator-workers, evaluator-optimizer — fixed paths where generated output feeds back into the system
  - Add it when: When the path through the system can be predefined
- **5b. Add autonomous agents**
  - What it adds: The model plans its own path and the system may take write actions
  - Add it when: Last: only when the path cannot be predefined, and only once eval, context (step 1) and guardrails (step 2) exist — agentic loops carry the most complexity, the biggest security risk, and the hardest evaluation

### Dependencies between the steps

The following dependencies apply only when both steps are present.

- Output checks for hallucination compare the answer against the retrieved
  context, so they need the context layer of step 1.
- Do not defer authorization to the guardrails of step 2: retrieval in step 1
  filters documents by the end user's permissions before they enter the
  context, because no prompt instruction or output filter keeps a retrieved
  document from the user who asked.
- When a router or gateway is added, enforce guardrails in front of it or in
  the gateway, so every model it can route to is covered, including the
  cheaper ones.
- An exact or semantic cache sits behind the input guardrails and is scoped to
  whatever changes the answer (user or tenant permissions, model); otherwise it
  skips the checks or serves one user's answer to another.
- Autonomous agents need guardrails on every write action before real users
  can reach them.

## Part C — Production monitoring and feedback

Track six metric families on top of classic service monitoring: latency
(TTFT, TPOT), quality, security and guardrails, user behavior, cost, and
drift. What each family measures, the patterns that signal trouble, and the
five implicit-feedback signals are in
[`references/evaluation.md`](references/evaluation.md#production-metrics-and-feedback).

All six rest on append-only logs (endpoint, sampling settings, full prompts as
sent, tool-call intermediate outputs, crashes) and on traces that reconstruct
each request. Redact PII before the logs leave the service
(`references/security.md`).

### Baseline checklist before calling anything deployment-worthy

For classifiers, use the baseline gate in `members/ml-project-lifecycle/SKILL.md` Part A, read via the `ai-ml` router. For generative apps, compare against these four instead: the current prompt and model version as the regression baseline, the strongest available model as the ceiling, a simple non-LLM heuristic or template, and a human expert. Ship only when the candidate beats the regression baseline and the heuristic, and the gap to the ceiling and the expert is acceptable for the use case.
