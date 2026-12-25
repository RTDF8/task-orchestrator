# Measure a completed Codex worker

For [App Server teams](team.md), use the local receipt plus actual main-chat counters. The ephemeral threads can be missing from desktop logs. Match provider totals before combining any datasets. The receipt contains team usage only. Do not double-count the host reserve.

With [local statistics](stats.md) enabled, run the meter after the worker finishes and its rollout has been written. Select the worker UUID from the current delegation tools, or use its exact agent path and a timezone-aware creation-time boundary from before it was spawned. If that path matches multiple workers, use the UUID. Run from the skill directory or use an absolute script path.

```text
python3 -I -B scripts/measure.py --agent-path /root/worker --since 2026-12-25T10:00:00Z --task code --size medium --outcome pass --retries 0 --expected-credits 0.5
python3 -I -B scripts/measure.py --thread 00000000-0000-4000-8000-000000000001 --task code --size medium --outcome pass --retries 0 --record
```

Replace the example selector and time with those from the current task. The profile defaults to `CODEX_HOME` or `~/.codex`. Use `--codex-home PATH` for another profile. On Windows, use `py -3.13` or the installed skill runtime. Compressed rollouts require the bundled runtime's `zstandard` package or Python 3.14+.

The JSON covers the selected worker's recorded turns only. It reports cumulative input, cached input and output token counters, their breakdown by model and effort, and seconds from the first observed turn start through the final terminal record, including pauses between turns. Input includes its cached portion and output includes its reported reasoning portion. When durable per-response records are available, the meter uses their token usage and model attribution. Older rollouts use checked changes in the cumulative counters. Token usage from the parent's copied history is excluded when the rollout provides its ownership boundary. If the record is incomplete or attribution is ambiguous, measurement exits with a failure and withholds totals. Parent, child, reviewer and separately spawned retry threads fall outside this scope. Pass the count of retries performed inside the measured worker and set `--outcome` from independent acceptance evidence. Use `unknown` when the result has yet to be verified.

Estimated credits use the bundled Standard rate card and are reported as decimal strings. They describe the recorded counters at those rates. A missing model rate yields `null` for the worker estimate. With `--expected-credits`, the signed forecast error is measured estimate minus expected credits. The percentage uses expected credits as its denominator and is `null` at zero or when either input is unavailable.

Without `--record`, the meter leaves statistics untouched. With it, inspect `record_status` for `recorded`, `duplicate` or a `declined_*` reason. Recording requires one supported model and effort and declines a worker with known descendants. Each worker contributes once until statistics are reset. A local one-way fingerprint prevents duplicate counting across selectors and concurrent runs. Resetting local statistics clears the fingerprints.

The meter queries a read-only local SQLite connection and opens the verified rollout under the selected profile's session directories. It consumes lifecycle and attribution metadata and token counters. It makes no network requests and emits no thread identifiers, agent paths, filesystem paths, messages, or tool contents. The underlying [Codex rollout protocol](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/protocol.rs) may change between versions.
