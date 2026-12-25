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

<p align="center"><strong>Keep the decisions in your main chat. Delegate the work that pays off.</strong></p>

<p align="center">
  <a href="https://github.com/RTDF8/task-orchestrator/archive/refs/heads/main.zip"><strong>Download ZIP</strong></a> ·
  <a href="INSTALL.md">Installation</a> ·
  <a href="EXAMPLES.md">Run the examples</a> ·
  <a href="task-orchestrator/SKILL.md">Read the skill</a>
</p>

> Can we roll out the new sign-up flow to everyone? Check the acceptance criteria against the pull requests, test results and bug reports. List anything that blocks release.

Your main model defines what would block the rollout. When the handoff pays off, a lower-cost agent maps each criterion to the relevant pull requests, tests and open bugs. The main model checks the sources, distinguishes a missing test from a failed one and recommends shipping or holding the release.

For a one-line edit, Codex just makes the edit.

## Get started

[Download and extract the ZIP](https://github.com/RTDF8/task-orchestrator/archive/refs/heads/main.zip). You need Python 3.11+ with venv and pip. We recommend 3.13. Review the [installer](install.py) and [profile rule](task-orchestrator/scripts/activate.py) before running them.

| System | From the extracted folder |
| --- | --- |
| Windows | Double-click `Install-Windows.cmd` or run `py -3.13 -I -B install.py` |
| macOS / Linux | Run `python3 -I -B install.py` |

The default installer adds the skill, installs optional readers in an isolated Python environment and backs up existing instructions before adding a marked rule to your Codex profile. It uses a nonempty `AGENTS.override.md` first, then `AGENTS.md`. This affects **all projects in that profile**. Your selected chat model stays in place.

Open a new Codex chat and try this without naming the skill.

> Review this repository's installation instructions. Compare them with the installer, list any mismatches and draft a corrected paragraph. Leave the files unchanged.

Look for `task-orchestrator/SKILL.md` in the activity trace. The rule asks Codex to load the skill for multistep tasks. An agent launch is optional. For an explicit request, prefix your prompt with `$task-orchestrator`. Restart Codex if discovery needs a refresh.

## How it chooses

| Request | What stays in the main chat | What can move elsewhere |
| --- | --- | --- |
| Fix a typo | The whole edit | Nothing |
| Debug an intermittent failure | Hypothesis, fix and regression check | Search local logs and isolate a reproduction |
| Decide whether to roll out sign-up changes | Assess risk and recommend whether to ship | Match acceptance criteria to pull requests, tests and open bugs |
| Reconcile exports | Decide grouping rules and verify exceptions | A local script totals every row |

The skill checks available models and reasoning levels. It weighs task difficulty, the cost of mistakes, cached input, output, context transfer and retries. The main chat keeps the final check. You can ask it to skip agents or use a specific model. Available controls vary by client and profile.

## How the skill picks the lower-cost option

**Task Orchestrator compares suitable options before launching a worker.** Among options that meet your quality requirements and constraints, it favors the lowest estimated total cost. The estimate accounts for cache reuse, handoff, review and possible retries.

The skill is active in both columns. It estimates two ways to do each task and chooses one. Both examples use the same pair of models and the same handoff assumptions.

| Task | Main model only | With a worker | Skill’s choice |
| --- | ---: | ---: | --- |
| Change a button label | **0.2600** | 0.9972 | Edit directly |
| Collect results from many test reports | 11.3900 | **5.8169** | Delegate extraction |

These are **simulated Codex Standard credits** using the [bundled rates](task-orchestrator/scripts/standard.json) from 2026-12-25. Actual token use, quality, account limits and charges can differ. The calculator models cache misses and cannot force a cache hit. [Reproduce both estimates](EXAMPLES.md) or check the [current rates](https://learn.chatgpt.com/docs/pricing).

## Your controls

- **Skip the profile edit** with `--no-global-rule`. To remove an existing managed rule, run the installer with `--remove-rule`. The skill stays installed.
- **Install offline** with `--core-only`. This skips optional libraries. The profile rule is still added unless you opt out.
- **Use the built-in skill installer** to copy just [the skill folder](task-orchestrator). To add the profile rule separately, follow [the activation steps](INSTALL.md#skill-only).
- **Keep data transfers small.** Document search and spreadsheet totals run locally. The pricing request sends no task content. Codex still processes prompts and any excerpts you share under your account settings. The chat audit runs only on request.

[Installation and removal](INSTALL.md) · [Local tools](task-orchestrator/references/tools.md) · [Verification checklist](task-orchestrator/references/checks.md) · [Offline tests](tests)

## License

[BSD Zero Clause (0BSD)](LICENSE) · You may use, change and distribute this project for any purpose, including commercial use, without an attribution requirement. Dependencies retain their own licenses.
