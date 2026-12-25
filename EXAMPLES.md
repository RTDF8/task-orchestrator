# How Task Orchestrator chooses where to run a task

[Overview](README.md) · [Русский](README.ru.md) · [All flags](task-orchestrator/references/tools.md)

## Answer a file question locally

Create `work.csv` containing the following table.

```csv
ticket,hours
DEV-23,1.25
DEV-24,0.75
```

Run from the root of the extracted release. No network or Codex login is needed.

```sh
python3 -I -B task-orchestrator/scripts/fast.py 'Sum column "hours".' --file work.csv
```

The result contains `"answer":"2.00"` and a receipt with no model calls. Change the question to require a filter and the program returns `needs_model`. A miss does not silently consume credits. See [verified reuse, acceptance tests and escalation](task-orchestrator/references/fast.md) before enabling live turns.

## Try the team runner

Use the [manifest and dry-run guide](task-orchestrator/references/team.md) to compare a team with a direct estimate. Live execution requires an explicit execution flag and consumes subscription usage.

## Reproduce the single-worker decision

Run `python3 -I -B tools/benchmark.py` from this repository. On Windows use `py -3.13`. The [seven offline scenarios](BENCHMARKS.md) exercise the installed planner logic with temporary settings and no model calls.

A small label change stays in the main chat at 0.2600 estimated Standard credits. Delegation with the default setup allowance would cost 8.2929. In normal use this edit skips planning completely.

For a large test report, the synthetic main chat would use 216,200 tokens including repeated context. A qualified worker receiving only the relevant material brings the estimate to 138,498 tokens including setup and possible retries. Estimated credits fall from 25.8900 to 13.9894. If the worker sees the same workload or savings lack evidence, work stays in the main chat. [Assumptions](task-orchestrator/references/adaptive.md).

## Inspect prices separately

The two historical examples below use `route.py` for credit arithmetic with different assumptions. They omit the 3.1 setup reserve and use the same workload for both models. The 3.1 planner would keep both tasks direct because the handoff adds tokens. Use `orchestrate.py plan` for routing.

These two scenarios run offline from a fresh checkout. They use the [2026-12-25 rate snapshot](task-orchestrator/scripts/standard.json) and synthetic token counts. No Codex session, private files or model calls are needed. Use Python 3.11+ and replace `python3` with `py -3.13` on Windows.

## 1. Change a button label in the main chat

~~~sh
python3 -I -B task-orchestrator/scripts/route.py --offline --leader gpt-6.3-astra --eligible gpt-6.2-sol --work 800 0 100 --leader-extra 2500 0 250 --worker-extra 1500 0 300 --miss 0.1 --retry 0.15
~~~

| Cost in Standard credits | Main chat only | With a worker |
| --- | ---: | ---: |
| Estimate | **0.2600** | 0.9972 |

The main chat's handoff and review alone cost 0.7500 credits. Completing this small edit directly is cheaper even before the worker starts.

## 2. Price a hypothetical review of test reports

~~~sh
python3 -I -B task-orchestrator/scripts/route.py --offline --leader gpt-6.3-astra --eligible gpt-6.2-sol --work 80000 50000 3000 --fixed 12000 9000 1200 --leader-extra 2500 0 250 --worker-extra 1500 0 300 --miss 0.1 --retry 0.15
~~~

| Cost in Standard credits | Main chat only | With a worker |
| --- | ---: | ---: |
| Main chat work common to both paths | 1.8900 | 1.8900 |
| Extra handoff and review | 0 | 0.7500 |
| Extraction including worker overhead when applicable | 9.5000 | 3.1769 |
| **Total** | **11.3900** | **5.8169** |

**For a hypothetical split, keep the release decision in the main chat.** For the new sign-up flow, ask the worker for one row per acceptance criterion. These fictional rows illustrate the difference between a failure and missing evidence.

| Acceptance criterion | Evidence | What the main chat checks |
| --- | --- | --- |
| An expired link offers a retry | The latest test failed on the release build | Reproduce the failure and check whether it blocks launch |
| Resending a link invalidates the first one | No matching test in the reports | Check for coverage elsewhere and request a targeted test if needed |

The main chat verifies the evidence against the release build before recommending a rollout. The estimate assumes the worker can meet the required quality.

### Check the arithmetic

Each triple means **total input, cached part of that input, output including reasoning**. These are the example rates per million tokens.

| Model | Uncached input | Cached input | Output |
| --- | ---: | ---: | ---: |
| GPT-6.3 Astra | 200 | 10 | 1000 |
| GPT-6.2 Sol | 50 | 2.5 | 250 |

- The worker loses 10% of the 50,000 cached tokens. That leaves 45,000 cached and 35,000 uncached. Add 1,500 uncached tokens for instructions and 300 output tokens for the handoff.
- One worker pass costs `(36500 × 50 + 45000 × 2.5 + 3300 × 250) / 1000000 = 2.7625`.
- With a 15% chance of one extra pass, the expected worker cost is `2.7625 × 1.15 = 3.176875`.
- Add the main chat's work and review to get `1.89 + 0.75 + 3.176875 = 5.816875`.

Real workloads can require different output lengths and reasoning effort. Use `--worker-work` to model that difference. Try `--miss 1` to see the effect of losing the entire cache on the delegated work. Omit `--offline` for the latest public rate table cached on the current UTC date. The calculator estimates [Standard credits](https://learn.chatgpt.com/docs/pricing). API charges and weekly plan usage have separate rules.

### Why model age can mislead

For one million uncached input tokens, the same snapshot lists 125 Standard credits for GPT-5.6 Sol and 50 for GPT-6.2 Sol. Set the model list to the candidates available in your profile. The actual choice also depends on the work each can complete reliably.

~~~sh
python3 -I -B task-orchestrator/scripts/compare.py --offline --input 1000000 --cached 0 --output 0 --models gpt-5.6-sol gpt-6.2-sol
~~~

## 3. Test the skill on this repository

In a new Codex chat, open the repository and ask the following.

> Compare the two cost examples with the implementation. Recalculate the larger example independently, explain when the conclusion would change, and leave the files untouched.

A complete answer should identify the role of cached input, verify the numerical result and state the equal-quality assumption. To test a constraint, ask the same question with “Work without subagents.”

To run the offline suite yourself, use `python3 -I -B -m unittest discover -s tests -v`. Tests use temporary profiles and synthetic data.
