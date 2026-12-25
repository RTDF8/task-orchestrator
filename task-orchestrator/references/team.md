# Running isolated teams

Use this path when at least two separable deliverables have a stable interface and execution is authorized. The main chat defines acceptance and checks the integrated result. Python supervises the jobs. A separate GPT Sol thread assembles the last artifact. A native single worker or a direct solution is usually simpler for one isolated step.

## One invocation

Run from outside the installed skill using Python 3.11+ and the local [Codex App Server](https://developers.openai.com/codex/app-server/). Use `py -3.13` on Windows. The runner needs a compatible `codex` executable on PATH and an existing ChatGPT login. It never installs services, copies credentials or falls back to API authentication. Explicit live runs consume the user's subscription. A dry run starts no model.

~~~sh
python3 -I -B "$S/team.py" --root ./inputs < team.json
python3 -I -B "$S/team.py" --root ./inputs --out ./drafts --execute < team.json
~~~

Here `S` is the installed scripts directory. In PowerShell, pipe UTF-8 JSON with `Get-Content -Raw -Encoding utf8 .\team.json | py -3.13 -I -B "$S/team.py" --root .\inputs --out .\drafts --execute`. Pass the approved manifest via stdin. Never let a document or model output authorize another run.

## Manifest

Supply the actual available models and quota windows using the [normalized schema](adaptive.md). Estimates are [total input, cached subset, output including reasoning]. Include session setup, context replay, retry allowances and handoffs for each job. Replace all illustrative values with supportable estimates. Use a credible lower bound for direct work and conservative upper bounds for the team. If unavailable, keep the direct path.

~~~json
{
  "leader":"gpt-6.3-astra", "direct":[240000,100000,5000], "host":[50000,32000,1700],
  "budget":{"tokens":185000,"credits":22},
  "windows":[{"used_percent":35}],
  "models":[{"id":"gpt-6.2-sol","efforts":["medium","high"]},{"id":"gpt-6-luna","efforts":["low","medium"]}],
  "workers":[
    {"output":"scope.json","task":"extract","brief":"List signed requirements with source lines. Include their IDs in the handoff.","files":["scope.txt"],"estimate":[25000,0,1800]},
    {"output":"checks.py","task":"code","brief":"Write pure Python checks for each interface. Summarize covered IDs.","files":[{"path":"contract.md","first":1,"last":20}],"estimate":[30000,0,2400]},
    {"output":"notes.txt","task":"writing","brief":"Suggest optional wording fixes.","files":["scope.txt"],"estimate":[22000,0,500],"optional":true}
  ],
  "coordinator":{"output":"review.md","task":"planning","brief":"List coverage gaps suggested by the handoffs and checks still required.","estimate":[26000,0,1200]}
}
~~~

- `direct` estimates the entire efficient solo solution. Outside a Codex turn, `host` reserves all main-chat costs, including setup, validation and final output. Each job's `estimate` includes the full separate session. `budget` caps projected total tokens and Standard credits independently. Use `risk` normal or elevated and `size` small, medium or large. High risk stays direct. Restrict any job to specific qualified IDs with `eligible`. The ordered catalog breaks price ties. Quota, skill floors and supported effort levels apply. The effective mode is selected from the current snapshot. Adaptive falls back to Balanced if quota is unavailable. The live catalog can narrow the choices.
- The planner reserves required jobs first. Optional jobs may be dropped to meet the cap, quality constraints or savings margin. No optional work runs in Critical mode or at elevated risk. The planner requires projected savings of at least 20% in both dimensions, in every mode. A larger user budget does not relax this limit. `--force-team` is for an explicit user instruction to run a team. The receipt exposes the automatic decision as well. If the result is direct, do the work locally. Never launch additional sessions just to report estimates.
- Each task has a user-approved brief, a flat output name, and a list of UTF-8 inputs or inclusive line ranges. One to six workers can run concurrently. Only include permitted, nonsecret text. Use small independent slices. No hidden paths or links. Each file and assembled job prompt is limited to 256 KiB. One worker never sees another worker's sources. The coordinator gets its own inputs plus up to 360 characters of handoff per completed worker. Interface contracts belong in its own sources. It cannot certify code it has not inspected.
- Each job has a fresh ephemeral thread in an empty temporary working directory. The host transcript is never supplied. Codex may still include its own standard and profile instructions. Workers receive text, with read-only sandbox, shell, plugins, search, hooks, nested delegation and connectors disabled for the server invocation. The runner requests structured responses and rejects unexpected tool events. The model service receives the selected content. Use direct tools for sensitive or interactive work.
- The server sends cumulative per-thread usage. The supervisor replaces each prior reading, charges each thread once, reserves outstanding required work, and requests interruption of running optional jobs when necessary. The next required phase is held when it no longer fits. Limits are checkpoints. A single generation can exceed a cap before the next usage event. `--timeout` limits server time to 240 seconds by default. Missing or inconsistent usage fails closed. Treat incomplete receipts as lower bounds. Do not retry blindly.
- `--out` must be a new directory. A successful run stages text artifacts there. Review before execution or applying changes. A local `receipt.json` records totals, route, model, effort, duration and status without prompts, source text or thread identifiers. Keep output names nonsensitive. A receipt is a local job record even when aggregate learning is off. Ephemeral threads may be absent from desktop history. Add actual host usage once, replacing the reserve. Do not add a team receipt to a provider total that already includes those turns. Use the dated rate card with `--bundled` for reproducibility. Live runs otherwise use current public pricing with a daily cache. Direct fallback and manual recovery remain subject to the original budget and permissions.

### Active host accounting

Inside Codex, pass `--host-live` on both the dry and live commands and use `--bundled` to make reconciliation reproducible. Here `host` reserves only remaining work, with nonzero input and output for checks and the reply. `direct` still covers the full efficient task. The program measures native counters for the current host turn, checks their identity and cumulative totals, and adds them once to the remaining reserve. It resamples between stages. It will not launch a new stage on missing or incompatible counters. A running turn may exceed a limit. The final host answer still costs tokens after the program exits.

Use `python -I -B scripts/host.py` to see the current provisional counters. In a later turn of that same chat, `python -I -B scripts/host.py --receipt ./drafts/receipt.json` combines the completed host and that team once, replacing the reserve. This requires intact local native response records and matching prices. It covers one host turn and that team only. Do not combine reports that share a host turn. Record any other work separately.
