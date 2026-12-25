"""Exercise the local statistics CLI and controller interface in temporary profiles."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "task-orchestrator" / "scripts" / "stats.py"
STATS = runpy.run_path(str(SCRIPT))
GROUP = ("code", "small", "gpt-6.2-sol", "medium")


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name) / "Temporary profile #1"
        self.runtime = STATS["runtime"](self.home)
        self.settings = self.runtime / "settings.json"
        self.database = self.runtime / STATS["DATABASE"]

    def enabled(self, value=True):
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps({"statistics": value}), encoding="utf-8")

    def cli(self, *args, succeeds=True, option="before"):
        profile_args = ["--codex-home", str(self.home)]
        env = dict(os.environ, CODEX_HOME=str(self.home))
        if option == "before":
            args = (*profile_args, *args)
        elif option == "after":
            args = (*args, *profile_args)
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), *args], env=env,
            timeout=30, capture_output=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return result.stdout if succeeds else result.stderr

    def observation(self, **overrides):
        arguments = dict(task=GROUP[0], size=GROUP[1], model=GROUP[2], effort=GROUP[3],
                         input="1000000", cached="200000", output="100000", seconds="8.5",
                         outcome="pass", retries="0")
        arguments.update(overrides)
        return [argument for name, value in arguments.items() for argument in (f"--{name}", value)]

    def test_opt_in_is_required_for_record_report_and_profile(self):
        self.assertIn("disabled", self.cli("record", *self.observation(), option="environment"))
        self.assertFalse(self.runtime.exists())
        for value in (False, "true", 1, None):
            self.enabled(value)
            self.assertIn("disabled", self.cli("record", *self.observation(), option="after"))
            self.assertEqual(json.loads(self.cli("report")), {"enabled": False, "groups": []})
            self.assertIsNone(STATS["profile"](self.home, *GROUP))
            self.assertFalse(self.database.exists())
        self.settings.write_text("{broken", encoding="utf-8")
        self.assertIn("disabled", self.cli("record", *self.observation()))
        self.assertFalse(self.database.exists())

    def test_reads_and_reset_do_not_create_empty_database(self):
        self.enabled()
        self.assertEqual(json.loads(self.cli("report")), {"enabled": True, "groups": []})
        self.assertIsNone(STATS["profile"](self.home, *GROUP))
        self.cli("reset", "--yes")
        self.assertFalse(self.database.exists())

    def test_profile_summarizes_measured_cost_and_outcomes(self):
        self.enabled()
        self.cli("record", *self.observation(), "--credits")
        self.cli("record", *self.observation(outcome="fail", retries="2", seconds="10"), "--credits")
        self.cli("record", *self.observation(outcome="unknown", output="10", seconds="2.5"))
        self.cli("record", *self.observation(task="visual", effort="ultra", outcome="unknown"))
        result = STATS["profile"](self.home, *GROUP)
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["verified"], 2)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["unknown"], 1)
        self.assertEqual(result["success_rate"], 0.5)
        self.assertAlmostEqual(result["retry_rate"], 1 / 3)
        self.assertAlmostEqual(result["mean_retries"], 2 / 3)
        self.assertEqual(result["mean_seconds"], 7)
        self.assertEqual(result["mean_output"], 200010 / 3)
        rates, estimate = STATS["pricing"]()
        self.assertAlmostEqual(result["estimated_credits_per_verified_success"],
                               float(2 * estimate((1000000, 200000, 100000), rates[GROUP[2]])))
        report = json.loads(self.cli("report"))
        self.assertEqual(report["groups"][0], result)
        self.assertEqual(report["groups"][1]["verified"], 0)
        self.assertIsNone(report["groups"][1]["success_rate"])
        self.assertIsNone(report["groups"][1]["estimated_credits_per_verified_success"])
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT samples FROM task_stats ORDER BY task").fetchall(), [(3,), (1,)])

    def test_credit_estimate_requires_complete_and_comparable_coverage(self):
        self.enabled()
        args = (self.home, *GROUP, 1000, 200, 300, 10)
        STATS["record"](*args, "fail", 0, estimate_credits=True)
        result = STATS["profile"](self.home, *GROUP)
        self.assertEqual(result["success_rate"], 0)
        self.assertIsNone(result["estimated_credits_per_verified_success"])
        STATS["record"](*args, "pass", 0)
        result = STATS["profile"](self.home, *GROUP)
        self.assertEqual(result["priced_verified"], 1)
        self.assertIsNone(result["estimated_credits_per_verified_success"])
        STATS["reset"](self.home)
        STATS["record"](*args, "pass", 0, estimate_credits=True)
        rates, _ = STATS["pricing"]()
        with patch.dict(rates, {GROUP[2]: ["99", "10", "999"]}):
            STATS["record"](*args, "fail", 0, estimate_credits=True)
        result = STATS["profile"](self.home, *GROUP)
        self.assertEqual(result["priced_verified"], 2)
        self.assertIsNone(result["estimated_credits_per_verified_success"])

    def test_invalid_labels_and_counters_are_rejected_before_writing(self):
        self.enabled()
        missing_model = self.cli("record", *self.observation(model="gpt-6-private-text"), succeeds=False)
        self.assertIn("Unsupported model", missing_model)
        self.assertNotIn("gpt-6-private-text", missing_model)
        for bad in (
            {"task": "sensitive-text"}, {"size": "personal-size"}, {"effort": "turbo"},
            {"input": "500"}, {"cached": "-1"}, {"output": str(1 << 64)},
            {"seconds": "nan"}, {"seconds": "inf"}, {"retries": "-1"}, {"outcome": "maybe"},
        ):
            with self.subTest(bad=bad):
                self.cli("record", *self.observation(**bad), succeeds=False)
        self.assertFalse(self.database.exists())

    def test_reset_requires_yes_and_can_clear_disabled_statistics(self):
        self.enabled()
        self.cli("record", *self.observation())
        self.enabled(False)
        self.assertEqual(json.loads(self.cli("report")), {"enabled": False, "groups": []})
        self.assertIsNone(STATS["profile"](self.home, *GROUP))
        self.cli("record", *self.observation())
        self.cli("reset", succeeds=False)
        self.enabled()
        self.assertEqual(STATS["profile"](self.home, *GROUP)["samples"], 1)
        self.enabled(False)
        self.cli("reset", "--yes")
        self.enabled()
        self.assertIsNone(STATS["profile"](self.home, *GROUP))

    def test_profile_falls_back_when_statistics_are_unreadable(self):
        self.enabled()
        self.database.write_text("invalid database", encoding="utf-8")
        self.assertIsNone(STATS["profile"](self.home, *GROUP))
        self.cli("reset", "--yes")
        self.cli("record", *self.observation())
        self.assertEqual(STATS["profile"](self.home, *GROUP)["verified"], 1)

    def test_concurrent_recording_keeps_every_observation(self):
        self.enabled()

        def store(index):
            return STATS["record"](self.home, *GROUP, 100, 25, index, 1, "pass", 0)

        with ThreadPoolExecutor(max_workers=8) as executor:
            self.assertTrue(all(executor.map(store, range(1, 25))))
        result = STATS["profile"](self.home, *GROUP)
        self.assertEqual(result["verified"], 24)
        self.assertEqual(result["mean_output"], 12.5)


if __name__ == "__main__":
    unittest.main()
