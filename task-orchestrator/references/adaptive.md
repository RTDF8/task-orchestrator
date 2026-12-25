# Adaptive routing in Task Orchestrator 4.0

Version 3 adds [tested strategies and local experience](harness.md), [growing context estimates](forecast.md) and [completed worker measurements](measurement.md).

The coordinator uses Python 3.11+ for a structured decision and the client's own delegation tools. A recommendation by itself cannot launch workers, change the subscription or enforce a hard limit. An installed skill relies on Codex following its instructions.

For independent text deliverables, see the [4.0 team supervisor](team.md). The single-worker planner below remains available.

## Start with direct work

Keep simple questions, deterministic analysis and local transformations on the direct path. Skip setup entirely. Even a long file can be a one-pass job. Combine independent reads and do calculations and checks together when feasible. Bound previews, keep the full input available for verification and resolve discrepancies.

For substantial work, first identify a way to reduce cumulative context compared with an efficient direct solution. If a separate worker can avoid enough repeated context, run `plan --brief` once. It combines the release check, subscription snapshot, strategy lookup and decision. Use `start` separately only for diagnostics. A brief plan excludes the model catalog and rejected candidates. Remove `--brief` for diagnostics without an update check.

Run from the project directory, outside the installed skill. Substitute the absolute installed scripts directory for `S`. On Windows use `py -3.13` or the installed Python interpreter. `CODEX_HOME` defaults to `~/.codex`. Put `--codex-home PATH` before the command to target another profile.

~~~sh
python3 -I -B "$S/orchestrate.py" start
python3 -I -B "$S/orchestrate.py" status --offline
python3 -I -B "$S/orchestrate.py" configure --mode adaptive --updates auto
~~~

`start` checks for a compatible release if enabled and reads current limits and available models. `status` never checks for releases. `--offline` skips network and App Server access. Without a supplied snapshot the bridge reads `account/rateLimits/read` and `model/list` from a temporary Codex App Server process using the active environment. It starts no model turn. If cold startup is slow, prefer client tools or run `bridge.py --timeout 45` separately. Avoid repeating a failed probe on the same task.

Prefer native usage and subagent tools when available. Pass only the fields below on standard input to `plan --brief --stdin`. A picker can list models unavailable to subagents. Always check actual worker permissions. Use the Codex bucket only. Map `usedPercent` to `used_percent`, `windowDurationMins` to `minutes` and `resetsAt` to `resets_at` in Unix seconds when known. `bridge.py --stdin` can normalize a local usage-tool response. Keep raw account details out of arguments, files and reports. Missing lists can be empty. This example uses synthetic data.

~~~json
{"windows":[{"used_percent":88,"minutes":300}],"models":[{"id":"gpt-6.2-sol","efforts":["low","medium","high"]}]}
~~~

## What changes with the budget

For each unexpired account window compute the percentage left. Adaptive chooses the most conservative applicable mode. At 10% or less it uses Critical. At 30% or less it uses Economy. It also uses Economy if the fraction left is less than 65% of the fraction of time left in a known window. Otherwise it uses Balanced, including if no windows are available. Performance is an explicit choice. These thresholds are tunable heuristics in [policy.json](../scripts/policy.json).

| Mode | Minimum saving in each of tokens and credits | Lowest effort before task checks | Initial preview, characters |
| --- | ---: | --- | ---: |
| Performance | 20% | High | 4,500 |
| Balanced | 10% | Medium | 2,800 |
| Economy | 10% | Low | 1,800 |
| Critical | 10% | Low | 1,000 |

Use the preview as a first pass. In Critical mode prefer one deterministic tool and avoid speculative parallel work. Verify necessary details even when the preview budget is low. Code needs Medium or higher. Elevated risk requires High or above and excludes Luna. Keep high-risk decisions in the main chat.

