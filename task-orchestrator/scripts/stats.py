"""Maintain opt-in local aggregates for the task orchestrator."""

import argparse
from contextlib import closing
from decimal import Decimal
from functools import lru_cache
import json
import os
from pathlib import Path
import runpy
import sqlite3


TASKS = ("extract", "code", "visual", "writing", "research", "planning", "review", "data")
SIZES = ("small", "medium", "large")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent")
OUTCOMES = ("pass", "fail", "unknown")
DATABASE = "statistics.sqlite3"
MAX_COUNTER = (1 << 53) - 1
SETTINGS = runpy.run_path(str(Path(__file__).with_name("settings.py")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS task_stats (
    task TEXT NOT NULL,
    size TEXT NOT NULL,
    model TEXT NOT NULL,
    effort TEXT NOT NULL,
    samples INTEGER NOT NULL,
    passed INTEGER NOT NULL,
    failed INTEGER NOT NULL,
    retried INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL CHECK (typeof(input_tokens) = 'integer'),
    cached_tokens INTEGER NOT NULL CHECK (typeof(cached_tokens) = 'integer'),
    output_tokens INTEGER NOT NULL CHECK (typeof(output_tokens) = 'integer'),
    seconds REAL NOT NULL,
    retries INTEGER NOT NULL CHECK (typeof(retries) = 'integer'),
    priced_verified INTEGER NOT NULL,
    verified_credits REAL NOT NULL,
    rates TEXT,
    PRIMARY KEY (task, size, model, effort)
) WITHOUT ROWID
"""

ADD_OBSERVATION = """
INSERT INTO task_stats VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (task, size, model, effort) DO UPDATE SET
    samples = samples + excluded.samples,
    passed = passed + excluded.passed,
    failed = failed + excluded.failed,
    retried = retried + excluded.retried,
    input_tokens = input_tokens + excluded.input_tokens,
    cached_tokens = cached_tokens + excluded.cached_tokens,
    output_tokens = output_tokens + excluded.output_tokens,
    seconds = seconds + excluded.seconds,
    retries = retries + excluded.retries,
    priced_verified = priced_verified + excluded.priced_verified,
    verified_credits = verified_credits + excluded.verified_credits,
    rates = CASE
        WHEN rates IS NULL THEN excluded.rates
        WHEN excluded.rates IS NULL OR rates = excluded.rates THEN rates
        ELSE ''
    END
"""


def runtime(home):
    return SETTINGS["location"](home).parent


def database_path(home):
    path = runtime(home) / DATABASE
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("Check linked Task Orchestrator statistics manually.")
    return path


def enabled(home):
    try:
        return SETTINGS["load"](home)["statistics"] is True
    except (OSError, ValueError):
        return False


@lru_cache(maxsize=1)
def pricing():
    helpers = runpy.run_path(str(Path(__file__).with_name("pricing.py")))
    rates, _ = helpers["rate_card"](offline=True)
    return rates, helpers["credits"]


def group(task, size, model, effort):
    rates, _ = pricing()
    for label, value, choices in (
        ("task", task, TASKS), ("size", size, SIZES),
        ("model", model, rates), ("effort", effort, EFFORTS),
    ):
        if value not in choices:
            raise ValueError(f"Unsupported {label}. Supported values: {', '.join(choices)}.")
    return task, size, model, effort


def record(home, task, size, model, effort, input_tokens, cached_tokens, output_tokens,
           seconds, outcome, retries, estimate_credits=False):
    if not enabled(home):
        return False
    key = group(task, size, model, effort)
    usage = (input_tokens, cached_tokens, output_tokens)
    if any(type(n) is not int or not 0 <= n <= MAX_COUNTER for n in (*usage, retries)):
        raise ValueError(f"Token and retry counts must be integers between 0 and {MAX_COUNTER}.")
    if cached_tokens > input_tokens:
        raise ValueError("Expected cached <= input.")
    if type(seconds) not in (int, float) or not 0 <= seconds <= MAX_COUNTER:
        raise ValueError(f"Seconds must be finite and between 0 and {MAX_COUNTER}.")
    if outcome not in OUTCOMES:
        raise ValueError("Outcome must be pass, fail, or unknown.")

    priced = estimate_credits and outcome in ("pass", "fail")
    rate_signature = None
    price = 0.0
    if priced:
        rates, estimate = pricing()
        model_rates = rates[model]
        rate_signature = "/".join(format(Decimal(rate).normalize(), "f") for rate in model_rates)
        price = float(estimate(usage, model_rates))

    path = database_path(home)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not enabled(home):
            return False
        db.execute(SCHEMA)
        db.execute(ADD_OBSERVATION, (
            *key, outcome == "pass", outcome == "fail", retries > 0, *usage,
            seconds, retries, int(priced), price, rate_signature,
        ))
    return True


def connect_existing(path, mode):
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def summary(row):
    samples = row["samples"]
    passed = row["passed"]
    failed = row["failed"]
    verified = passed + failed
    result = {
        "task": row["task"],
        "size": row["size"],
        "model": row["model"],
        "effort": row["effort"],
        "samples": samples,
        "verified": verified,
        "passed": passed,
        "failed": failed,
        "unknown": samples - verified,
        "success_rate": passed / verified if verified else None,
        "retry_rate": row["retried"] / samples,
        "mean_retries": row["retries"] / samples,
        "mean_seconds": row["seconds"] / samples,
        "mean_input": row["input_tokens"] / samples,
        "mean_cached": row["cached_tokens"] / samples,
        "mean_output": row["output_tokens"] / samples,
        "priced_verified": row["priced_verified"],
        "estimated_credits_per_verified_success": None,
    }
    if passed and row["priced_verified"] == verified and row["rates"]:
        result["estimated_credits_per_verified_success"] = row["verified_credits"] / passed
        result["standard_rates_per_million"] = row["rates"].split("/")
    return result


def rows(home, key=None):
    path = database_path(home)
    if not path.is_file() or path.stat().st_size == 0:
        return []
    with closing(connect_existing(path, "ro")) as db:
        if key is not None:
            return db.execute(
                "SELECT * FROM task_stats WHERE task = ? AND size = ? AND model = ? AND effort = ?", key,
            ).fetchall()
        return db.execute("SELECT * FROM task_stats ORDER BY task, size, model, effort").fetchall()


def profile(home: Path, task: str, size: str, model: str, effort: str) -> dict | None:
    """Return the matching aggregate when enabled and readable."""
    if not enabled(home):
        return None
    try:
        selected = rows(home, group(task, size, model, effort))
        return summary(selected[0]) if selected else None
    except (OSError, sqlite3.Error, ValueError, ArithmeticError, KeyError, IndexError):
        return None


def report(home):
    active = enabled(home)
    return {"enabled": active, "groups": [summary(row) for row in rows(home)] if active else []}


def reset(home):
    path = database_path(home)
    if path.is_file():
        try:
            with closing(connect_existing(path, "rw")) as db, db:
                db.execute("PRAGMA secure_delete = ON")
                db.execute("BEGIN IMMEDIATE")
                db.execute(SCHEMA)
                db.execute("DELETE FROM task_stats")
        except sqlite3.DatabaseError as error:
            if error.sqlite_errorcode not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                raise
            path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--codex-home", type=Path, help="The Codex profile directory.")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("record", help="Add one measured observation.", allow_abbrev=False)
    show = commands.add_parser("report", help="Show the aggregate groups as JSON.", allow_abbrev=False)
    clear = commands.add_parser("reset", help="Clear locally stored aggregates.", allow_abbrev=False)
    for command in (add, show, clear):
        command.add_argument("--codex-home", type=Path, default=argparse.SUPPRESS)
    add.add_argument("--task", choices=TASKS, required=True)
    add.add_argument("--size", choices=SIZES, required=True)
    add.add_argument("--model", required=True)
    add.add_argument("--effort", choices=EFFORTS, required=True)
    add.add_argument("--input", type=int, required=True)
    add.add_argument("--cached", type=int, required=True)
    add.add_argument("--output", type=int, required=True)
    add.add_argument("--seconds", type=float, required=True)
    add.add_argument("--outcome", choices=OUTCOMES, required=True)
    add.add_argument("--retries", type=int, required=True)
    add.add_argument("--credits", action="store_true", help="Estimate Standard credits at the bundled rates.")
    clear.add_argument("--yes", action="store_true", required=True)

    args = parser.parse_args()
    home = (args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")).expanduser()
    try:
        if args.command == "record":
            saved = record(home, args.task, args.size, args.model, args.effort,
                           args.input, args.cached, args.output, args.seconds, args.outcome,
                           args.retries, args.credits)
            print("Recorded local aggregate." if saved else "Local statistics are disabled.")
        elif args.command == "report":
            print(json.dumps(report(home), indent=2, allow_nan=False))
        else:
            reset(home)
            print("Local aggregates cleared.")
    except (OSError, sqlite3.Error, ValueError, ArithmeticError, KeyError) as error:
        parser.exit(1, f"Statistics unavailable: {error}\n")


if __name__ == "__main__":
    main()
