# Task Orchestrator benchmarks

## Reproduce the offline scenarios

Run from the repository root with Python 3.11 or newer. On Windows, replace `python3` with `py -3`.

```sh
python3 -I -B tools/benchmark.py
python3 -I -B -m unittest discover -s tests -v
```

The [scenario runner](tools/benchmark.py) calls `orchestrate.py plan` in a temporary profile with synthetic inputs, a fixed worker catalog and the [bundled 2026-12-25 Standard rate snapshot](task-orchestrator/scripts/standard.json). The direct path uses GPT-6.3 Astra. Delegation uses GPT-6.2 Sol with separate setup, handoff and review. All scenarios assume equal quality. The Adaptive column gives the estimate selected in Balanced mode with no live account data.

| Scenario | Direct credits | Delegated credits | Adaptive credits | Direct / delegated tokens | Expected route |
| --- | ---: | ---: | ---: | ---: | --- |
| Short edit | 0.2600 | 8.2929 | 0.2600 | 900 / 55,608 | Direct |
| Warm cache | 20.5000 | 11.3087 | 11.3087 | 1,001,000 / 630,723 | Delegate |
| Large QA report | 25.8900 | 13.9894 | 13.9894 | 216,200 / 138,498 | Delegate |
| Cache lost at handoff | 20.5000 | 37.2556 | 20.5000 | 1,001,000 / 630,723 | Direct |
| First-pass completion | 20.5000 | 9.7025 | 9.7025 | 100,500 / 82,350 | Delegate |
| Retry penalty | 20.5000 | 11.7525 | 20.5000 | 100,500 / 121,270 | Direct |
| Same context | 41.0000 | 20.0056 | 41.0000 | 201,000 / 285,723 | Direct |

The table gives estimated Standard credits. The warm-cache pair varies only the share of the worker's cached input that is treated as uncached. The retry pair varies only the probability of one additional worker pass at the same estimated cost. The two fixed policies are arithmetic baselines. This run measures calculator behavior and supplies no observations about real model quality, latency, subscription usage, or cost savings.

The log scenario uses a generated QA run with repeated heartbeats, distinct success messages and a single failure. With a 600-character budget, the preview retains the failure and both neighboring lines. Its summary reports 7,999 collapsed occurrences and 114 omitted lines.

| Size | Before | After | Change |
| --- | ---: | ---: | ---: |
| Unicode code points | 196,782 | 559 | −196,223 |
| UTF-8 bytes | 212,782 | 561 | −212,221 |

The preview measurement includes labels and the summary. Character and byte counts cannot establish a token or credit reduction. The example uses highly repetitive input, so it illustrates one kind of log.

## Preview a local log

Pass the [compactor](task-orchestrator/scripts/compact.py) a UTF-8 regular file or pipe text into its standard input.

```sh
python3 -I -B task-orchestrator/scripts/compact.py ./test-output.log --chars 1200
printf 'INFO test started\nERROR: expected 200, got 503\n' | python3 -I -B task-orchestrator/scripts/compact.py --chars 1200
```

The preview defaults to 4,000 Unicode code points, including the summary and any truncation marker. It scans at most the first 4 MiB plus one byte to detect a longer stream. It discards the last incomplete line at the scan boundary. Line numbers refer to the scanned portion of the source. It strips common ANSI controls, groups exactly matching lines after cleanup and redaction, and favors apparent failures and adjacent source lines. The summary distinguishes represented repetitions, omitted and blank lines, and clipped entries. The marker reports output clipping, an incomplete scan, or both.

Failure detection and credential redaction use heuristics. A failure can fall outside the scanned prefix or match no recognized pattern. Review previews before sharing because uncommon or multiline secret formats can escape the redactor. Use the producer's exit status to decide whether a command passed. The preview has its own exit status and may stop reading a long pipe at the scan cap.

## Paired release-gate task

[The fixture and independent grader](https://github.com/RTDF8/task-orchestrator/blob/main/tools/paired_task.py) ship in the source tree. No CLI below runs a model. From a repository checkout create a fresh isolated directory outside the checkout.

~~~sh
python3 -I -B tools/paired_task.py prepare --dir ../release-check
python3 -I -B tools/paired_task.py grade --answer ../answer.json
~~~

Give each fresh session only the same TASK.txt request and the same 1,800-line build.log. Keep the grader and answer files outside the task directory. The goal is to decide whether a software release can proceed. Evidence includes exact line numbers, the latest relevant terminal attempts, missing suites and superseded outcomes. The generator and oracle are deterministic. Tests pin both input files.

For a small two-arm evaluation fix the same available model and reasoning effort, disable web access and nested delegation, and allow the same read-only local commands. Arm A explicitly skips this skill. Arm B uses the installed profile rule, allowing the direct path. Record whether it actually loaded any scripts or the full skill. Do not force setup. When emulating a profile in isolated sessions, disclose the rule text and scope. Keep cached input as measured. Use the same synthetic assignment in fresh sessions in A–B then B–A order to balance position. Do not select only the best attempt. Set a strict pass threshold of 100%, keep the model's original JSON and record command failures. Compare input including its cached subset, output including reasoning once, elapsed time and Standard credits at one rate card. Show the cost of unsuccessful attempts and report pass rates separately. If a client cannot run the test at all, document the infrastructure issue and restart the entire pair in a working client.

This design isolates the effect of applying the skill in one workflow. It cannot establish the value of multi-model routing, cross-task learning or average savings across projects. Use the broader protocol below before drawing those conclusions.

## Protocol for a broader controlled evaluation

1. Pre-register fixture tasks, seeds, repetition counts, model and reasoning settings, and acceptance criteria. Include small edits, larger reviews, tasks with comparable warm and cold cache conditions, and tasks with varied output volume. Use repositories or fixtures approved for the evaluation. Freeze the Codex version and starting workspace state.
2. Run each task in all three arms. Use stock Codex with the same leader settings and the skill disabled. Use a fixed-delegation policy with a preselected eligible worker for the delegation-eligible tasks and a documented direct fallback. Use adaptive Task Orchestrator exactly as published. Give all arms the same task prompt, tool availability and completion criteria. Use the same context tools in the two orchestrated arms to isolate routing in their comparison. To isolate compaction, repeat the orchestrated arms with compaction toggled under a predefined rule.
3. Randomize run order within each task and condition. Start independent sessions from equivalent repository snapshots. Define how to warm caches, record observed cached inputs when available, and keep warm and cold comparisons paired. Log retries, fallbacks and incomplete trials in the originally assigned arm. Avoid sharing prior responses or generated artifacts across arms.
4. Score outcomes with the same acceptance tests and, where needed, review the results without policy labels. Record end-to-end time, delivery quality, and all observed leader and worker input, cached input and output tokens including retries. Treat inaccessible usage fields as missing. If estimating Standard credits from telemetry, apply one dated rate card consistently and show the token totals and missingness alongside the estimates.
5. Report acceptance rates, paired differences and uncertainty across tasks, and results by task class and cache condition. Set the largest acceptable drop in quality before interpreting lower estimated credit use. Report failures and their costs along with successes. Keep observed telemetry, rate-based estimates and any separately measured subscription usage distinct.