Other sessions can consume the same account windows. Never convert token counts or a change between two readings into the exact subscription cost of one task. [Standard credits](https://learn.chatgpt.com/docs/pricing) are a separate comparison unit. API billing, other service tiers and remaining subscription capacity need separate evidence.

## Reproduce a decision

With the JSON example above on stdin, the following offline simulation tests a sizeable coding task. For real work substitute the actual main model and eligible workers. Remove `--offline` for the current UTC day's public rates. Use `--mode economy` on an individual command to override the mode for that decision only.

~~~sh
python3 -I -B "$S/orchestrate.py" plan --brief --offline --stdin --task code --size large --leader gpt-6.3-astra --eligible gpt-6.2-sol --work 200000 100000 3000 --worker-work 60000 0 1500 --fixed 12000 9000 1200
~~~

- Each triple is total input, cached subset, output including reasoning once. `--fixed` covers shared leader work. `--work` is the separable part if done directly. `--worker-work` overrides it for the worker. Include briefing, return and verification in `--leader-extra` and worker setup in `--worker-extra`. Set `--setup` for extra coordinator turns and the context they replay. Defaults reserve 32,000 input and 300 output for planning, 1,200 and 200 for handoff and review, 18,000 and 150 for worker startup. These are conservative starting assumptions for an illustrative desktop workflow. Use actual measurements where available, including larger contexts. Count each overhead once. For a growing main context use [forecast options](forecast.md). `--worker-work` always represents one entire attempt.
- Count input plus output once for each component. The direct total includes fixed work and the full direct workload. The routed total includes fixed work, setup, review and the worker workload plus startup multiplied by `1 + retry`, rounded up. Compare credits separately including cache loss. Equal workload by default means there is no token saving. A smaller worker input needs evidence, such as a prior measurement or an independently sized subset. A significant underforecast warning also blocks delegation. The rate calculator `route.py` alone cannot make this decision.
- `--miss` defaults to 1, assuming all previously cached worker input loses the discount. `--retry` defaults to 0.15 for one extra worker pass. Both are fractions. The skill cannot force a cache hit. [Examples and formula](tools.md).
- `--eligible` contains only models that can handle this specific job. Known prices alone do not qualify a model. Missing rates or an unknown policy lead to direct work if no acceptable alternative remains. Each worker must clear the savings margin including overhead. Ties stay in the chat.
- `--task` accepts extract, code, visual, writing, research, planning, review or data. `--size` is small, medium or large. `--risk` is normal, elevated or high. `--no-agents` forces direct work.
- [Local statistics](stats.md) are off by default. When enabled, after ten verified outcomes for the same task, size, model and effort, a pass rate below 85% disqualifies that route. Observed retries, input, uncached input and output can raise the estimate. A large mismatch can trigger a warning after the first verified example. Unavailable counters mean no observation.
- `configure --show-report on` requests a short user-facing routing summary. Include the effective mode, selected route and reason, and label estimated credits.

## Updates and an optional session hook

The setup page preselects automatic updates. Manual installations without flags default to `notify`. `configure --updates auto` opts into replacing the installed skill from stable releases in RTDF8/task-orchestrator. `configure --updates manual` disables automatic checks. A bare folder copy has no integrity baseline. Use the installer once before enabling updates.

Checks run at most once per UTC day at `plan --brief` or `start`. Direct work has no update check. To check now run `python3 -I -B "$S/update.py" --check --force`. In auto mode that can install a release. Add `--mode notify` to check without installing. Run `python3 -I -B "$S/update.py" --rollback` to restore the previous automatic update and hold the reverted release. Run both commands outside the installed skill directory.

Auto mode trusts this GitHub publisher. It checks the asset against GitHub's SHA-256 digest. The digest verifies integrity and provides no independent signature. A different major version, a changed dependency list, unexpected files or edits require manual review. Backups and preferences stay in the profile. No global instruction file, hooks or Python dependencies are changed by an automatic release.

Optionally use the [Codex SessionStart hook](https://learn.chatgpt.com/docs/hooks) for an earlier update check. Generate a snippet with `python3 -I -B "$S/orchestrate.py" hook-config` using a permanent interpreter. Review and merge only the new entry into the active profile's `hooks.json`, preserving other entries. Approve the hook in Codex where required. It runs only for startup or resume, ignores chat content and shares the same daily check. Remove this entry before uninstalling. No hook is installed by default.
