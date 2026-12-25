---
name: task-orchestrator
description: Route costly separable Codex tasks when both tokens and credits can be saved. Run isolated parallel text jobs with a lower-cost coordinator and live budget checks. Also supports explicit routing, usage audits and strategy comparisons. Skip routine tasks, local one-pass work and single queries.
---

# Task Orchestrator · 4.0

Keep the user's current chat model. Follow their budget, access, quality and model constraints. Workers never delegate or repeat setup. For advice, deterministic work or single-pass analysis, skip preflight and agents. Reuse valid evidence and combine independent reads. Keep decisions and final verification in the main chat.

## Choose a path

- Prefer direct work unless a split has a concrete advantage over efficient direct completion. Never inflate the baseline. For high risk, unknown permissions, a request to avoid agents or missing evidence, stay direct.
- For one substantial independent step use [adaptive routing](references/adaptive.md). Run `orchestrate.py plan --brief` once. Delegate only on a recommendation or explicit direction. Use the chosen model and effort with `fork_turns="none"` and a narrow assignment.
- For independent text, data or code artifacts and a shared integration step, use the [local team runner](references/team.md) if delegation is authorized and Codex CLI is available. The program dispatches isolated jobs, waits, meters and relays compact handoffs to a separate Sol coordinator. Never send the parent history. Run one command, avoid model-driven polling. Require the projected margin in both tokens and credits after reserves. Only an explicit user request for multiple agents permits `--force-team`. It never overrides budget, quality or permission limits.
- For a live run use only trusted briefs and expressly scoped inputs. Check the latest compatible release on eligible tasks per settings. Stop discretionary work on overrun, missing counters or failures. Include spent work before considering recovery. Never retry a whole team automatically.

## Finish

Inspect artifacts before using them. [Verify](references/checks.md) against original evidence. Add host usage to the team receipt once. For native assignments [measure](references/measurement.md) each completed worker once. Separate estimates from observed counts and subscription limits. Apply [local experience](references/harness.md) to matched tasks only. No paid experiments by default. [Local tools](references/tools.md) support files and audits. Give one coherent answer with material limitations and a route summary when requested.
