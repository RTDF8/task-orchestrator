"""Maintain opt-in, local experience from verified paired task results."""

import argparse
from contextlib import closing, contextmanager
import json
import math
import os
from pathlib import Path
import runpy
import sqlite3
import stat

SCRIPTS = Path(__file__).parent
SETTINGS = runpy.run_path(str(SCRIPTS / "settings.py"))
STATS = runpy.run_path(str(SCRIPTS / "stats.py"))
TASKS = STATS["TASKS"]
SIZES = STATS["SIZES"]
MODES = SETTINGS["MODES"]
STRATEGIES = ("compact", "batch", "filter", "checkpoint", "local", "isolate", "verify", "reuse")
SIGNALS = ("cache", "overrun", "retry", "quality", "context", "success", "neutral")
EVENTS = ("promotion", "regression", "rollback")
MIN_WINS = 2
DATABASE = "experience.sqlite3"
APPLICATION_ID = 0x544F4558
VERSION = 1
STORAGE_ERRORS = (OSError, sqlite3.Error, ValueError, RuntimeError, TypeError, IndexError, ArithmeticError)

SCHEMA = (
    "CREATE TABLE receipts (task TEXT, size TEXT, strategies TEXT, fingerprint BLOB, "
    "PRIMARY KEY(task,size,strategies,fingerprint)) WITHOUT ROWID",
    """CREATE TABLE evidence (
        task TEXT, size TEXT, strategies TEXT,
        wins INTEGER NOT NULL, losses INTEGER NOT NULL, regressions INTEGER NOT NULL,
        ignored INTEGER NOT NULL, support INTEGER NOT NULL, savings REAL NOT NULL,
        generation INTEGER NOT NULL,
        PRIMARY KEY (task, size, strategies)
    ) WITHOUT ROWID""",
    """CREATE TABLE contexts (
        task TEXT, size TEXT, mode TEXT, signal TEXT,
        wins INTEGER NOT NULL, losses INTEGER NOT NULL, regressions INTEGER NOT NULL,
        ignored INTEGER NOT NULL,
        PRIMARY KEY (task, size, mode, signal)
    ) WITHOUT ROWID""",
    """CREATE TABLE history (
        task TEXT, size TEXT, version INTEGER,
        strategies TEXT, generation INTEGER, fallback INTEGER,
        event TEXT NOT NULL,
        PRIMARY KEY (task, size, version)
    ) WITHOUT ROWID""",
)


def enabled(home):
    return SETTINGS["load"](home)["statistics"] is True


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def database_path(home):
    root = Path(os.path.abspath(Path(home).expanduser()))
    path = root / "skill-runtimes" / "task-orchestrator" / DATABASE
    for directory in reversed(path.parents):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            continue
        if linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("Invalid experience directory.")
    for suffix in ("", "-journal", "-wal", "-shm"):
        file = path.with_name(path.name + suffix)
        try:
            info = file.lstat()
        except FileNotFoundError:
            continue
        if linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Invalid experience database path.")
    return path


