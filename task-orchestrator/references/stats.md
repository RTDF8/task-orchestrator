# Local routing statistics

The setup page preselects local statistics. A manual installation without flags leaves statistics off. Set `"statistics": true` in `skill-runtimes/task-orchestrator/settings.json` under your Codex profile to enable them. The profile defaults to `CODEX_HOME` or `~/.codex`. Pass `--codex-home PATH` to select another profile.

Use [automatic counter extraction](measurement.md) for completed workers with verifiable scope. Never record the same worker again manually. [Strategy evidence](harness.md) has its own report and reset command.

Record an observation only when the user has enabled statistics and direct counters are available for work actually performed. Measure the same scope for every observation in a group. Include tokens and time consumed by any retries in that scope. Input includes its cached portion. Output includes reported reasoning tokens once. Use wall-clock duration in seconds and count retries after the first attempt.

Use `pass` or `fail` when an applicable test or human acceptance establishes the result. Use `unknown` when verification is missing or inconclusive. Skip recording when the measured counters are unavailable. Use the actual model and effort and choose the task category and size consistently with the routing plan.

```text
python -I -B scripts/stats.py record --task code --size small --model gpt-6.2-sol --effort medium --input 1000 --cached 200 --output 100 --seconds 12 --outcome pass --retries 1
python -I -B scripts/stats.py report
python -I -B scripts/stats.py reset --yes
```

Run the examples from the skill directory. The numbers are illustrative. The accepted categories are `extract`, `code`, `visual`, `writing`, `research`, `planning`, `review`, and `data`. Sizes are `small`, `medium`, and `large`. Model IDs come from the bundled Standard rate card. Accepted efforts are `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`, `ultra`, and `persistent`.

The report groups samples by category, size, model, and effort. Success rate uses verified passes and failures. The retry rate is the share of all observations with at least one retry. Averages use all measured observations. Add `--credits` to estimate Standard credits from the bundled rates. Credits per verified success include the cost of verified failures and appear only when all verified observations in that group have estimates at the same rates and at least one passed. Use these figures as estimates. The report lists the rates in input, cached-input, and output order.

The skill stores one aggregate row per group in the local `statistics.sqlite3` database beside the settings file. It accepts fixed labels and numeric counters and makes no network requests. Turning statistics off hides existing groups from reporting and routing and stops recording. Run `reset --yes` to clear the aggregate rows, including while statistics are off.
