<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <a href="README.es.md">Español</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center"><img src="assets/flow.svg" width="100%" alt="Task Orchestrator · Codex Skill"></p>

<h1 align="center">Task Orchestrator for Codex</h1>

<p align="center">
  <a href="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml"><img src="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml/badge.svg?branch=main" alt="Offline tests"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.11%2B-326891" alt="Python 3.11+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-0BSD-177665" alt="0BSD"></a>
</p>

<p align="center"><strong>Plan multi-step work in Codex, test strategies on the current task, and reuse verified local experience.</strong></p>

<p align="center">
  <a href="https://rtdf8.github.io/task-orchestrator/"><strong>Install in Codex</strong></a> ·
  <a href="https://github.com/RTDF8/task-orchestrator/releases/latest">Release ZIP</a> ·
  <a href="INSTALL.md">Installation</a> ·
  <a href="EXAMPLES.md">Run the examples</a> ·
  <a href="task-orchestrator/SKILL.md">Read the skill</a>
</p>

> Can we roll out the new sign-up flow to everyone? Check the acceptance criteria against the pull requests, test results and bug reports. List anything that blocks release.

Your main model defines what would block the rollout. When the handoff pays off, a lower-cost agent maps each criterion to the relevant pull requests, tests and open bugs. The main model checks the sources, distinguishes a missing test from a failed one and recommends shipping or holding the release.

For a one-line edit, Codex just makes the edit.

## Get started

The setup page starts in English with the profile rule, automatic updates and local statistics selected. You can change the language and clear any option before sending.

The install page opens a new chat in your local Codex app with the installation request filled in. Send the request to start. If the app doesn’t open, copy the request from the page and paste it into a new Codex chat. No Git is needed.

You can also paste one link to the [agent installation guide](INSTALL_FOR_AGENTS.md) into a chat with an AI agent that can run local commands. The agent may ask you to confirm.

