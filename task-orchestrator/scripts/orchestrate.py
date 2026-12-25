"""Local preflight and cost-aware decisions. No model requests or tool execution."""
import argparse
from decimal import Decimal as D
import json
import math
import os
from pathlib import Path
import re
import runpy
import sys
import time

HERE = Path(__file__).resolve().parent
VERSION = (HERE.parent / "VERSION").read_text(encoding="utf-8").strip()
POLICY = json.loads((HERE / "policy.json").read_text(encoding="utf-8"))


def module(name):
    return runpy.run_path(str(HERE / (name + ".py")))


CONFIG = module("settings")
ROUTE = module("route")
LEVELS = POLICY["efforts"]
MODEL = re.compile(r"gpt-[0-9]+(?:\.[0-9]+)*-[a-z][a-z0-9-]{0,62}")


def strategy(selected, windows, now=None):
    """Select the more conservative mode across usable, non-expired windows."""
    now = time.time() if now is None else now
    limits = POLICY["limits"]
    valid = []
    level = 0
    for window in windows:
        if not isinstance(window, dict) or window.get("bucket", "codex") != "codex":
            continue
        used = window.get("used_percent")
        minutes = window.get("minutes")
        end = window.get("resets_at")
        if type(used) not in (int, float) or not math.isfinite(used) or used < 0:
            continue
        if type(end) not in (float, int) or not math.isfinite(end):
            end = None
        if end is not None and end <= now:
            continue
        if type(minutes) not in (int, float) or not math.isfinite(minutes) or minutes <= 0:
            minutes = None
        left = max(0, 100 - used)
        pace = None
        if end and minutes and 0 < end - now <= minutes * 60 + 60:
            pace = (left / 100) / min(1.0, (end - now) / (minutes * 60))
        if left <= limits["critical_percent"]:
            level = 2
        elif (left <= limits["economy_percent"] or
              (pace is not None and pace < limits["pace_ratio"])):
            level = max(level, 1)
        valid.append(dict(remaining_percent=round(left, 2), minutes=minutes,
                          resets_at=end, behind_pace=pace is not None and pace < limits["pace_ratio"]))
    effective = ("balanced", "economy", "critical")[level] if selected == "adaptive" else selected
    return dict(mode=effective, requested_mode=selected, account_windows=valid,
                quota="account-wide" if valid else "unavailable",
                excerpt_chars=POLICY["modes"][effective]["max_excerpts"])


def catalog(rows):
    models = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = row.get("id")
        levels = row.get("efforts", [])
        if isinstance(key, str) and MODEL.fullmatch(key) and isinstance(levels, list):
            usable = [e for e in LEVELS if e in levels]
            if usable:
                models[key] = usable
    return models


def pick_task_effort(task, model, levels, mode, risk):
    family = POLICY["families"].get(model)
    base = POLICY["task_floors"][task].get(family)
    if base is None:
        return None
    minimum = max(LEVELS.index(base), LEVELS.index(POLICY["modes"][mode]["minimum_effort"]))
    if risk == "elevated":
        minimum = max(minimum, LEVELS.index("high"))
        if family == "luna":
            return None
    return next((e for e in LEVELS[minimum:] if e in levels), None)


def total(usage):
    # Cached input is already included in input. It affects price only.
    return usage[0] + usage[2]


