"""Run deterministic routing and log compaction scenarios with bundled inputs."""

from dataclasses import dataclass
import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path
import runpy


SCRIPTS = Path(__file__).resolve().parents[1] / "task-orchestrator" / "scripts"
LEADER = "gpt-6.3-astra"
WORKER = "gpt-6.2-sol"


@dataclass(frozen=True)
class Scenario:
    name: str
    work: tuple[int, int, int]
    expected: str
    worker: tuple[int, int, int] | None = None
    fixed: tuple[int, int, int] = (0, 0, 0)
    miss: str = "1"
    retry: str = "0.15"


SCENARIOS = (
    Scenario("Short edit", (800, 0, 100), "direct"),
    Scenario("Warm cache", (1000000, 950000, 1000), "delegate", (500000, 475000, 1000), miss="0"),
    Scenario("Large QA report", (200000, 100000, 3000), "delegate", (60000, 0, 1500), (12000, 9000, 1200)),
    Scenario("Cache lost at handoff", (1000000, 950000, 1000), "direct", (500000, 475000, 1000)),
    Scenario("First-pass completion", (100000, 0, 500), "delegate", (30000, 0, 500), retry="0"),
    Scenario("Retry penalty", (100000, 0, 500), "direct", (30000, 0, 500), retry="0.8"),
    Scenario("Same context", (200000, 0, 1000), "direct"),
)


def routing_benchmark():
    import tempfile
    snapshot = {"models":[{"id": WORKER, "efforts":["medium","high"]}]}
    print(f"Estimated Standard credits | leader={LEADER} worker={WORKER}")
    print("Scenario | Direct | Always delegate | Adaptive | Expected / observed route | Tokens")
    with tempfile.TemporaryDirectory() as home:
        for scenario in SCENARIOS:
            args = [sys.executable, "-I", "-B", str(SCRIPTS / "orchestrate.py"),
                    "--codex-home", home, "plan", "--offline", "--stdin", "--task", "review",
                    "--leader", LEADER, "--eligible", WORKER, "--work", *map(str, scenario.work),
                    "--fixed", *map(str, scenario.fixed), "--miss", scenario.miss, "--retry", scenario.retry]
            if scenario.worker:
                args.extend(["--worker-work", *map(str, scenario.worker)])
            output = subprocess.check_output(args, input=json.dumps(snapshot), text=True)
            plan = json.loads(output)["decision"]
            estimate = plan["estimates"][0]
            direct, delegated = plan["direct_credits"], estimate["estimated_credits"]
            winner = plan["action"]
            if winner != scenario.expected:
                raise SystemExit(f"Unexpected route for {scenario.name}: {winner}")
            chosen = delegated if winner == "delegate" else direct
            print(f"{scenario.name} | {direct:.4f} | {delegated:.4f} | {chosen:.4f} | "
                  f"{scenario.expected} / {winner} | {plan['direct_total']} / {estimate['routed_total']}")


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
