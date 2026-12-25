"""Bounded local propose / probe / compose / reflect loop for Codex."""
import argparse
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
POLICY = json.loads((HERE / "policy.json").read_text(encoding="utf-8"))
TASKS = POLICY["task_floors"]
MODES = POLICY["modes"]
SIZES = ("small", "medium", "large")
ACTIONS = {
    "compact": "Reduce repetitive output before it enters the model context. Retain the original.",
    "batch": "Group independent reads into one pass. Keep each result attributable.",
    "filter": "Select evidence by explicit fields or literals. Check for missing matches.",
    "checkpoint": "After the first slice compare spent and predicted credits before expanding.",
    "local": "Use a reproducible local calculation for the determinate part.",
    "isolate": "Give independent work a minimal brief without transferring unrelated history.",
    "verify": "Run an independent acceptance check against the primary source.",
    "reuse": "Reuse validated inputs while their version and assumptions are unchanged.",
}
GENERAL = dict(cache="reuse", overrun="checkpoint", retry="isolate", quality="verify",
               context="compact", success="reuse", neutral="batch")
DOMAIN = dict(code="local", extract="filter", visual="verify", writing="reuse", review="filter",
              research="batch", planning="checkpoint", data="local")


def module(name):
    return runpy.run_path(str(HERE / (name + ".py")))


def number(n):
    if type(n) not in (int, float) or not math.isfinite(n) or not 0 <= n <= 1e15:
        raise ValueError("Provide a finite nonnegative number.")
    return Decimal(str(n))


def budget(mode, baseline, spent=0, next_cost=None, risk="normal"):
    """Reserve for extra model work only. This command never dispatches a model."""
    fraction = Decimal(str(MODES[mode]["probe_fraction"])) if risk == "normal" else Decimal(0)
    cap = number(baseline) * fraction
    used = number(spent)
    remaining = max(Decimal(0), cap - used)
    allowed = False
    if next_cost is not None:
        cost = number(next_cost)
        allowed = 0 < cost <= remaining
    return dict(max_extra_credits=float(cap), remaining_credits=float(remaining),
                fraction=float(fraction), over_budget=used > cap, fits_estimate=allowed)


def diagnose(facts):
    if not isinstance(facts, dict) or set(facts) - {
            "expected", "actual", "retries", "cache_fraction", "context_growth", "passed"}:
        raise ValueError("Invalid reflection fields.")
    if any(type(facts.get(k, False)) is not bool for k in ("context_growth", "passed")):
        raise ValueError("Use boolean check results.")
    if ("expected" in facts) != ("actual" in facts):
        raise ValueError("Supply both expected and actual credits.")
    expected, actual = (number(facts.get(k, 0)) for k in ("expected", "actual"))
    cache = number(facts.get("cache_fraction", 1))
    retries = facts.get("retries", 0)
    if cache > 1 or type(retries) is not int or retries < 0:
        raise ValueError("Invalid retry count or cache fraction.")
    if facts.get("passed") is False:
        return "quality"
    if retries:
        return "retry"
    if actual > expected * Decimal("1.25"):
        return "overrun"
    if facts.get("context_growth"):
        return "context"
    if cache < Decimal("0.2"):
        return "cache"
    return "success" if facts.get("passed") else "neutral"


def propose(home, task, size, mode, baseline=0, *, signal="neutral", risk="normal",
            spent=0, next_cost=None, enabled=False):
    """Combine a reusable policy with a general and a task-specific change."""
    general, domain = GENERAL[signal], DOMAIN[task]
    if general == domain:
        domain = "local" if task in ("data", "research", "code", "extract") else "verify"
        if general == domain:
            domain = "checkpoint"
    strategies = []
    warning = False
    if enabled and risk == "normal":
        try:
            memory = module("experience")["recommend"](home, task, size)
            strategies = sorted({s for s in memory["strategies"] if s in ACTIONS})
            warning = memory.get("status") == "unavailable"
        except (ValueError, KeyError, TypeError, OSError, RuntimeError):
            warning = True
    proposals = {}
    if mode != "critical" and risk == "normal":
        proposals.update(general=[general], domain=[domain], combined=sorted([general, domain]))
        if strategies:
            proposals["learned"] = strategies
    use = strategies or (["local", "verify"] if mode == "critical" else [])
    result = dict(signal=signal, candidates=proposals, reuse=strategies,
                  apply=[ACTIONS[k] for k in use],
                  budget=budget(mode, baseline, spent, next_cost, risk))
    if warning:
        result["warning"] = "Experience unavailable. Continue without a personal policy."
    return result