@contextmanager
def connect(home, *, write=False, create=False):
    path = database_path(home)
    if not create and not path.exists():
        yield None
        return
    if create:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        path = database_path(home)
    mode = "rwc" if create else "rw" if write else "ro"
    with closing(sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        app_id = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if create and (app_id, version) == (0, 0) and not db.execute(
            "SELECT 1 FROM sqlite_schema LIMIT 1"
        ).fetchone():
            for statement in SCHEMA:
                db.execute(statement)
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            db.execute(f"PRAGMA user_version = {VERSION}")
        elif (app_id, version) != (APPLICATION_ID, VERSION):
            raise ValueError("Unrecognized experience database.")
        yield db


def valid_group(task, size):
    return type(task) is str and task in TASKS and type(size) is str and size in SIZES


def strategy_key(strategies):
    if type(strategies) not in (tuple, list) or not 1 <= len(strategies) <= len(STRATEGIES):
        raise ValueError("Invalid strategies.")
    if any(type(strategy) is not str or strategy not in STRATEGIES for strategy in strategies):
        raise ValueError("Invalid strategies.")
    if len(set(strategies)) != len(strategies):
        raise ValueError("Duplicate strategies.")
    return ",".join(strategy for strategy in STRATEGIES if strategy in strategies)


def saved_strategies(value):
    if type(value) is not str or strategy_key(value.split(",")) != value:
        raise ValueError("Invalid stored strategies.")
    return value.split(",")


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid experience counter.")
    return value


def finite_number(value, maximum=math.inf):
    try:
        return type(value) in (float, int) and 0 <= value <= maximum and math.isfinite(value)
    except OverflowError:
        return False


def head(db, group):
    return db.execute(
        "SELECT * FROM history WHERE task = ? AND size = ? ORDER BY version DESC LIMIT 1", group,
    ).fetchone()


def evidence(db, group, strategies):
    return db.execute(
        "SELECT * FROM evidence WHERE task = ? AND size = ? AND strategies = ?", (*group, strategies),
    ).fetchone()


def usable_evidence(db, group, policy):
    if policy is None or policy["strategies"] is None:
        return None
    saved_strategies(policy["strategies"])
    row = evidence(db, group, policy["strategies"])
    if (row is None or count(row["generation"]) != count(policy["generation"])
            or count(row["support"]) < MIN_WINS):
        return None
    if not finite_number(row["savings"], row["support"]):
        raise ValueError("Invalid savings aggregate.")
    return row


def current_result(db, group, policy):
    row = usable_evidence(db, group, policy)
    if row is None:
        return {"strategies": []}
    return {"strategies": saved_strategies(policy["strategies"]), "version": count(policy["version"]),
            "supporting_wins": row["support"]}


def recommend(home, task, size):
    """Return the active recommendation for this group, or an empty strategy list."""
    group = task, size
    if valid_group(*group):
        try:
            if enabled(home):
                with connect(home) as db:
                    if db is not None:
                        return current_result(db, group, head(db, group))
        except STORAGE_ERRORS:
            pass
    return {"strategies": []}


def reset_support(db, group, strategies):
    db.execute(
        """UPDATE evidence SET support = 0, savings = 0, generation = generation + 1
           WHERE task = ? AND size = ? AND strategies = ?""", (*group, strategies),
    )


def transition(db, group, head_version, event, strategies=None, generation=None, fallback=None):
    db.execute(
        "INSERT INTO history VALUES (?, ?, ?, ?, ?, ?, ?)",
        (*group, head_version + 1, strategies, generation, fallback, event),
    )
    return head(db, group)


def restore(db, group, current, event):
    """Follow prior versions until there is one with still-valid evidence."""
    version, previous = count(current["version"]), current["fallback"]
    while previous is not None:
        if not 0 < count(previous) < version:
            raise ValueError("Invalid policy history.")
        policy = db.execute(
            "SELECT * FROM history WHERE task = ? AND size = ? AND version = ?", (*group, previous),
        ).fetchone()
        if policy is None:
            raise ValueError("Missing prior policy.")
        if usable_evidence(db, group, policy) is not None:
            return transition(db, group, current["version"], event, policy["strategies"],
                              policy["generation"], policy["fallback"])
        version, previous = previous, policy["fallback"]
    return transition(db, group, current["version"], event)


def aggregate(db, group, key, mode, signal, outcome, savings):
    wins = int(outcome == "win")
    outcomes = wins, int(outcome in ("loss", "regression")), int(outcome == "regression"), int(outcome == "ignored")
    updates = """wins = wins + excluded.wins, losses = losses + excluded.losses,
                 regressions = regressions + excluded.regressions, ignored = ignored + excluded.ignored"""
    db.execute(
        f"""INSERT INTO evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            ON CONFLICT (task, size, strategies) DO UPDATE SET {updates},
            support = support + excluded.support, savings = savings + excluded.savings""",
        (*group, key, *outcomes, wins, savings),
    )
    db.execute(
        f"""INSERT INTO contexts VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (task, size, mode, signal) DO UPDATE SET {updates}""",
        (*group, mode, signal, *outcomes),
    )


def result(status, **fields):
    return {"status": status, "strategies": [], **fields}


def observe(home, task, size, strategies, *, baseline_score, candidate_score, baseline_cost,
            candidate_cost, overhead, checks_passed, verified, mode, signal, fingerprint=None, smaller=True):
    """Record aggregate evidence and update the group's learned policy atomically."""
    group = task, size
    if (not valid_group(*group) or type(mode) is not str or mode not in MODES
            or type(signal) is not str or signal not in SIGNALS
            or type(smaller) is not bool or type(checks_passed) is not bool or type(verified) is not bool
            or not all(finite_number(value, 1) for value in (baseline_score, candidate_score))
            or not all(finite_number(value) for value in (baseline_cost, candidate_cost, overhead))):
        return result("invalid")
    try:
        key = strategy_key(strategies)
    except ValueError:
        return result("invalid")
    total_cost = candidate_cost + overhead
    savings = 0.0
    if not verified:
        outcome = "ignored"
    elif not checks_passed or candidate_score < baseline_score:
        outcome = "regression"
    elif smaller and total_cost < baseline_cost:
        outcome = "win"
        savings = (baseline_cost - total_cost) / baseline_cost
    else:
        outcome = "loss"
    try:
        if not enabled(home):
            return result("disabled")
        with connect(home, write=True, create=True) as db:
            if not enabled(home):
                return result("disabled")
            current = head(db, group)
            incumbent = usable_evidence(db, group, current)
            if fingerprint is not None:
                if type(fingerprint) is not bytes or len(fingerprint) != 32:
                    return result("invalid")
                receipt = db.execute("INSERT OR IGNORE INTO receipts VALUES (?,?,?,?)",
                                     (*group, key, fingerprint))
                if not receipt.rowcount:
                    return result("duplicate", **current_result(db, group, current))
            aggregate(db, group, key, mode, signal, outcome, savings)
            status = "recorded"
            if outcome in ("regression", "loss"):
                reset_support(db, group, key)
                if current is not None and current["strategies"] == key:
                    current = restore(db, group, current, "regression" if outcome == "regression" else "rollback")
                    status = "reverted"
            if outcome == "win" and (current is None or current["strategies"] != key):
                candidate = evidence(db, group, key)
                if candidate["support"] >= MIN_WINS and (incumbent is None or
                        candidate["savings"] / candidate["support"] > incumbent["savings"] / incumbent["support"]):
                    version = current["version"] if current is not None else 0
                    current = transition(db, group, version, "promotion", key, candidate["generation"],
                                         version if incumbent is not None else None)
                    status = "promoted"
            return result(status, outcome=outcome, **current_result(db, group, current))
    except STORAGE_ERRORS:
        return result("unavailable")


def rollback(home, task, size):
    """Withdraw this group's learned policy and restore an earlier eligible version."""
    group = task, size
    if not valid_group(*group):
        return result("invalid")
    try:
        if not enabled(home):
            return result("disabled")
        with connect(home, write=True) as db:
            if not enabled(home):
                return result("disabled")
            current = head(db, group) if db is not None else None
            if current is None or current["strategies"] is None:
                return result("no_policy")
            reset_support(db, group, current["strategies"])
            restored = restore(db, group, current, "rollback")
            return result("rolled_back", **current_result(db, group, restored))
    except STORAGE_ERRORS:
        return result("unavailable")


def report(home):
    """Return aggregate counts and version history for the opt-in profile."""
    summary = {"enabled": False, "status": "disabled", "groups": [], "contexts": [], "history": []}
    try:
        if not enabled(home):
            return summary
        summary.update(enabled=True, status="available")
        with connect(home) as db:
            if db is None:
                return summary
            groups = {}
            for row in db.execute("SELECT * FROM evidence ORDER BY task, size, strategies"):
                key = row["task"], row["size"]
                if not valid_group(*key):
                    raise ValueError("Invalid stored group.")
                groups.setdefault(key, []).append({"strategies": saved_strategies(row["strategies"]),
                    **{field: count(row[field]) for field in ("wins", "losses", "regressions", "ignored", "support")}})
            contexts = []
            for row in db.execute("SELECT * FROM contexts ORDER BY task, size, mode, signal"):
                if not valid_group(row["task"], row["size"]) or row["mode"] not in MODES or row["signal"] not in SIGNALS:
                    raise ValueError("Invalid stored context.")
                contexts.append({**{field: row[field] for field in ("task", "size", "mode", "signal")},
                    **{field: count(row[field]) for field in ("wins", "losses", "regressions", "ignored")}})
            history = []
            for row in db.execute("SELECT * FROM history ORDER BY task, size, version"):
                if not valid_group(row["task"], row["size"]) or row["event"] not in EVENTS:
                    raise ValueError("Invalid stored transition.")
                history.append({"task": row["task"], "size": row["size"], "version": count(row["version"]),
                                "event": row["event"], "strategies": saved_strategies(row["strategies"])
                                if row["strategies"] is not None else []})
            summary.update(groups=[{"task": task, "size": size, "candidates": entries,
                                    **current_result(db, (task, size), head(db, (task, size)))}
                                   for (task, size), entries in groups.items()], contexts=contexts, history=history)
    except STORAGE_ERRORS:
        summary["status"] = "unavailable"
    return summary


def reset(home):
    """Clear experience, including history, regardless of the opt-in setting."""
    try:
        with connect(home, write=True) as db:
            if db is not None:
                db.execute("PRAGMA secure_delete = ON")
                for table in ("evidence", "contexts", "history", "receipts"):
                    db.execute(f"DELETE FROM {table}")
        return result("reset")
    except STORAGE_ERRORS:
        return result("unavailable")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--codex-home", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("report", allow_abbrev=False)
    clear = commands.add_parser("reset", allow_abbrev=False)
    undo = commands.add_parser("rollback", allow_abbrev=False)
    for command in (show, clear, undo):
        command.add_argument("--codex-home", type=Path, default=argparse.SUPPRESS)
    clear.add_argument("--yes", action="store_true", required=True)
    undo.add_argument("--task", choices=TASKS, required=True)
    undo.add_argument("--size", choices=SIZES, required=True)
    args = parser.parse_args()
    home = args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if args.command == "report":
        output = report(home)
    elif args.command == "rollback":
        output = rollback(home, args.task, args.size)
    else:
        output = reset(home)
    print(json.dumps(output, indent=2, allow_nan=False))
    if output["status"] == "unavailable":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
