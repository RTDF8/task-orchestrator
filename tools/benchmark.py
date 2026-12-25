"""Run deterministic routing and log compaction scenarios with bundled inputs."""

from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import runpy


SCRIPTS = Path(__file__).resolve().parents[1] / "task-orchestrator" / "scripts"
LEADER = "gpt-6.3-astra"
WORKER = "gpt-6.2-sol"
LEADER_EXTRA = (2500, 0, 250)
WORKER_EXTRA = (1500, 0, 300)


@dataclass(frozen=True)
class Scenario:
    name: str
    work: tuple[int, int, int]
    expected: str
    fixed: tuple[int, int, int] = (0, 0, 0)
    miss: str = "0"
    retry: str = "0"


SCENARIOS = (
    Scenario("Short edit", (800, 0, 100), "direct", miss="0.1", retry="0.15"),
    Scenario("Warm cache", (100000, 95000, 1000), "delegate"),
    Scenario("Large QA report", (80000, 50000, 3000), "delegate", (12000, 9000, 1200), "0.1", "0.15"),
    Scenario("Cache lost at handoff", (100000, 95000, 1000), "direct", miss="1"),
    Scenario("First-pass completion", (6000, 0, 500), "delegate"),
    Scenario("Retry penalty", (6000, 0, 500), "direct", retry="0.8"),
)


def routing_benchmark():
    route = runpy.run_path(str(SCRIPTS / "route.py"))
    rates, stamp = route["rate_card"](offline=True)
    print(f"Estimated Standard credits | {stamp} | leader={LEADER} worker={WORKER}")
    print("Scenario | Direct | Always delegate | Adaptive | Expected / observed route")
    for scenario in SCENARIOS:
        direct, delegated, _, _ = route["evaluate"](
            rates, LEADER, WORKER, scenario.work, scenario.fixed, LEADER_EXTRA, WORKER_EXTRA,
            Decimal(scenario.miss), Decimal(scenario.retry),
        )
        winner = "delegate" if delegated < direct else "direct"
        if winner != scenario.expected:
            raise SystemExit(f"Unexpected route for {scenario.name}: {winner}")
        print(f"{scenario.name} | {direct:.4f} | {delegated:.4f} | "
              f"{min(direct, delegated):.4f} | {scenario.expected} / {winner}")


def compaction_benchmark():
    compact = runpy.run_path(str(SCRIPTS / "compact.py"))["compact"]
    lines = ["INFO worker heartbeat \u2713"] * 4000
    lines += [f"INFO shard {index:03d} completed with 0 errors" for index in range(120)]
    evidence = (
        "Running checkout retry fixture",
        "ERROR: retry returned 503",
        "Expected status 200 from local stub",
    )
    lines += [evidence[0], f"\x1b[31m{evidence[1]}\x1b[0m", evidence[2]]
    lines += ["INFO worker heartbeat \u2713"] * 4000
    log = "\n".join(lines) + "\n"
    raw = log.encode("utf-8")
    limit = 600
    preview = compact(BytesIO(raw), limit)
    encoded = preview.encode("utf-8")
    if len(preview) > limit or any(line not in preview for line in evidence):
        raise SystemExit("The preview exceeded the character budget or lost expected evidence.")
    if "[x8000]" not in preview or "[truncated: output limit]" not in preview or "\x1b" in preview:
        raise SystemExit("The preview lost repetition counts, truncation status, or ANSI cleanup.")
    print("\nSynthetic log | Before | After | Difference")
    print(f"Unicode characters | {len(log)} | {len(preview)} | {len(preview) - len(log):+}")
    print(f"UTF-8 bytes | {len(raw)} | {len(encoded)} | {len(encoded) - len(raw):+}")
    print(f"Evidence preserved | {len(evidence)} expected | {len(evidence)} found")
    print(preview.splitlines()[-1])


if __name__ == "__main__":
    routing_benchmark()
    compaction_benchmark()
