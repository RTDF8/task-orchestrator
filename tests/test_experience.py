"""Synthetic checks for the local experience library and its management CLI."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "task-orchestrator/scripts"
SCRIPT = SCRIPTS / "experience.py"
EXPERIENCE = runpy.run_path(str(SCRIPT))
SETTINGS = runpy.run_path(str(SCRIPTS / "settings.py"))


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.area = Path(area.name).resolve()
        self.home = self.area / "test profile"
        self.runtime = SETTINGS["location"](self.home).parent
        self.db = self.runtime / EXPERIENCE["DATABASE"]

    def opt_in(self, active=True):
        SETTINGS["save"](self.home, {"statistics": active})

    def observe(self, strategies=("compact",), task="code", size="small", **overrides):
        observation = dict(baseline_score=0.8, candidate_score=0.8, baseline_cost=10, candidate_cost=7,
                           overhead=1, checks_passed=True, verified=True, mode="balanced", signal="neutral")
        return EXPERIENCE["observe"](self.home, task, size, strategies, **{**observation, **overrides})

    def recommend(self, task="code", size="small"):
        return EXPERIENCE["recommend"](self.home, task, size)

    def report(self):
        return EXPERIENCE["report"](self.home)

    def cli(self, *args, check=True):
        return subprocess.run([sys.executable, "-I", "-B", str(SCRIPT), "--codex-home", str(self.home), *args],
                              capture_output=True, text=True, check=check)

    def test_opt_in_and_reset_after_turning_it_off(self):
        self.assertEqual(self.observe()["status"], "disabled")
        self.assertEqual(self.recommend(), {"strategies": []})
        self.assertFalse(self.report()["enabled"])
        self.assertFalse(self.runtime.exists())
        self.opt_in()
        self.observe()
        self.observe()
        self.opt_in(False)
        self.assertEqual(self.recommend(), {"strategies": []})
        self.assertEqual(self.report()["groups"], [])
        self.assertEqual(EXPERIENCE["rollback"](self.home, "code", "small")["status"], "disabled")
        self.assertNotEqual(self.cli("reset", check=False).returncode, 0)
        self.assertEqual(json.loads(self.cli("reset", "--yes").stdout)["status"], "reset")
        self.opt_in()
        self.assertEqual(self.report()["history"], [])
        self.assertEqual(self.report()["groups"], [])
        self.assertEqual(self.report()["contexts"], [])
        self.assertEqual(self.recommend(), {"strategies": []})

    def test_only_verified_net_wins_promote_matching_group(self):
        self.opt_in()
        self.assertEqual(self.observe(verified=False)["outcome"], "ignored")
        self.assertEqual(self.observe(overhead=3)["outcome"], "loss")
        self.assertEqual(self.observe(candidate_score=0.9, overhead=4)["outcome"], "loss")
        self.assertEqual(self.observe(candidate_score=0.7)["outcome"], "regression")
        self.assertEqual(self.observe(checks_passed=False)["outcome"], "regression")
        self.assertEqual(self.observe(("batch", "compact"))["status"], "recorded")
        self.assertEqual(self.recommend(), {"strategies": []})
        promoted = self.observe(("compact", "batch"), mode="economy", signal="cache")
        self.assertEqual(promoted, {"status": "promoted", "outcome": "win", "strategies": ["compact", "batch"],
                                    "version": 1, "supporting_wins": 2})
        self.assertEqual(self.recommend(task="review"), {"strategies": []})
        self.assertEqual(self.recommend(size="medium"), {"strategies": []})
        summary = self.report()
        self.assertEqual(summary["contexts"][0], dict(task="code", size="small", mode="balanced", signal="neutral",
                                                      wins=1, losses=4, regressions=2, ignored=1))
        self.assertEqual(summary["contexts"][1]["mode"], "economy")
        self.assertEqual(summary["contexts"][1]["signal"], "cache")
        self.assertEqual(summary["groups"][0]["candidates"][0],
                         dict(strategies=["compact"], wins=0, losses=4, regressions=2, ignored=1, support=0))

    def test_better_set_replaces_incumbent_and_verified_regression_restores_it(self):
        self.opt_in()
        for _ in range(2):
            self.observe()
        for _ in range(2):
            self.observe(("local",), candidate_cost=8)
        self.assertEqual(self.recommend()["strategies"], ["compact"])
        for _ in range(2):
            self.observe(("batch",), candidate_cost=5)
        self.assertEqual(self.recommend()["strategies"], ["batch"])
        result = self.observe(("batch",), checks_passed=False, verified=False)
        self.assertEqual(result["strategies"], ["batch"])
        result = self.observe(("batch",), checks_passed=False)
        self.assertEqual((result["status"], result["strategies"], result["version"]), ("reverted", ["compact"], 3))
        self.assertEqual(self.observe(("batch",), candidate_cost=5)["strategies"], ["compact"])
        self.assertEqual(self.observe(("batch",), candidate_cost=5)["status"], "promoted")
        self.assertEqual([entry["event"] for entry in self.report()["history"]],
                         ["promotion", "promotion", "regression", "promotion"])

    def test_manual_rollback_requires_fresh_evidence_and_skips_invalid_fallback(self):
        self.opt_in()
        for _ in range(2):
            self.observe()
            self.observe(("batch",), candidate_cost=5)
        self.observe(candidate_score=0.6)
        undo = json.loads(self.cli("rollback", "--task", "code", "--size", "small").stdout)
        self.assertEqual(undo, {"status": "rolled_back", "strategies": []})
        self.assertEqual(self.report()["history"][-1]["event"], "rollback")
        self.assertEqual(self.observe(("batch",), candidate_cost=5)["strategies"], [])
        self.assertEqual(self.observe(("batch",), candidate_cost=5)["strategies"], ["batch"])
        self.assertEqual(json.loads(self.cli("report").stdout), self.report())

    def test_rejects_bad_inputs_without_creating_database(self):
        self.opt_in()
        for override in ({"baseline_cost": float("inf")}, {"candidate_cost": float("nan")},
                         {"overhead": -1}, {"overhead": 10 ** 400}, {"verified": 1}, {"checks_passed": 1},
                         {"candidate_score": 1.01}, {"baseline_score": True}, {"mode": "unknown"},
                         {"signal": "private string"}, {"task": "private string"}, {"size": "oversized"},
                         {"strategies": ["private string"]}, {"strategies": ["local", "local"]}):
            with self.subTest(override=override):
                self.assertEqual(self.observe(**override), {"status": "invalid", "strategies": []})
        self.assertFalse(self.db.exists())
        self.assertEqual(self.recommend(task="unknown"), {"strategies": []})

    def test_linked_path_rejected_and_target_preserved(self):
        self.opt_in()
        external = self.area / "external.sqlite3"
        external.write_bytes(b"outside")
        try:
            self.db.hardlink_to(external)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Hard links unavailable: {error}")
        self.assertEqual(self.observe()["status"], "unavailable")
        self.assertEqual(self.recommend(), {"strategies": []})
        self.assertEqual(EXPERIENCE["reset"](self.home)["status"], "unavailable")
        self.assertEqual(external.read_bytes(), b"outside")

    def test_foreign_or_invalid_database_fails_safely(self):
        self.opt_in()
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE foreign_table (entry TEXT)")
            db.execute("INSERT INTO foreign_table VALUES ('synthetic private data')")
        db.close()
        self.assertEqual(self.observe()["status"], "unavailable")
        self.assertEqual(self.report()["status"], "unavailable")
        self.assertNotIn("synthetic private data", json.dumps(self.report()))
        self.assertEqual(EXPERIENCE["reset"](self.home)["status"], "unavailable")
        self.assertEqual(self.recommend(), {"strategies": []})
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT entry FROM foreign_table").fetchall(), [("synthetic private data",)])
        db.close()
        self.db.write_bytes(b"invalid sqlite database")
        self.assertEqual(self.report()["status"], "unavailable")

    def test_concurrent_first_writes_promote_once_and_keep_every_count(self):
        self.opt_in()
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: self.observe(), range(16)))
        self.assertEqual([row["status"] for row in results].count("promoted"), 1)
        self.assertEqual([row["status"] for row in results].count("recorded"), 15)
        self.assertEqual(self.report()["contexts"][0]["wins"], 16)
        self.assertEqual(self.recommend()["supporting_wins"], 16)


if __name__ == "__main__":
    unittest.main()
