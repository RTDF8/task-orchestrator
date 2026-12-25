"""Exercise worker metering using only synthetic local profiles."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4


SCRIPT = Path(__file__).resolve().parents[1] / "task-orchestrator" / "scripts" / "measure.py"
MEASURE = runpy.run_path(str(SCRIPT))
STATS = MEASURE["STATS"]
SENTINEL = "PRIVATE_CONTENT_SENTINEL"
CREATED = int(datetime.fromisoformat("2026-12-25T10:00:00+00:00").timestamp())


def row(second, kind, ordinal=None, **payload):
    result = {"timestamp": f"2026-12-25T10:00:{second:02d}+00:00"}
    if ordinal is not None:
        result["ordinal"] = ordinal
    return json.dumps({**result, "type": kind, "payload": payload}) + "\n"


def event(second, kind, ordinal=None, **payload):
    return row(second, "event_msg", ordinal, type=kind, **payload)


def tokens(values):
    return dict(zip(MEASURE["KEYS"], values), reasoning_output_tokens=6,
                total_tokens=values[0] + values[2])


def count(second, total, last, ordinal=None):
    return event(second, "token_count", ordinal, info={
        "total_token_usage": tokens(total), "last_token_usage": tokens(last),
    }, rate_limits={"private": SENTINEL})


def context(second, model="gpt-6.2-sol", effort="medium", ordinal=None):
    return row(second, "turn_context", ordinal, model=model, effort=effort,
               developer_instructions=SENTINEL)


def one_turn(second=1, key="a", model="gpt-6.2-sol", total=(100, 25, 20), last=(100, 25, 20)):
    return (
        event(second, "task_started", turn_id=key, started_at=CREATED + second)
        + row(second, "response_item", type="function_call_output", output=SENTINEL)
        + context(second + 1, model)
        + count(second + 2, total, last)
        + count(second + 3, total, last)
        + event(second + 4, "task_complete", turn_id=key, last_agent_message=SENTINEL)
    )


class MeasureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name) / "Synthetic profile #1"
        self.sessions = self.home / "sessions"
        self.sessions.mkdir(parents=True)
        self.db = self.home / "state_5.sqlite"
        self.parent = uuid4()
        self.thread = uuid4()
        self.path = self.sessions / f"rollout-synthetic-{self.thread}.jsonl"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT, created_at INTEGER, "
                       "created_at_ms INTEGER, source TEXT, agent_path TEXT, private TEXT)")
        self.enroll(self.thread, self.parent, "/root/worker")
        STATS["SETTINGS"]["save"](self.home, {"statistics": True})

    def enroll(self, key, parent, agent_path, db_path=None, indexed=True):
        source = ({"subagent": {"thread_spawn": {
            "parent_thread_id": str(parent), "agent_path": agent_path,
        }}} if parent else "cli")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?)", (
                str(key), str(db_path or self.path), CREATED, CREATED * 1000,
                json.dumps(source), agent_path if indexed else None, SENTINEL,
            ))

    def write(self, records, **meta):
        with self.path.open("w", encoding="utf-8", newline="") as stream:
            stream.write(row(0, "session_meta", id=str(self.thread), base_instructions=SENTINEL, **meta))
            stream.write(records)

    def cli(self, *args, succeeds=True, select=True):
        selector = ["--thread", str(self.thread)] if select else []
        process = subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), "--codex-home", str(self.home),
             "--task", "code", "--size", "medium", "--outcome", "pass", "--retries", "0",
             *selector, *args],
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(process.returncode == 0, succeeds, process.stderr)
        for private in (str(self.home), str(self.thread), str(self.parent), SENTINEL, "/root/worker"):
            self.assertNotIn(private, process.stdout + process.stderr)
        return json.loads(process.stdout) if succeeds else process.stderr

    def test_exact_scope_forecast_and_read_only(self):
        self.write(one_turn())
        before = self.db.read_bytes(), self.path.read_bytes()
        result = self.cli("--expected-credits", "0.010")
        self.assertEqual(result["scope"], "single_worker")
        self.assertFalse(result["includes_descendants"])
        self.assertEqual(result["wall_seconds"], 4)
        self.assertEqual(result["tokens"], dict(zip(MEASURE["KEYS"], (100, 25, 20))))
        self.assertEqual(result["model_efforts"][0]["effort"], "medium")
        self.assertEqual(result["estimated_credits"], "0.0088125")
        self.assertEqual(result["forecast_error_credits"], "-0.0011875")
        self.assertEqual(result["forecast_error_percent"], "-11.875000")
        self.assertEqual(result["record_status"], "not_requested")
        self.assertEqual(before, (self.db.read_bytes(), self.path.read_bytes()))
        self.assertFalse(STATS["database_path"](self.home).exists())

    def test_required_opt_in_and_verified_worker_origin(self):
        STATS["SETTINGS"]["save"](self.home, {"statistics": False})
        self.assertIn("Enable local statistics", self.cli(succeeds=False))
        STATS["SETTINGS"]["save"](self.home, {"statistics": True})
        parent = uuid4()
        self.enroll(parent, None, None)
        self.assertIn("worker origin", self.cli("--thread", str(parent), succeeds=False, select=False))

    def test_path_resolution_time_and_uniqueness(self):
        self.write(one_turn())
        self.assertEqual(self.cli("--agent-path", "/root/worker", "--since", "2026-12-25T12:00:00+02:00",
                                  select=False)["turns"], 1)
        self.assertIn("unavailable", self.cli("--agent-path", "/root/worker", "--since",
                                             "2026-12-25T10:00:01Z", select=False, succeeds=False))
        self.assertIn("timezone-aware", self.cli("--agent-path", "/root/worker", "--since",
                                                "2026-12-25T10:00:00", select=False, succeeds=False))
        self.enroll(uuid4(), self.parent, "/root/worker", indexed=False)
        self.assertIn("Multiple workers", self.cli("--agent-path", "/root/worker", "--since",
                                                   "2026-12-25T10:00:00Z", select=False, succeeds=False))

    def test_atomic_record_deduplicates_both_selectors_and_reset(self):
        self.write(one_turn())
        with ThreadPoolExecutor() as pool:
            id_run = pool.submit(self.cli, "--record")
            path_run = pool.submit(self.cli, "--record", "--agent-path", "/root/worker", "--since",
                                   "2026-12-25T10:00:00Z", select=False)
        self.assertCountEqual([id_run.result()["record_status"], path_run.result()["record_status"]],
                              ["recorded", "duplicate"])
        self.assertEqual(STATS["report"](self.home)["groups"][0]["samples"], 1)
        db_path = STATS["database_path"](self.home)
        self.assertNotIn(str(self.thread).encode(), db_path.read_bytes())
        STATS["reset"](self.home)
        self.assertEqual(self.cli("--record")["record_status"], "recorded")

    def test_nested_or_mixed_runs_are_reportable_without_recording(self):
        self.write(one_turn())
        self.enroll(uuid4(), self.thread, "/root/worker/child")
        result = self.cli("--record")
        self.assertTrue(result["has_nested_workers"])
        self.assertEqual(result["record_status"], "declined_nested_workers")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM threads WHERE id != ?", (str(self.thread),))
        self.write(one_turn() + one_turn(10, "b", "gpt-6-luna", total=(200, 50, 40)))
        result = self.cli("--record")
        self.assertEqual(result["record_status"], "declined_multiple_model_effort_groups")
        self.assertEqual(result["tokens"], dict(zip(MEASURE["KEYS"], (200, 50, 40))))
        self.assertEqual(result["wall_seconds"], 13)
        self.assertFalse(STATS["database_path"](self.home).exists())

    def test_durable_history_boundary_and_seeded_usage(self):
        self.write(
            count(0, (1000, 100, 400), (1000, 100, 400), 1)
            + event(1, "turn_started", 2, turn_id="a")
            + context(2, ordinal=3)
            + count(3, (1100, 125, 420), (100, 25, 20), 4)
            + event(4, "turn_complete", 5, turn_id="a"),
            ordinal=0, subagent_history_start_ordinal=2,
        )
        self.assertEqual(self.cli()["tokens"], dict(zip(MEASURE["KEYS"], (100, 25, 20))))

    def test_per_response_usage_prefers_reported_model_and_deduplicates_legacy_counts(self):
        self.write(
            event(1, "task_started", turn_id="a")
            + context(2, "gpt-6.2-sol")
            + row(3, "token_usage_record", thread_id=str(self.thread), turn_id="a",
                  response_id="synthetic", model="gpt-6-luna", usage=tokens((100, 25, 20)),
                  turn_token_usage=tokens((100, 25, 20)))
            + count(4, (100, 25, 20), (100, 25, 20))
            + event(5, "task_complete", turn_id="a")
        )
        result = self.cli()
        self.assertEqual(len(result["model_efforts"]), 1)
        self.assertEqual(result["model_efforts"][0]["model"], "gpt-6-luna")
        self.assertEqual(result["tokens"], dict(zip(MEASURE["KEYS"], (100, 25, 20))))

    def test_incomplete_or_unverified_rollout(self):
        self.write(one_turn() + event(10, "task_started", turn_id="later"))
        self.assertIn("terminal turn", self.cli("--record", succeeds=False))
        self.write(one_turn() + '{"timestamp":')
        self.assertIn("Incomplete", self.cli(succeeds=False))
        self.assertFalse(STATS["database_path"](self.home).exists())
        self.path.write_text(row(0, "session_meta", id=str(uuid4())) + one_turn(), encoding="utf-8")
        self.assertIn("does not match", self.cli(succeeds=False))

    def test_paths_outside_profile_are_refused(self):
        self.path = self.home / self.path.name
        self.write(one_turn())
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE threads SET rollout_path = ?", (str(self.path),))
        self.assertIn("failed path verification", self.cli(succeeds=False))

    def test_compressed_rollout(self):
        try:
            from compression import zstd
            pack = zstd.compress
        except ImportError:
            try:
                import zstandard
                pack = zstandard.ZstdCompressor().compress
            except ImportError:
                self.skipTest("No zstd support in this Python runtime.")
        self.write(one_turn())
        self.path.with_suffix(".jsonl.zst").write_bytes(pack(self.path.read_bytes()))
        self.path.unlink()
        self.assertEqual(self.cli()["turns"], 1)


if __name__ == "__main__":
    unittest.main()
