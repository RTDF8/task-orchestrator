# Adaptive harness

An original, bounded implementation informed by [Harness² from Google Research](https://github.com/google-research/harness2) and the [research paper](https://arxiv.org/abs/2610.14224). This project keeps Codex as the execution environment. It uses no Google runtime, training, cloud account or credentials. The research benchmarks measure a different system. No published improvement is assumed here.

## Two feedback loops

For the current task, propose a general change and a task-specific change. Probe both on the same input. Compose only compatible edits. Verify a composition independently before selecting it. Keep the existing workflow on a tie, failed check or an unmatched comparison. For future tasks, reuse only locally supported policies for the current task type and size. An adopted policy is a list of actions from a fixed vocabulary. No arbitrary shell fragments, templates from source data or automatic edits to instructions are allowed.

All examples use the installed skill directory as a path prefix. Use `py -3.13` on Windows. Use the **effective** mode from [preflight](adaptive.md), which considers live windows. A standalone command defaults to the saved mode, with Balanced as the fallback for Adaptive. All examples work offline. The commands never launch models.

~~~sh
python3 -I -B scripts/harness.py propose --task research --size medium --mode balanced --baseline 12 --spent 0.1 --next-cost 0.4 --signal overrun
~~~

This gives two candidate strategies, their combination, any learned policy, instructions and a budget check. A high forecast error suggests a checkpoint. Other signals include cache misses, repeated work, failed checks and growing context. Read the diagnosis as a hypothesis. Check the first slice before expanding. Recalculate with [the forecast](forecast.md) and [measured worker data](measurement.md). For example, when a lookup expands into many requests, compare batched extraction with a narrowly filtered pass on the same sample.

### Additional model budget

| Effective mode | Maximum extra estimated credits as a share of the initial full-task estimate |
| --- | ---: |
| Performance | 15% |
| Balanced | 5% |
| Economy | 1% |
| Critical | 0% |

Use a single fixed initial estimate for the whole task. Include all trials, failed attempts, judging and coordination already spent or reserved across workers in `--spent`. Pass the estimate of the next trial to `--next-cost`. A missing baseline or next estimate grants no extra model budget. A route plan also accepts `--probe-spent` and `--next-probe`. These are local planning checks, not provider-side spending limits. Never start a paid experiment solely because it fits. No discretionary probes in Critical mode or with elevated or high risk. Keep required validation even if exploration stops. Do not retry side effects. User-authorized comparisons across complete runs have their own scope and budget.

### Executable local example

~~~sh
python3 -I -B scripts/harness.py log build.log --match "release" --match "terminal" --chars 4200 --mode balanced --task code --size medium
~~~

The log adapter reads a local UTF-8 file once (up to 4 MiB and fewer than 150,000 newline separators). It sanitizes common secrets as a precaution. Review sensitive sources locally. Each repeated `--match` adds a case-insensitive literal with OR semantics. Every marker must occur. The adapter also preserves recognized failure lines. It evaluates a numbered source, a deduplicated view, a focused view with neighbors, and a composed view. The shortest view preserving the target lines wins. A previously learned matching view breaks ties. Critical and higher-risk tasks get one focused pass. Use the original evidence if `scope_complete` is false or the context around a line matters.

The metric is the number of characters in the numbered view before the display cap. It does not measure tokens, latency or task-level quality. Probing uses local CPU only. If the task is specifically to preserve those lines, add `--record` with local statistics on. Only complete, unredacted, smaller previews with explicit markers qualify. Replaying a source cannot supply a second win for the same policy. Do not record this proxy as a successful downstream release decision.

### Other tasks and matched evidence

Pipe the following example JSON into `python3 -I -B scripts/harness.py compare --task research --size medium --mode balanced`. Omit `--record` for practice or a dry run. The same interface supports writing, development, data work and other task types. This illustration uses already available comparable slices, with a different full-task estimate.

~~~json
{
  "matched": true,
  "verified": true,
  "source": "prior",
  "budget_base": 20,
  "spent_before": 0.1,
  "overhead": 0.05,
  "overhead_tokens": 400,
  "facts": {"expected": 1.5, "actual": 2.8, "passed": true},
  "baseline": {"cost": 2, "tokens": 20000, "passed": true, "checks": [true, true, true]},
  "trials": {
    "general": {"cost": 1.7, "tokens": 17000, "passed": true, "checks": [true, true, true]},
    "domain": {"cost": 1.3, "tokens": 13000, "passed": false, "checks": [true, false, true]},
    "combined": {"cost": 1.4, "tokens": 14000, "passed": true, "checks": [true, true, true]}
  }
}
~~~

- Use identical fixed inputs, scope, model settings and rubric. A distinct measurement must exist for every submitted alternative. Set `passed` from mandatory tests and `checks` from the same ordered boolean rubric. Mark `verified` only after independent verification. An unsuccessful baseline needs repair before comparing costs.
- The fixed signals derive from failed hard checks, retries, actual cost above 125% of forecast, context growth or less than 20% cached input. The plan exposes the action set per name. Pass the same facts as the signal used to select the approach. Submit `learned` when testing the active set. Missing or untested blends never inherit the separate gains of their components.
- For model comparisons, include positive integer `tokens` in every row and a nonnegative integer `overhead_tokens` for extra work. Include cached tokens once. If token data is missing, keep the baseline and skip learning. A candidate must improve both totals after overhead. The local log preview compares characters for its narrow evidence-preservation task only.
- Price each result in the same credits, including retries. `overhead` covers shared incremental coordination and evaluation. Use `prior` only for existing independent measurements. For `pilot`, the budget check counts every additional candidate cost plus overhead and previous spend. `extra_credits` reports that total. The decision ranks reusable workflows at their own cost plus overhead. It is not a claim that this exploratory run saved money.
- The CLI checks declared numbers and gates. It cannot certify the truth of caller-provided observations. A failed gate, lower rubric score or no net gain prevents selection. The best accepted score wins, then lower cost. An over-budget run cannot teach a new policy.

## Personal experience, rollback and privacy

Experience uses the same local statistics opt-in. The library stores fixed labels, counts, relative gains, version transitions and duplicate-suppression fingerprints in `skill-runtimes/task-orchestrator/experience.sqlite3`. It never writes the source text, answers or task instructions. Identical numeric comparisons are treated as repeats. Confirmation requires two distinct supporting wins in one group. A verified loss of quality or a failure to reduce either measured total withdraws the preference immediately. A supported predecessor can return. Two fresh wins are needed to reinstate the withdrawn strategy. The model still checks relevance and permissions before applying advice. The skill and global rules stay unchanged.

~~~sh
python3 -I -B scripts/experience.py report
python3 -I -B scripts/experience.py rollback --task research --size medium
python3 -I -B scripts/experience.py reset --yes
~~~

Reset affects only strategy evidence. [Statistics](stats.md) and [software releases](adaptive.md) have separate controls. Disabling statistics stops both personal learning and reuse. Shared GitHub releases never include the local databases.
