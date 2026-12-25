# Forecasting a multi-step job

Use `plan --work INPUT CACHED OUTPUT` to estimate one attempt at the whole job. Input includes its cached subset. Give the first step's input and cached input, and the total output expected across all steps. Estimate the brief, review, and fixed work with the existing overhead arguments. Keep those overheads outside `--work`.

When later steps send a growing context, add `--steps N --growth TOKENS --reuse FRACTION`. Each new step adds `TOKENS` to the input context from the previous step. The forecast adds those input contexts, includes the first step's explicit cached tokens, and treats `FRACTION` of the total prior context carried into later steps as additional potentially cached input. The additional cached estimate rounds down to a whole token. Estimate output across the whole job, including any reasoning tokens counted as output, and supply it once. Steps defaults to 1. Growth and reuse default to 0.

```text
python -I -B scripts/orchestrate.py plan --offline --stdin --task code --leader gpt-6.3-astra --eligible gpt-6.2-sol --work 10000 2000 1200 --steps 3 --growth 1000 --reuse 0.75 --miss 0.5
```

Run the example from the skill directory and pipe in a normalized catalog matching the available models. The three input contexts contain 10,000, 11,000 and 12,000 tokens. The estimate is 33,000 input tokens, including 17,750 potentially cached tokens, plus 1,200 output tokens. The projection applies to the direct and delegated paths. Supply `--worker-work INPUT CACHED OUTPUT` if the worker has its own complete estimate for one attempt. `--miss` independently specifies the fraction of potentially cached worker tokens billed at the uncached rate. In the example, half of 17,750 is subject to that adjustment before retry costs.

With opt-in [local statistics](stats.md), worker calibration uses the matching task, size, model, and effort group once it has at least 10 verified outcomes. Record the same scope as the forecast. Calibration divides mean tokens by one plus mean retries because measured totals include retries. The resulting per-attempt input, uncached input, and output are upward floors. Cached input is the difference between projected total and uncached input after calibration. The observed share of attempts that required a retry serves as a minimum for the extra-pass probability used by the pricing model. That model represents a single possible extra attempt.

A matching group with at least one verified outcome can flag a large underestimate. The warning appears when the measured per-attempt mean for input, uncached input, or output is at least twice the forecast and exceeds it by at least 1,000 tokens. Before the calibration threshold, the warning leaves supplied estimates and retry assumptions in effect.
