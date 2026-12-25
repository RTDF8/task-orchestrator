"""Measure one completed local Codex worker using persisted token counters."""
import argparse
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
from uuid import UUID


HERE = Path(__file__).parent
STATS = runpy.run_path(str(HERE / "stats.py"))
PRICING = runpy.run_path(str(HERE / "pricing.py"))
KEYS = PRICING["KEYS"]
ZERO = PRICING["ZERO"]
MODEL = re.compile(r"gpt-[0-9][a-z0-9.-]{0,62}", re.ASCII)
AGENT_PATH = re.compile(r"/root(?:/[A-Za-z0-9_.-]+)+")
STARTS = (b"task_started", b"turn_started")
COMPLETES = (b"task_complete", b"turn_complete")
TERMINALS = (*COMPLETES, b"turn_aborted")
METADATA = (*STARTS, *TERMINALS, b"token_count", b"thread_settings_applied", b"model_reroute")
HEADER = re.compile(
    rb'^\s*\{\s*"timestamp"\s*:\s*"([^"]+)"\s*,\s*'
    rb'(?:"ordinal"\s*:\s*(\d+|null)\s*,\s*)?'
    rb'"type"\s*:\s*"([a-z0-9_]+)"\s*,\s*"payload"\s*:\s*'
)
EVENT = re.compile(rb'\{\s*"type"\s*:\s*"([a-z0-9_]+)"')
STRING = rb'"(?:[^"\\]++|\\.)*"'
FIELD = re.compile(rb'(?:\{|,)\s*(' + STRING + rb')\s*:\s*')
VALUE_TOKEN = re.compile(STRING + rb'|[{}\[\]]|[^"{}\[\],\s]++')
SPACE = re.compile(rb'\s*')


class Unavailable(ValueError):
    """Fixed, safe measurement error messages."""


def instant(value):
    try:
        time = datetime.fromisoformat(value)
        if time.utcoffset() is not None:
            return time.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        pass
    raise Unavailable("Expected a timezone-aware ISO timestamp.")