def select(args, state, rates, home, use_stats=False):
    """All candidates must pass the caller's task-specific quality and access checks."""
    forecast = module("forecast")["forecast"]
    projection = forecast(args.work, steps=args.steps, growth=args.growth, reuse=args.reuse)
    work = tuple(projection["tokens"])
    fixed = ROUTE["checked"](tuple(args.fixed))
    extra = ROUTE["checked"](tuple(args.leader_extra))
    setup = ROUTE["checked"](tuple(args.setup))
    extra = tuple(a + b for a, b in zip(extra, setup))
    brief = ROUTE["checked"](tuple(args.worker_extra))
    if not sum(work):
        raise ValueError("Estimate nonzero work or use start.")
    if not all(q.is_finite() and 0 <= q <= 1 for q in (args.retry, args.miss)):
        raise ValueError("--retry and --miss are fractions from 0 to 1.")
    answer = dict(action="direct", reason="no_qualified_worker", estimates=[], excluded={})
    if args.no_agents or args.risk == "high":
        answer["reason"] = "no_agents" if args.no_agents else "retain_high_risk_decision"
        return answer
    if args.leader not in rates:
        answer["reason"] = "unpriced_main_model"
        return answer
    answer["direct_tokens"] = list(work)
    direct = total(work) + total(fixed)
    answer["direct_total"] = direct
    mode = state["mode"]
    required = D(str(POLICY["modes"][mode]["minimum_gain"]))
    answer["minimum_saving_percent"] = float(required * 100)
    answer["direct_credits"] = float(ROUTE["credits"](work, rates[args.leader])
                                    + ROUTE["credits"](fixed, rates[args.leader]))
    history = module("stats")["profile"] if use_stats else None
    best = None
    for model in dict.fromkeys(args.eligible):
        levels = state["models"].get(model)
        if not levels:
            answer["excluded"][model] = "not_available"
            continue
        if model not in rates:
            answer["excluded"][model] = "no_verified_price"
            continue
        effort = pick_task_effort(args.task, model, levels, mode, args.risk)
        if not effort:
            answer["excluded"][model] = "unreviewed_model_or_no_suitable_effort"
            continue
        retry = args.retry
        raw = args.worker_work if args.worker_work is not None else work
        info = None
        if history:
            try:
                info = history(home, args.task, args.size, model, effort)
            except Exception:
                info = None
                answer["history_warning"] = "aggregate data unavailable"
            if info and info["verified"] >= POLICY["history"]["min_verified"]:
                if info["success_rate"] < POLICY["history"]["success_floor"]:
                    answer["excluded"][model] = "below_verified_quality_floor"
                    continue
        predicted = forecast(raw, history=info, min_verified=POLICY["history"]["min_verified"])
        job = predicted["tokens"]
        observed = predicted["verified"]
        retry = max(retry, D(str(predicted["retry_floor"])))
        base, cost, saving, limit = ROUTE["evaluate"](
            rates, args.leader, model, work, fixed, extra, brief,
            args.miss, retry, tuple(job))
        # Reserve one whole token for a fractional expected retry.
        routed = total(fixed) + total(extra) + math.ceil((1 + retry) * (total(job) + total(brief)))
        token_gain = D(direct - routed) / direct
        clears = (cost < base and saving >= required * 100 and routed < direct
                  and token_gain >= required and not predicted["warnings"])
        row = dict(routed_total=routed, token_saving_percent=round(float(token_gain * 100), 2),
                   eligible=clears, model=model, effort=effort, estimated_credits=float(cost),
                   saving_percent=round(float(saving), 2), verified_history=observed,
                   retry=float(retry), estimated_output=job[2], worker_tokens=job,
                   calibration=predicted["source"], warnings=predicted["warnings"],
                   worker_credits=float(cost - ROUTE["credits"](fixed, rates[args.leader])
                                        - ROUTE["credits"](extra, rates[args.leader])))
        answer["estimates"].append(row)
        if clears and (best is None or cost < best[0]):
            best = cost, row
    if best:
        row = best[1]
        answer.update(action="delegate", model=row["model"], effort=row["effort"],
                      reason="quality_token_and_credit_margins_met")
    elif any(r["token_saving_percent"] < answer["minimum_saving_percent"] for r in answer["estimates"]):
        answer["reason"] = "insufficient_token_savings"
    elif answer["estimates"]:
        answer["reason"] = "handoff_or_uncertainty_outweighs_saving"
    return answer


def model_name(value):
    if not MODEL.fullmatch(value):
        raise argparse.ArgumentTypeError("Use a supported GPT model ID.")
    return value


def hook_config(home):
    """Emit a reviewable snippet without changing hook files or trust settings."""
    import shlex
    import subprocess
    argv = [sys.executable, "-I", "-B", str(HERE / "orchestrate.py"),
            "--codex-home", str(home), "hook"]
    if os.name == "nt":
        if any(re.search(r'[&|<>^()%!$`";\r\n]', word) for word in argv):
            raise ValueError("Review and quote special characters in Windows paths manually.")
        command = subprocess.list2cmdline(argv)
    else:
        command = shlex.join(argv)
    handler = dict(type="command", command=command, timeout=30,
                   statusMessage="Checking Task Orchestrator updates")
    return {"hooks": {"SessionStart": [{"matcher": "startup|resume", "hooks": [handler]}]}}