def assessment(row, count=None):
    if not isinstance(row, dict) or set(row) - {"tokens"} != {"cost", "checks", "passed"}:
        raise ValueError("Each observation requires cost, checks, passed.")
    checks = row["checks"]
    if (type(row["passed"]) is not bool or not isinstance(checks, list)
            or not 1 <= len(checks) <= 256 or any(type(v) is not bool for v in checks)
            or count is not None and count != len(checks)):
        raise ValueError("Use the same nonempty boolean rubric for each run.")
    tokens = row.get("tokens")
    if tokens is not None and (type(tokens) is not int or tokens <= 0):
        raise ValueError("Use positive total tokens including cached input once.")
    return dict(score=sum(checks)/len(checks), passed=row["passed"], cost=float(number(row["cost"])),
                tokens=tokens)


def learn(home, task, size, strategies, reference, candidate, overhead, mode, signal, identity=None, token_overhead=0):
    if identity is None:
        identity = json.dumps([reference, candidate, overhead, token_overhead], sort_keys=True).encode()
    return module("experience")["observe"](
        home, task, size, strategies,
        baseline_score=reference["score"], candidate_score=candidate["score"],
        baseline_cost=reference["cost"], candidate_cost=candidate["cost"], overhead=overhead,
        checks_passed=candidate["passed"], verified=True, mode=mode, signal=signal,
        smaller=("tokens" not in candidate or candidate["tokens"] + token_overhead < reference["tokens"]),
        fingerprint=hashlib.sha256(identity).digest())