To install yourself, download and extract **`task-orchestrator-X.Y.Z.zip`** from the [latest release](https://github.com/RTDF8/task-orchestrator/releases/latest). You need Python 3.11+ with venv and pip. We recommend 3.13. Review the [installer](install.py) and [profile rule](task-orchestrator/scripts/activate.py) before running them.

| System | From the extracted folder |
| --- | --- |
| Windows | Double-click `Install-Windows.cmd` or run `py -3.13 -I -B install.py` |
| macOS / Linux | Run `python3 -I -B install.py` |

Upgrade from 4.x or earlier with the reviewed 5.0 installer and `--update`. Major versions require this one-time step. Existing preferences and custom instructions are protected.

The default installer adds the skill, installs optional readers in an isolated Python environment and backs up existing instructions before adding a marked rule to your Codex profile. It uses a nonempty `AGENTS.override.md` first, then `AGENTS.md`. This affects **all projects in that profile**. Your selected chat model stays in place.

Open a new Codex chat and try this without naming the skill.

> Review this repository's installation instructions. Compare them with the installer, list any mismatches and draft a corrected paragraph. Leave the files unchanged.

The profile starts with direct work. Local checks can finish without reading the skill or launching an agent. For an explicit request prefix your message with `$task-orchestrator`.

## How it chooses

| Request | What stays in the main chat | What can move elsewhere |
| --- | --- | --- |
| Fix a typo | The whole edit | Nothing |
| Debug an intermittent failure | Hypothesis, fix and regression check | Search local logs and isolate a reproduction |
| Decide whether to roll out sign-up changes | Assess risk and recommend whether to ship | Match acceptance criteria to pull requests, tests and open bugs |
| Reconcile exports | Decide grouping rules and verify exceptions | A local script totals every row |

For delegated work, the skill considers models and reasoning levels currently available to your Codex client and profile. It looks for options that meet the task’s quality requirements and have applicable pricing. It weighs the cost of mistakes, cached input, output, context transfer and retries. The main chat keeps the final check. You can ask it to skip agents or use a specific model.

## What’s new in 5.0

**Measured on 20 standalone requests.** Both arms passed 20/20. The gateway used 45.97% fewer tokens and 51.25% fewer estimated Standard credits. Excluding eight exact local operations, the savings were 22.25% and 38.85%. Four large logs and exports drove most of that gain. Two requests cost slightly more. [Results and limits](BENCHMARKS.md)

**Before a chat.** The [optional file gateway](task-orchestrator/references/fast.md) can answer a precise CSV, JSON or text question locally. For example, `Sum column "hours".` returns the exact total with a receipt. A miss is offline by default. Allow subscription use explicitly with `--execute`.

**One attempt at a time.** Supply an acceptance contract to try a qualified lower-cost model. If the check fails, the primary model gets one attempt within budget. The receipt includes both. Without a contract, a model request stays with the primary model.

**In a regular chat.** The profile rule favors reuse and local checks. An installed skill cannot avoid the first chat turn. The [paired evaluation](BENCHMARKS.md) measures the separate gateway. Its numbers do not predict savings across all Codex chats.

**A lower-cost coordinator.** A separate Sol session integrates independent work. The main model sets acceptance criteria and checks the result.

**Programmatic orchestration.** Python dispatches jobs, waits and collects artifacts. Each isolated session receives just its assigned text. Usage events can stop optional work and hold the next phase. Single turns can exceed the remaining allowance.

The [team runner](task-orchestrator/references/team.md) requires a compatible Codex CLI and ChatGPT login. Dry runs use no model. Live execution consumes subscription usage.

**Skip unnecessary setup.** Combine file reads, calculate and check locally, and keep only essential evidence in context. A verified loss in quality, token savings or credit savings withdraws a learned choice.

**Check a strategy on the current task.** When a strategy check fits the task and budget, the harness proposes an approach, probes it with a bounded check, composes the result and verifies it against the acceptance criteria. It supports deterministic text previews and structured strategies. An experiment adds no automatic model calls and must avoid repeating actions with side effects.

**Set an experiment budget.** Extra estimated cost is capped at 15% of the baseline in Performance, 5% in Balanced, 1% in Economy and 0% in Critical. Adaptive uses the cap for its effective mode. Multi-step forecasts account for cached input and remain estimates.

**Reuse verified local experience.** With local statistics enabled, a strategy can become preferred after two wins supported by verified paired evidence. That preference can be rolled back. Metering requires measured counters. Learning updates a local strategy preference and leaves model weights untouched.

Task Orchestrator’s harness is an independent implementation inspired by Google Research’s work, with no vendor dependency or affiliation. [Harness](task-orchestrator/references/harness.md) · [Measurement](task-orchestrator/references/measurement.md) · [Forecasts](task-orchestrator/references/forecast.md) · [Research repository](https://github.com/google-research/harness2) · [Paper](https://arxiv.org/abs/2610.14224)

## Routing modes

| Mode | When to use it |
| --- | --- |
| **Adaptive** (default) | Adjusts to the remaining quota in each usage window Codex can report. Falls back to Balanced when account data is unavailable. |
| **Performance** | Gives more weight to capability and quality. |
| **Balanced** | Balances expected quality and cost. |
| **Economy** | Gives more weight to conserving usage within the quality requirements. |
| **Critical** | Conserves scarce usage by prioritizing lower-cost options that still meet quality and risk requirements. |

Codex sessions on the same subscription share account usage. The credit estimates below describe individual tasks and are separate from the account’s remaining limits. Context compaction keeps the state needed to resume work when the conversation is condensed. [Adaptive routing](task-orchestrator/references/adaptive.md) · [Cost-model benchmarks](BENCHMARKS.md)

## How the skill picks the lower-cost option

**Task Orchestrator compares suitable options before launching a worker.** Among options that meet your quality requirements and constraints, it favors the lowest estimated total cost. The estimate accounts for cache reuse, handoff, review and possible retries.

The planner requires at least **20% savings in both tokens and credits** after setup, retries and verification in every mode. With equal context or missing evidence, work stays in the main chat. The second example assumes an isolated worker can avoid replaying a large conversation.

| Task | Main model only | With a worker | Skill’s choice |
| --- | ---: | ---: | --- |
| Change a button label | **0.2600** | 8.2929 | Edit directly |
| Collect results from many test reports | 25.8900 | **13.9894** | Delegate extraction |

These examples illustrate the routing cost model. The figures are **simulated Codex Standard credits** using the [bundled rates](task-orchestrator/scripts/standard.json) from 2026-12-25. Actual token use, quality, account limits and charges can differ. The calculator models cache misses and cannot force a cache hit. [Reproduce both estimates](EXAMPLES.md) or check the [current rates](https://learn.chatgpt.com/docs/pricing).

## Your controls

For example, run this from the installed skill folder to use Adaptive mode and opt into automatic updates and local statistics.

```sh
python -I -B scripts/orchestrate.py configure --mode adaptive --updates auto --statistics on
```

- Manual installs default to notifications. `--updates auto` checks compatible releases on `plan --brief` or `start` at most once per UTC day. `--updates manual` disables checks.
- **Local statistics** start off for manual installs. `--statistics on` stores aggregate statistics on this device without prompts or identifiers.
- **Skip the profile edit** with `--no-global-rule`. To remove an existing managed rule, run the installer with `--remove-rule`. The skill stays installed.
- **Install offline** with `--core-only`. This skips optional document readers. The profile rule is still added unless you opt out.
- **Use the built-in skill installer** to copy just [the skill folder](task-orchestrator). To add the profile rule separately, follow [the activation steps](INSTALL.md#skill-only).
- **Keep data transfers small.** Document search and spreadsheet totals run locally. The pricing request sends no task content. Codex still processes prompts and any excerpts you share under your account settings. The chat audit runs only on request.

[Installation and removal](INSTALL.md) · [Local tools](task-orchestrator/references/tools.md) · [Verification checklist](task-orchestrator/references/checks.md) · [Offline tests](https://github.com/RTDF8/task-orchestrator/tree/main/tests)

## License

[BSD Zero Clause (0BSD)](LICENSE) · You may use, change and distribute this project for any purpose, including commercial use, without an attribution requirement. Dependencies retain their own licenses.