def session_hook(home):
    """Never include untrusted release metadata, shell output or user content."""
    if HERE.parent != home / "skills" / "task-orchestrator":
        return {}
    try:
        mode = CONFIG["load"](home)["updates"]
        status = module("update")["check"](home, mode)["status"]
    except Exception:
        status = "error"
    message = {
        "updated": "Task Orchestrator updated. Use direct work by default.",
        "available": "A stable Task Orchestrator update is available. Mention it once.",
        "blocked": "Task Orchestrator needs manual update review. Preserve user edits.",
    }.get(status)
    if not message:
        return {}
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path)
    cmd = parser.add_subparsers(dest="command", required=True)
    CONFIG["arguments"](cmd.add_parser("configure", help="Persist profile preferences."))
    cmd.add_parser("hook-config", help="Print optional SessionStart hook JSON.")
    cmd.add_parser("hook", help="Run the optional SessionStart handler.")
    for name in ("status", "start", "plan"):
        item = cmd.add_parser(name)
        item.add_argument("--offline", action="store_true", help="No network or App Server.")
        item.add_argument("--stdin", action="store_true", help="Read normalized snapshot JSON from stdin.")
        item.add_argument("--mode", choices=CONFIG["MODES"], help="One decision only.")
    item.add_argument("--brief", action="store_true", help="Combine update check and compact decision.")
    item.add_argument("--task", choices=tuple(POLICY["task_floors"]), required=True)
    item.add_argument("--risk", choices=("normal", "elevated", "high"), default="normal")
    item.add_argument("--size", choices=("small", "medium", "large"), default="medium")
    item.add_argument("--leader", type=model_name, required=True)
    item.add_argument("--eligible", nargs="+", type=model_name, default=[])
    item.add_argument("--no-agents", action="store_true")
    for flag, default in (("work", None), ("fixed", (0, 0, 0)), ("worker-work", None),
                          ("leader-extra", (1200, 0, 200)), ("worker-extra", (18000, 0, 150)),
                          ("setup", (32000, 0, 300))):
        item.add_argument("--" + flag, nargs=3, type=int, default=default,
                          metavar=("INPUT", "CACHED", "OUTPUT"), required=flag == "work")
    item.add_argument("--steps", type=int, default=1)
    item.add_argument("--growth", type=int, default=0)
    item.add_argument("--reuse", type=D, default=D(0))
    item.add_argument("--probe-spent", type=float, default=0)
    item.add_argument("--next-probe", type=float)
    item.add_argument("--miss", type=D, default=D("1"))
    item.add_argument("--retry", type=D, default=D("0.15"))
    args = parser.parse_args()
    home = (args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")).expanduser().resolve()
    if args.command == "hook-config":
        return hook_config(home)
    if args.command == "hook":
        return session_hook(home)
    if args.command == "configure":
        prefs = CONFIG["options"](home, args)
        CONFIG["save"](home, prefs)
        return dict(version=VERSION, settings=prefs)
    prefs = CONFIG["load"](home)
    result = dict(version=VERSION, settings=prefs)
    if (args.command == "start" or getattr(args, "brief", False)) and not args.offline:
        if HERE.parent == home / "skills" / "task-orchestrator":
            try:
                result["update"] = module("update")["check"](home, prefs["updates"])
            except Exception:
                result["update"] = {"status": "error"}
            if result["update"].get("status") == "updated":
                result["next"] = "Read the updated skill and repeat the command."
                return result
        else:
            result["update"] = {"status": "unmanaged"}
    if args.stdin:
        raw = sys.stdin.buffer.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError("Snapshot too large.")
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict) or not all(isinstance(data.get(k, []), list) for k in ("models","windows")):
            raise ValueError("Provide a normalized object with models or windows.")
        source = "provided"
    elif args.offline:
        data = {}
        source = "offline"
    else:
        try:
            data = module("bridge")["probe"]()
            source = "codex"
        except Exception:
            data = {}
            source = "unavailable"
    result.update(strategy(args.mode or prefs["mode"], data.get("windows", [])))
    result.update(source=source, models=catalog(data.get("models", [])))
    if source == "codex" and data.get("warnings"):
        result["probe_warnings"] = data["warnings"]
    if args.command != "plan":
        return result
    if args.steps < 1 or args.growth < 0 or not args.reuse.is_finite() or not 0 <= args.reuse <= 1:
        raise ValueError("Check projection inputs.")
    if args.no_agents or args.risk == "high" or not args.eligible or not result["models"]:
        result["decision"] = {"action":"direct", "reason":
            ("no_agents" if args.no_agents else "retain_high_risk_decision" if args.risk == "high"
             else "no_eligible_model_catalog")}
    else:
        try:
            rates, stamp = ROUTE["rate_card"](args.offline, False)
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
            result["decision"] = dict(action="direct", reason="rate_card_unavailable")
        else:
            result["unit"] = "Estimated Codex Standard credits, separate from account limits"
            result["rates"] = stamp
            result["assumptions"] = dict(cache_miss=float(args.miss), retry=float(args.retry),
                                         setup=args.setup, leader_extra=args.leader_extra, worker_extra=args.worker_extra)
            result["decision"] = select(args, result, rates, home, prefs["statistics"])
    decision = result["decision"]
    signal = "overrun" if any(r["warnings"] for r in decision.get("estimates", [])) else (
        "context" if args.steps > 1 else "neutral")
    result["harness"] = module("harness")["propose"](
        home, args.task, args.size, result["mode"], decision.get("direct_credits", 0),
        signal=signal, risk=args.risk, spent=args.probe_spent, next_cost=args.next_probe,
        enabled=prefs["statistics"])
    if args.no_agents:
        result["harness"]["candidates"] = {}
        result["harness"]["reuse"] = []
        result["harness"]["apply"] = []
    if args.brief:
        summary = {k:result[k] for k in ("mode","quota","update","version","settings") if k in result}
        summary.update({k:v for k,v in decision.items() if k not in ("estimates","excluded","direct_tokens")})
        if decision["action"] == "delegate":
            row = next(r for r in decision["estimates"] if r["model"] == decision["model"])
            for k in ("routed_total","estimated_credits","worker_credits","worker_tokens"):
                summary[k] = row[k]
        if result["harness"]["apply"]:
            summary["apply"] = result["harness"]["apply"]
        return summary
    del result["models"]
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=True, allow_nan=False, separators=(",", ":")))
    except (OSError, KeyError, ValueError, TypeError, ArithmeticError) as error:
        sys.exit("Preflight failed. Check settings, snapshot and token estimates. " + type(error).__name__)
