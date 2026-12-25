---
name: task-orchestrator
description: Route expensive separable work in Codex when both tokens and credits can be saved. Also supports explicit routing, usage audits and strategy comparisons. Skip routine tasks, local one-pass work and single queries.
---

# Task Orchestrator · 3.1

Keep the current chat model. Respect user constraints, permissions, specialist skills and required checks. Workers never delegate or repeat setup. For advice, direct work or one-pass analysis, skip planning, probes, measurements and extra agents. Use only a requested tool if applicable.

## Decide before spending

Combine independent reads, filter at source and verify locally. Reuse valid evidence. If one reliable pass suffices, stop here. Require a concrete reason a worker can process much less context than a **well-optimized direct solution**. Keep high-risk decisions in the main chat.

For a credible split, check eligible models and efforts. Once per task use Python 3.11+ from outside the installed skill, replacing placeholders with current estimates:

~~~sh
python3 -I -B <skill>/scripts/orchestrate.py plan --brief --task TASK --size SIZE --risk RISK --leader MODEL --eligible ID ... --work INPUT CACHED OUTPUT --worker-work INPUT CACHED OUTPUT
~~~

Include cumulative context, setup, handoff, retries and final checks. Raise defaults for larger contexts. [Options, native snapshots and updates](references/adaptive.md). On update reload once. Missing evidence, warnings or inadequate savings mean direct work. Apply relevant supported strategies only. Never spend on discretionary experiments automatically.

**Delegate only a recommended substantial step** unless explicitly directed otherwise. Use one isolated worker (`fork_turns="none"`, selected model and effort). Give the goal, permitted sources, scope, checks and compact return format. Default to read-only work. Reuse that worker for corrections.

## Finish

[Verify](references/checks.md) against primary evidence. With statistics on, [measure assigned workers](references/measurement.md) once after verification. [Compare strategies](references/harness.md) only with matched evidence. [Local tools](references/tools.md) support large files and usage audits. Preserve essential evidence and disclose limitations. Include a short route summary if `show_report` is enabled.