def compare(home, task, size, mode, data, *, record=False, enabled=False, risk="normal"):
    """Compare matched observations. Never execute arbitrary code or untrusted instructions."""
    allowed = {"matched", "verified", "baseline", "trials", "budget_base", "source",
               "overhead", "overhead_tokens", "spent_before", "facts"}
    if not isinstance(data, dict) or set(data) - allowed:
        raise ValueError("Only numeric observations and the documented fields are accepted.")
    base = assessment(data["baseline"])
    source, trials = data["source"], data["trials"]
    if source not in ("prior", "pilot") or not isinstance(trials, dict) or not trials:
        raise ValueError("Use matched prior measurements or a completed pilot.")
    signal = diagnose(data.get("facts", {}))
    if risk != "normal" or mode == "critical":
        return {"decision": "baseline", "reason": "experiments_disabled"}
    # A pilot consumes every additional execution, including rejected options.
    rows = {name: assessment(row, len(data["baseline"]["checks"])) for name,row in trials.items()}
    overhead = number(data["overhead"])
    spent = number(data.get("spent_before", 0)) + overhead
    if source == "pilot":
        spent += sum(number(r["cost"]) for r in rows.values())
    plan = propose(home, task, size, mode, data["budget_base"], signal=signal, risk=risk,
                   spent=float(spent), enabled=enabled)
    if set(rows) - set(plan["candidates"]):
        raise ValueError("Unknown or unavailable candidate.")
    result = dict(decision="baseline", plan=plan, baseline=base, probes=rows,
                  extra_credits=float(spent), learning=[])
    if data["matched"] is not True or data["verified"] is not True:
        return dict(result, reason="unverified_or_unmatched")
    if plan["budget"]["over_budget"]:
        return dict(result, reason="over_budget")
    if not base["passed"]:
        return dict(result, reason="repair_baseline_before_cost_comparison")
    token_overhead = data.get("overhead_tokens")
    if token_overhead is None or any(r["tokens"] is None for r in [base, *rows.values()]):
        return dict(result, reason="missing_token_accounting")
    if type(token_overhead) is not int or token_overhead < 0:
        raise ValueError("Provide nonnegative integer overhead_tokens.")

    def net(row):
        return number(row["cost"]) + overhead
    winners = [name for name,r in rows.items() if r["passed"] and r["score"] >= base["score"]
               and r["tokens"] + token_overhead < base["tokens"] and net(r) < number(base["cost"])]
    if winners:
        result["decision"] = min(winners, key=lambda n:(-rows[n]["score"], net(rows[n]), n))
    selected = result["decision"]
    result["reason"] = "verified_net_gain" if winners else "no_verified_gain"
    # A merged strategy must have its own measurement. Never project additive gains.
    if "general" in winners and "domain" in winners and "combined" not in rows:
        result["next_to_test"] = "combined"
    if record and enabled:
        store = set()
        for name in ("learned", selected):
            if name not in rows:
                continue
            tags = tuple(plan["candidates"][name])
            if tags in store:
                continue
            store.add(tags)
            result["learning"].append(learn(home, task, size, list(tags), base,
                                            rows[name], float(overhead), mode, signal,
                                            token_overhead=token_overhead))
        if not store:
            name = min(rows, key=lambda n: (-rows[n]["score"], net(rows[n]), n))
            result["learning"].append(learn(home, task, size, plan["candidates"][name],
                                            base, rows[name], float(overhead), mode, signal,
                                            token_overhead=token_overhead))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("propose", "compare", "log"):
        item = commands.add_parser(command)
        item.add_argument("--task", choices=TASKS, required=command != "log", default="code")
        item.add_argument("--size", choices=SIZES, default="medium")
        item.add_argument("--mode", choices=MODES, help="Effective preflight mode.")
        item.add_argument("--risk", choices=("normal", "elevated", "high"), default="normal")
        if command == "propose":
            item.add_argument("--baseline", type=float, default=0)
            item.add_argument("--spent", type=float, default=0)
            item.add_argument("--next-cost", type=float)
            item.add_argument("--signal", choices=GENERAL, default="neutral")
        else:
            item.add_argument("--record", action="store_true")
    item.add_argument("path", type=Path)
    item.add_argument("--match", action="append", default=[])
    item.add_argument("--chars", type=int)
    args = parser.parse_args()
    home = (args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")).expanduser().resolve()
    settings = module("settings")["load"](home)
    mode = args.mode or settings["mode"]
    if mode == "adaptive":
        mode = "balanced"
    enabled = settings["statistics"]
    group = (home, args.task, args.size, mode)
    if args.command == "propose":
        proposal = propose(*group, args.baseline, signal=args.signal, spent=args.spent,
                       next_cost=args.next_cost, enabled=enabled, risk=args.risk)
        proposal["actions"] = {s: ACTIONS[s] for s in sorted({tag for tags in proposal["candidates"].values() for tag in tags})}
        return proposal
    if args.command == "log":
        chars = args.chars if args.chars is not None else MODES[mode]["max_excerpts"]
        return module("logprobe")["run"](*group, args.path, args.match, chars,
                                         risk=args.risk, record=args.record, enabled=enabled)
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise ValueError("Comparison exceeds 64 KiB.")
    return compare(*group, json.loads(raw.decode("utf-8-sig")), risk=args.risk,
                   record=args.record, enabled=enabled)


if __name__ == "__main__":
    try:
        result = main()
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, allow_nan=False,
                                              separators=(",", ":")) + "\n").encode("utf-8"))
    except (OSError, ValueError, TypeError, ArithmeticError, KeyError, RecursionError):
        sys.exit("Cannot assess this evidence. Check the source, rubric, settings and budget.")
