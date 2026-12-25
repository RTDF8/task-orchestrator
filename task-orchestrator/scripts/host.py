"""Measure the active host turn, or reconcile it later with one matching team receipt."""
import argparse
from contextlib import closing, nullcontext
import hashlib
import json
import os
from pathlib import Path
import runpy
import sqlite3
from uuid import UUID

M = runpy.run_path(str(Path(__file__).with_name("measure.py")))
ERROR = M["Unavailable"]


def signature(thread, turn):
    return hashlib.sha256(f"host-v1/{thread}/{turn}".encode()).hexdigest()


def read_turn(stream, thread, select=None):
    """Native per-response counters only. Never return messages, calls or paths."""
    active, found, complete = None, False, False
    total, previous, model, records = M["ZERO"], None, None, {}
    header = False
    for kind, stamp, ordinal, line, offset in M["events"](stream):
        if kind == b"session_meta":
            if header or M["project"](line, offset, (b"id",)).get(b"id") != str(thread):
                raise ERROR("Unexpected host identity.")
            header = True
        elif kind in M["STARTS"]:
            if found and select:
                raise ERROR("Missing host completion.")
            active = M["project"](line, offset, (b"turn_id",)).get(b"turn_id")
            if not header or not isinstance(active, str) or not active:
                raise ERROR("Invalid host turn.")
            found = select is None or select == signature(thread, active)
            total, model, records, complete = M["ZERO"], None, {}, False
            previous = None
        elif found and kind == b"token_usage_record":
            x = M["project"](line, offset, (b"thread_id", b"turn_id", b"response_id", b"usage",
                                              b"model", b"turn_token_usage"))
            key = x.get(b"response_id")
            if (not isinstance(key, str) or not key or x.get(b"thread_id") != str(thread)
                    or x.get(b"turn_id") != active or complete):
                raise ERROR("Invalid attribution.")
            label = M["model_label"](x.get(b"model"))
            if label == "unknown" or (model is not None and label != model):
                raise ERROR("Uncertain host rate.")
            model = label
            row = M["token_usage"](x[b"usage"])
            cumulative = M["token_usage"](x[b"turn_token_usage"])
            if key in records:
                if records[key] != (row, cumulative):
                    raise ERROR("Conflicting usage.")
                continue
            total = tuple(a + b for a, b in zip(total, row))
            if total != cumulative:
                raise ERROR("Incomplete host counters.")
            records[key] = (row, cumulative)
            previous = stamp
        elif found and kind in M["TERMINALS"]:
            end = M["project"](line, offset, (b"turn_id",)).get(b"turn_id")
            if end != active or kind not in M["COMPLETES"]:
                found = False
                continue
            complete = True
            if select is not None:
                break
    if not found or not records or not total[0] or (select is None and complete):
        raise ERROR("No verified host turn.")
    return dict(host_key=signature(thread, active), model=model, usage=total, complete=complete,
                responses=len(records), cutoff=previous.decode("ascii"))


def current(home, select=None):
    key = UUID(os.environ.get("CODEX_THREAD_ID", ""))
    path = home/"state_5.sqlite"
    if path.resolve() != path or not path.is_file():
        raise ERROR("Host metadata unavailable.")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        raw = db.execute("SELECT rollout_path FROM threads WHERE id=?", (str(key),)).fetchone()
    if not raw:
        raise ERROR("Host not found.")
    path = M["rollout_path"](home, raw[0], key)
    with path.open("rb") as f, (M["compressed"](f) if path.suffix == ".zst" else nullcontext(f)) as stream:
        return read_turn(stream, key, select)


def remaining(req, observation):
    if observation["model"] != req["leader"] or observation["complete"]:
        raise ERROR("The team needs the matching active host model.")
    reserve = M["PRICING"]["checked"](tuple(req["host"]))
    if not reserve[0] or not reserve[2]:
        raise ERROR("Reserve remaining host verification and reply.")
    return dict(req, host=[a+b for a,b in zip(reserve, observation["usage"])])


def reconcile(observation, receipt, rates, stamp):
    """Use actual host counters exactly once. Never add a planning reserve to final cost."""
    if (observation["host_key"] != receipt.get("host_key") or not observation["complete"]
            or not receipt.get("metering_complete") or not receipt.get("status", "").startswith("completed")
            or observation["model"] != receipt.get("host_model")):
        raise ERROR("Need a completed matching host and team with the same price card.")
    if receipt.get("rates") != stamp:
        if not receipt.get("priced_models") or any(list(map(str, rates[k])) != v
                                                     for k,v in receipt["priced_models"].items()):
            raise ERROR("The bundled rates cannot verify this live price card.")
    price = M["PRICING"]["credits"]
    usage = M["PRICING"]["checked"]
    cost = price(observation["usage"], rates[observation["model"]])
    team = M["ZERO"]
    seen = set()
    for job in receipt["jobs"]:
        if job["output"] in seen:
            raise ERROR("Duplicate team job.")
        seen.add(job["output"])
        row = receipt["results"][job["output"]]
        values = usage(tuple(row["usage"]))
        if (row["status"] not in ("completed", "skipped_budget", "stopped_budget")
                or (row["status"] != "completed" and not job["optional"])):
            raise ERROR("Incomplete team result.")
        team = tuple(a+b for a,b in zip(team, values))
        cost += price(values, rates[job["model"]])
    if not seen or seen != set(receipt["results"]) or team != tuple(receipt["team_usage"]):
        raise ERROR("Inconsistent team totals.")
    used = tuple(a+b for a,b in zip(observation["usage"], team))
    return dict(host=observation["usage"], team=team, usage=used, tokens=used[0]+used[2],
                credits=str(cost), rates=stamp, scope="one completed host turn plus this team")


def cli():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--receipt", type=Path, help="Reconcile a previous completed turn in this chat.")
    args = p.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
    if args.receipt:
        if args.receipt.stat().st_size > 1024*1024:
            raise ERROR("Oversized receipt.")
        receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
        rates, stamp = M["PRICING"]["rate_card"](True, False)
        result = reconcile(current(home, receipt["host_key"]), receipt, rates, stamp)
    else:
        result = current(home)
        result.pop("host_key")
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        cli()
    except (OSError, KeyError, TypeError, ValueError, sqlite3.Error, ArithmeticError, RecursionError):
        raise SystemExit("Cannot verify host attribution, completion or prices. No combined estimate.")