def cutoff_milliseconds(since):
    elapsed = since - datetime(1970, 1, 1, tzinfo=timezone.utc)
    elapsed_us = (elapsed.days * 86_400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds
    return -(-elapsed_us // 1000)


def ticks(value):
    if type(value) is not int or value < 0:
        raise Unavailable("Unsupported thread creation metadata.")
    return value


def db_source(name):
    return f"CASE WHEN json_valid(source) THEN json_extract(source, '$.subagent.thread_spawn.{name}') END"


def worker_metadata(home, thread, agent_path, since):
    path = home / "state_5.sqlite"
    if path.resolve() != path or not path.is_file():
        raise Unavailable("The local thread database is unavailable.")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")
        db.row_factory = sqlite3.Row
        columns = {row["name"] for row in db.execute("PRAGMA table_info(threads)")}
        parent = db_source("parent_thread_id")
        source_path = db_source("agent_path")
        indexed_path = "agent_path" if "agent_path" in columns else "NULL"
        created = "coalesce(created_at_ms, created_at * 1000)" if "created_at_ms" in columns else "created_at * 1000"
        select = (f"SELECT id, rollout_path, {created} AS created, {parent} AS parent, "
                  f"{source_path} AS source_path, {indexed_path} AS indexed_path "
                  "FROM threads WHERE ")
        if thread:
            row = db.execute(select + "id = ?", (str(thread),)).fetchone()
        else:
            cutoff = cutoff_milliseconds(since)
            rows = db.execute(
                select + f"({indexed_path} = ? OR {source_path} = ?) AND {created} >= ? "
                f"AND {parent} IS NOT NULL LIMIT 2", (agent_path, agent_path, cutoff)
            ).fetchall()
            if len(rows) > 1:
                raise Unavailable("Multiple workers match the agent path and time boundary.")
            row = rows[0] if rows else None
        if row is None:
            raise Unavailable("The selected local worker is unavailable.")
        try:
            key = UUID(row["id"])
            parent_key = UUID(row["parent"])
        except (ValueError, AttributeError, TypeError):
            raise Unavailable("The selected thread has no verified worker origin.") from None
        if key == parent_key or str(key) != row["id"]:
            raise Unavailable("The selected thread has no verified worker origin.")
        if row["source_path"] and row["indexed_path"] and row["source_path"] != row["indexed_path"]:
            raise Unavailable("The worker has conflicting agent path metadata.")
        if since and ticks(row["created"]) < cutoff:
            raise Unavailable("The worker predates the time boundary.")
        nested = db.execute("SELECT 1 FROM threads WHERE " + parent + " = ? LIMIT 1", (str(key),)).fetchone()
        if not nested and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='thread_spawn_edges'").fetchone():
            nested = db.execute(
                "SELECT 1 FROM thread_spawn_edges WHERE parent_thread_id = ? LIMIT 1", (str(key),)
            ).fetchone()
    return key, row["rollout_path"], bool(nested)


def rollout_path(home, raw, key):
    if not isinstance(raw, str):
        raise Unavailable("The selected worker has no rollout.")
    if os.name == "nt":
        raw = raw.removeprefix("\\\\?\\")
    path = Path(raw)
    if not path.is_absolute():
        raise Unavailable("The selected worker rollout failed path verification.")
    if not path.exists() and path.suffix == ".jsonl":
        path = path.with_suffix(".jsonl.zst")
    path = path.resolve(strict=True)
    suffix = "-" + str(key) + ".jsonl"
    if (not path.name.startswith("rollout-") or not path.name.endswith((suffix, suffix + ".zst"))
            or not path.is_file()
            or not any(root.resolve() == root and path.is_relative_to(root)
                       for root in (home / "sessions", home / "archived_sessions"))):
        raise Unavailable("The selected worker rollout failed path verification.")
    return path


@contextmanager
def compressed(stream):
    try:
        from compression import zstd
    except ImportError:
        try:
            import zstandard
        except ImportError:
            raise Unavailable("Compressed rollouts require the bundled runtime or Python 3.14+ support.") from None
        try:
            with io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(
                stream, read_across_frames=True, closefd=False
            )) as reader:
                yield reader
        except zstandard.ZstdError:
            raise Unavailable("The compressed worker rollout is invalid.") from None
    else:
        with zstd.open(stream, "rb") as reader:
            yield reader


def value_end(line, offset):
    """Skip a JSON value without deserializing fields outside the allowlist."""
    match = VALUE_TOKEN.match(line, offset)
    if match is None:
        raise Unavailable("Unsupported rollout metadata.")
    if match[0] not in (b"{", b"["):
        return match.end()
    closing_tokens = [b"}" if match[0] == b"{" else b"]"]
    for token in VALUE_TOKEN.finditer(line, match.end()):
        if token[0] in (b"{", b"["):
            closing_tokens.append(b"}" if token[0] == b"{" else b"]")
        elif token[0] in (b"}", b"]"):
            if token[0] != closing_tokens.pop():
                break
            if not closing_tokens:
                return token.end()
    raise Unavailable("Incomplete rollout metadata.")


def project(line, offset, allowed):
    result = {}
    while True:
        match = FIELD.match(line, offset)
        if match is None:
            if line[offset:offset + 2] == b"{}":
                return result
            raise Unavailable("Unsupported rollout metadata.")
        end = value_end(line, match.end())
        keys = match[1][1:-1]
        if keys in allowed:
            if keys in result:
                raise Unavailable("Duplicate rollout metadata.")
            result[keys] = json.loads(line[match.end():end])
        offset = SPACE.match(line, end).end()
        if line[offset:offset + 1] == b"}":
            return result


def events(stream):
    for line in stream:
        if not line.endswith(b"\n") or not (header := HEADER.match(line)):
            raise Unavailable("Incomplete or unsupported worker rollout.")
        kind = header[3]
        if kind == b"event_msg":
            event = EVENT.match(line, header.end())
            if not event:
                raise Unavailable("Unsupported rollout event metadata.")
            kind = event[1]
        if kind in (b"session_meta", b"turn_context", b"token_usage_record", *METADATA):
            ordinal = int(header[2]) if header[2] not in (None, b"null") else None
            yield kind, header[1], ordinal, line, header.end()


def token_usage(value):
    return PRICING["checked"](tuple(value[key] for key in KEYS))


def increment(previous, info, first_in_turn):
    current = token_usage(info["total_token_usage"])
    last = token_usage(info["last_token_usage"])
    if any(n > total for n, total in zip(last, current)):
        raise Unavailable("Inconsistent worker token counters.")
    if previous is None:
        # A fork can seed the running total with its parent's usage.
        return current, last
    if current == previous:
        return current, ZERO
    delta = tuple(n - old for n, old in zip(current, previous))
    if delta == last:
        return current, delta
    if first_in_turn and current == last:
        return current, last
    raise Unavailable("Worker token counters have a gap or an ambiguous reset.")


def model_label(value):
    return value if isinstance(value, str) and MODEL.fullmatch(value) else "unknown"


def accumulate(groups, label, usage):
    if usage != ZERO:
        groups[label] = tuple(a + b for a, b in zip(groups[label], usage))


def measure_stream(stream, key):
    rows = events(stream)
    first = next(rows, None)
    if first is None or first[0] != b"session_meta":
        raise Unavailable("The worker rollout has no session metadata.")
    head = project(first[3], first[4], (b"id", b"subagent_history_start_ordinal", b"timestamp",
                                        b"forked_from_id", b"history_mode"))
    if head.get(b"id") != str(key):
        raise Unavailable("The rollout session does not match the selected worker.")
    boundary = head.get(b"subagent_history_start_ordinal")
    if boundary is None and head.get(b"forked_from_id") and head.get(b"history_mode") != "paginated":
        raise Unavailable("The rollout contains ambiguous inherited worker history.")
    created = instant(head.get(b"timestamp") or first[1].decode("ascii"))
    active = None
    started, turn_started, ended = None, None, None
    groups = defaultdict(lambda: ZERO)
    previous = None
    finished = 0
    saw_legacy_usage = False
    model, effort = None, None

    for kind, stamp, ordinal, line, offset in rows:
        if kind == b"session_meta":
            raise Unavailable("The rollout has multiple session headers.")
        if boundary is not None:
            if type(boundary) is not int or boundary < 1 or ordinal is None:
                raise Unavailable("The worker rollout has an unsupported history boundary.")
            if ordinal < boundary:
                continue
        if kind == b"thread_settings_applied":
            meta = project(line, offset, (b"thread_id",))
            if meta.get(b"thread_id") not in (None, str(key)):
                raise Unavailable("The rollout contains ambiguous inherited worker history.")
        elif kind in STARTS:
            meta = project(line, offset, (b"turn_id", b"started_at"))
            when = instant(stamp.decode("ascii"))
            if type(meta.get(b"started_at")) is int and meta[b"started_at"] < int(created.timestamp()):
                raise Unavailable("The rollout contains ambiguous inherited worker history.")
            if active is not None or not isinstance(meta.get(b"turn_id"), str) or when < (ended or created):
                raise Unavailable("Incomplete or inconsistent worker turn boundaries.")
            active = meta[b"turn_id"]
            started = started or when
            turn_started = when
            ended = None
            first_in_turn = True
            model, effort = None, None
            legacy_groups = defaultdict(lambda: ZERO)
            legacy_error = None
            native_groups = defaultdict(lambda: ZERO)
            native_total = ZERO
            responses = {}
        elif kind in TERMINALS:
            meta = project(line, offset, (b"turn_id",))
            if active is None or meta.get(b"turn_id") != active:
                raise Unavailable("Incomplete or inconsistent worker turn boundaries.")
            active = None
            if legacy_error and not responses:
                raise legacy_error
            for label, usage in (native_groups if responses else legacy_groups).items():
                accumulate(groups, label, usage)
            ended = instant(stamp.decode("ascii"))
            if ended < turn_started:
                raise Unavailable("Inconsistent worker timing.")
            finished += 1
        elif kind == b"turn_context" and active is not None:
            meta = project(line, offset, (b"model", b"effort", b"turn_id"))
            if meta.get(b"turn_id") in (None, active):
                model = model_label(meta.get(b"model"))
                raw_effort = meta.get(b"effort")
                effort = raw_effort if raw_effort in STATS["EFFORTS"] else "unknown"
        elif kind == b"model_reroute" and active is not None:
            meta = project(line, offset, (b"to_model",))
            model = model_label(meta.get(b"to_model"))
        elif kind == b"token_usage_record":
            meta = project(line, offset, (b"thread_id", b"turn_id", b"response_id", b"model",
                                          b"usage", b"turn_token_usage"))
            if meta.get(b"thread_id") != str(key) or active is None or meta.get(b"turn_id") != active:
                raise Unavailable("A response usage record has ambiguous worker ownership.")
            response = meta.get(b"response_id")
            if not isinstance(response, str) or not response:
                raise Unavailable("A response usage record has no response identity.")
            reported = model_label(meta[b"model"]) if meta.get(b"model") is not None else (model or "unknown")
            label = reported, effort or "unknown"
            usage = token_usage(meta[b"usage"])
            cumulative = token_usage(meta[b"turn_token_usage"])
            if response in responses:
                if responses[response] != (label, usage, cumulative):
                    raise Unavailable("Conflicting usage records for a worker response.")
                continue
            native_total = tuple(a + b for a, b in zip(native_total, usage))
            if native_total != cumulative:
                raise Unavailable("Worker response counters have a gap.")
            responses[response] = label, usage, cumulative
            accumulate(native_groups, label, usage)
        elif kind == b"token_count":
            info = project(line, offset, (b"info",)).get(b"info")
            if info is None:
                continue
            current = token_usage(info["total_token_usage"])
            if active is None:
                if not saw_legacy_usage or current == previous:
                    continue
                raise Unavailable("A worker token record is outside a verified turn.")
            saw_legacy_usage = True
            try:
                previous, delta = increment(previous, info, first_in_turn)
                if delta != ZERO and model is None:
                    raise Unavailable("Worker token records have no matching model context.")
            except Unavailable as error:
                legacy_error = error
                previous = current
                continue
            if delta != ZERO:
                accumulate(legacy_groups, (model, effort), delta)
                first_in_turn = False

    if active is not None or started is None or ended is None:
        raise Unavailable("The selected worker has no verified terminal turn.")
    if not groups:
        raise Unavailable("The selected worker has no supported token records.")
    return groups, (ended - started).total_seconds(), finished


def save(home, key, task, size, outcome, retries, model, effort, usage, seconds, rates):
    STATS["group"](task, size, model, effort)
    if any(n > STATS["MAX_COUNTER"] for n in (*usage, retries, seconds)):
        raise Unavailable("Worker counters exceed the local statistics range.")
    priced = outcome in ("pass", "fail")
    signature = "/".join(format(Decimal(rate).normalize(), "f") for rate in rates) if priced else None
    value = float(PRICING["credits"](usage, rates)) if priced else 0.0
    fingerprint = hashlib.sha256(b"task-orchestrator/worker/v1\0" + key.bytes).digest()
    path = STATS["database_path"](home)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not STATS["enabled"](home):
            raise Unavailable("Local statistics are disabled.")
        db.execute(STATS["SCHEMA"])
        db.execute("CREATE TABLE IF NOT EXISTS measured_workers (digest BLOB PRIMARY KEY) WITHOUT ROWID")
        db.execute("""CREATE TRIGGER IF NOT EXISTS measured_workers_reset AFTER DELETE ON task_stats
                      BEGIN DELETE FROM measured_workers; END""")
        mark = db.execute("INSERT OR IGNORE INTO measured_workers VALUES (?)", (fingerprint,))
        if mark.rowcount == 0:
            return "duplicate"
        db.execute(STATS["ADD_OBSERVATION"], (
            task, size, model, effort, outcome == "pass", outcome == "fail", retries > 0,
            *usage, seconds, retries, int(priced), value, signature
        ))
    return "recorded"


def nonnegative(value):
    parsed = int(value)
    if not 0 <= parsed <= STATS["MAX_COUNTER"]:
        raise ValueError
    return parsed


def forecast(value):
    if not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,16})?", value):
        raise ValueError
    return Decimal(value)


