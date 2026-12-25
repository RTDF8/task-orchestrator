---
name: task-orchestrator
description: Route costly separable Codex tasks, check budgets and audit usage. Supports local text and file requests before a Codex turn, bounded model escalation and controlled comparisons. Skip setup for routine tasks or a single local pass.
---

# Task Orchestrator · 5.0

Respect access, budgets and explicit model choices. Keep the current chat model. A chat has already paid for its context. Never start a second chat just to route it. Workers do not delegate.

1. Reuse verified results only while sources, filters and requirements match. Prefer one local computation with checks. Return evidence and unresolved exceptions. Skip any model pass that duplicates a deterministic check.
2. For a request to run the [pre-turn gateway](references/fast.md), use it outside an existing model call when possible. Inside chat, use its offline operations only when useful. Only explicit authorization permits a live run. Require caller-supplied acceptance tests for cheaper model substitution. Escalate once on a failed check and count both attempts.
3. In chat, stay direct unless a split saves **at least 20% each in tokens and credits** against efficient direct work, including setup, waiting, retries, verification and the reply. Keep uncertain or high-risk decisions with the user and primary model. For one separable step [plan once](references/adaptive.md). Use the recommended available model and effort with `fork_turns="none"` and a narrow brief. [Measure](references/measurement.md) each worker once.
4. For independent required artifacts use the [team runner](references/team.md) only with authorization and verified host counters. Never force a team unless explicitly requested. Stop new work on missing meters or budget exhaustion. Never repeat a whole run automatically.

[Verify](references/checks.md) the complete result against original evidence. Apply [experience](references/harness.md) to matched tasks only. Report usage, remaining limits and estimates separately. Check compatible releases per settings for eligible runs. [Local tools](references/tools.md) support files and audits. Give one coherent answer with material limitations.
