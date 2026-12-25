"""Compare current Standard prices with token counters from a selected local Codex thread."""
import io
import json
import os
import sqlite3
from uuid import UUID
from collections import defaultdict
from contextlib import closing
import argparse
import sys
from pathlib import Path
from decimal import Decimal as D
import runpy

# Use only the companion script from this directory, also under Python -I.
_core = runpy.run_path(str(Path(__file__).with_name("pricing.py")))
URL, ZERO, KEYS, totals, checked, credits, rate_card = (
    _core[k] for k in ("URL","ZERO","KEYS","totals","checked","credits","rate_card")
)

def records(stream):
    last, model, effort = ZERO, "unknown", "unknown"
    for line in stream:
        if b'"turn_context"' not in line[:240] and b'"token_count"' not in line[:320]:
            continue
        try:
            event = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("Incomplete log entry. Try again after the turn finishes.")
        p = event.get("payload") or {}
        if event.get("type") == "turn_context":
            model, effort = p.get("model") or "unknown", p.get("effort") or "unknown"
            continue
        if event.get("type") != "event_msg" or p.get("type") != "token_count":
            continue
        info = p.get("info") or {}
        t = info.get("total_token_usage")
        if not t:
            continue
        current = checked(tuple(t[n] for n in KEYS))
        if current == last:
            continue
        one = info.get("last_token_usage") or {}
        restart = (any(a < b for a, b in zip(current, last)) or
                   (last != ZERO and t.get("total_tokens") is not None
                    and t["total_tokens"] == one.get("total_tokens")))
        delta = current if restart else checked(tuple(a-b for a, b in zip(current, last)))
        yield model, effort, delta
        last = current


def session_files(thread, main_only):
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").resolve()
    db = home / "state_5.sqlite"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        paths, children = {}, defaultdict(list)
        for key, path, source in conn.execute("SELECT id,rollout_path,source FROM threads"):
            paths[key] = path
            if source and source.startswith("{"):
                spawn = json.loads(source).get("subagent", {})
                if isinstance(spawn, dict):
                    parent = spawn.get("thread_spawn", {}).get("parent_thread_id")
                    if parent:
                        children[parent].append(key)
    queue, seen = [str(thread)], set()
    while queue:
        key = queue.pop()
        if key in seen:
            continue
        seen.add(key)
        if key not in paths:
            raise ValueError("The requested local thread is unavailable.")
        raw = paths[key]
        if os.name == "nt":
            raw = raw.removeprefix("\\\\?\\")
        path = Path(raw).resolve()
        if not path.exists():
            path = Path(str(path) + ".zst").resolve()
        if not any(path.is_relative_to(home/f) for f in ("sessions", "archived_sessions")):
            raise ValueError("Outside local session directories.")
        if not path.name.endswith((key + ".jsonl", key + ".jsonl.zst")) or not path.is_file():
            raise ValueError("Missing or unsupported log. Partial totals withheld.")
        yield key == str(thread), path
        if not main_only:
            queue.extend(children[key])


def history(thread, main_only):
    groups = defaultdict(lambda: ZERO)
    count = 0
    for main, path in session_files(thread, main_only):
        count += 1
        if path.suffix == ".zst":
            try:
                from compression import zstd
            except ImportError:
                try:
                    import zstandard as zstd
                except ImportError as exc:
                    raise ValueError("Use the bundled runtime or Python 3.14+ with compression.zstd") from exc
                stream = io.BufferedReader(zstd.ZstdDecompressor().stream_reader(
                    path.open("rb"),read_across_frames=True,closefd=True))
            else:
                stream = zstd.open(path,"rb")
        else:
            stream = path.open("rb")
        with stream:
            for model, effort, delta in records(stream):
                key = ("main" if main else "child", model, effort)
                groups[key] = totals((groups[key], delta))
    if not groups:
        raise ValueError("No supported usage records found.")
    return count, groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thread", type=UUID, help="Local thread ID. Includes descendants.")
    parser.add_argument("--main-only", action="store_true")
    for flag in ("input", "cached", "output"):
        parser.add_argument("--"+flag, type=int)
    parser.add_argument("--models", nargs="+", help="Only compare these Codex model IDs")
    parser.add_argument("--replay", type=int, default=0,
                        help="Scenario: this many cached tokens become uncached (shown separately)")
    parser.add_argument("--offline", action="store_true", help="Use the explicitly dated bundled prices")
    parser.add_argument("--refresh", action="store_true", help="Reload the public rate table")
    args = parser.parse_args()
    fields = (args.input, args.cached, args.output)
    groups = None
    if args.thread:
        if any(n is not None for n in fields):
            parser.error("Choose either --thread or input counts.")
        count, groups = history(args.thread, args.main_only)
        usage = totals(groups.values())
    elif args.main_only:
        parser.error("--main-only needs --thread.")
    elif all(n is None for n in fields):
        usage = None
    elif any(n is None for n in fields):
        parser.error("Specify --input (includes cached), --cached and --output together.")
    else:
        usage = checked(fields)
    if args.replay < 0 or args.replay > (usage[1] if usage else 0):
        parser.error("--replay requires counts and cannot exceed cached input.")
    rates, stamp = rate_card(args.offline,args.refresh)
    print("Codex Standard credits |", stamp, "|", URL)
    print("Comparison at these rates only. Not a bill, API prices or a subscription quota estimate.")
    if groups:
        print("Logs:", count, "| historical token counts by role, model, effort | I C O")
        matched = D(0)
        missing = False
        for (role, model, effort), group in sorted(groups.items()):
            if model in rates:
                value = credits(group, rates[model])
                matched += value
                note = f"{value:.5f}"
            else:
                missing = True
                note = "unpriced"
            print(role, model, effort, *group, "| Standard credits:", note)
        print("Observed model mix at selected rates:", "unknown (missing model prices)" if missing else f"{matched:.5f}")
        print("Below: what-if, one model for the same total counts.")
    if usage is not None:
        i, c, o = usage
        print("Input incl. cache:", i, "| cached:", c, "| output incl. reasoning:", o)
        if i:
            print("Cached share of input: %.3f%%" % (100*c/i))
    print("Model | input, cached, output per 1M" +
          (" | credits | credits/1M mixed" if usage is not None else "") +
          (" | credits if %d cached tokens miss" % args.replay if args.replay else ""))
    for model in dict.fromkeys(args.models or rates):
        if model not in rates:
            print(model, "| unknown, check official source")
            continue
        row = rates[model]
        s = model + " | " + ", ".join(row)
        if usage is not None:
            cost = credits(usage, row)
            normalized = f"{cost*1_000_000/(i+o):.5f}" if i+o else "n/a"
            s += f" | {cost:.7f} | {normalized}"
            if args.replay:
                s += f" | {credits(usage, row, args.replay):.7f}"
        print(s)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        sys.exit(f"Comparison unavailable: {exc}. Use --offline only for a dated estimate.")