def worker_id(value):
    try:
        return UUID(value)
    except ValueError:
        raise Unavailable("Expected a Codex worker UUID.") from None


def build_report(args):
    home = (args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")).expanduser().resolve()
    if not STATS["enabled"](home):
        raise Unavailable("Enable local statistics before measuring a worker.")
    since = instant(args.since) if args.since else None
    if args.agent_path and (AGENT_PATH.fullmatch(args.agent_path) is None or not since):
        raise Unavailable("An agent path requires a canonical worker path and a timezone-aware --since.")
    if args.thread and since:
        raise Unavailable("--since is only used with --agent-path.")
    key, raw, nested = worker_metadata(home, worker_id(args.thread) if args.thread else None, args.agent_path, since)
    path = rollout_path(home, raw, key)
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if path.suffix == ".zst":
            with compressed(stream) as decompressed:
                groups, seconds, turn_count = measure_stream(decompressed, key)
        else:
            groups, seconds, turn_count = measure_stream(stream, key)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise Unavailable("The rollout changed during measurement. Try again after the worker finishes.")

    rates, stamp = PRICING["rate_card"](offline=True)
    usage = PRICING["totals"](groups.values())
    per_group, prices = [], []
    for (model, effort), group in sorted(groups.items()):
        estimate = PRICING["credits"](group, rates[model]) if model in rates else None
        per_group.append({"model": model, "effort": effort, "tokens": dict(zip(KEYS, group)),
                          "estimated_credits": format(estimate, "f") if estimate is not None else None})
        prices.append(estimate)
    estimate = sum(prices, Decimal(0)) if None not in prices else None
    expected = args.expected_credits
    error = estimate - expected if estimate is not None and expected is not None else None
    percentage = error / expected * 100 if error is not None and expected else None

    status = "not_requested"
    if args.record:
        if nested:
            status = "declined_nested_workers"
        elif len(groups) != 1:
            status = "declined_multiple_model_effort_groups"
        else:
            model, effort = next(iter(groups))
            if model not in rates or effort not in STATS["EFFORTS"]:
                status = "declined_unsupported_model_or_effort"
            else:
                status = save(home, key, args.task, args.size, args.outcome, args.retries,
                              model, effort, usage, seconds, rates[model])

    return {
        "scope": "single_worker", "includes_descendants": False, "has_nested_workers": nested,
        "task": args.task, "size": args.size, "outcome": args.outcome, "retries": args.retries,
        "turns": turn_count, "wall_seconds": seconds, "tokens": dict(zip(KEYS, usage)),
        "model_efforts": per_group, "standard_rates": stamp,
        "estimated_credits": format(estimate, "f") if estimate is not None else None,
        "expected_credits": format(expected, "f") if expected is not None else None,
        "forecast_error_credits": format(error, "f") if error is not None else None,
        "forecast_error_percent": format(percentage, ".6f") if percentage is not None else None,
        "record_status": status,
    }


class MeasureParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "Measurement unavailable: invalid command arguments. See --help.\n")


def main():
    parser = MeasureParser(prog="measure.py", description=__doc__, allow_abbrev=False)
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--thread", help="Explicit local worker UUID.")
    selector.add_argument("--agent-path", help="Explicit canonical agent path.")
    parser.add_argument("--since", help="Lower creation-time bound for agent path selection.")
    parser.add_argument("--task", choices=STATS["TASKS"], required=True)
    parser.add_argument("--size", choices=STATS["SIZES"], required=True)
    parser.add_argument("--outcome", choices=STATS["OUTCOMES"], required=True)
    parser.add_argument("--retries", type=nonnegative, required=True)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--expected-credits", type=forecast)
    parser.add_argument("--codex-home", type=Path)
    try:
        print(json.dumps(build_report(parser.parse_args()), indent=2, allow_nan=False))
    except Unavailable as error:
        parser.exit(1, f"Measurement unavailable: {error}\n")
    except (OSError, sqlite3.Error, ValueError, ArithmeticError, KeyError, TypeError, EOFError):
        parser.exit(1, "Measurement unavailable: unsupported or unreadable local metadata.\n")


if __name__ == "__main__":
    main()
