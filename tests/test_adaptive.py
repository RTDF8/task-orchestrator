"""Offline end-to-end checks for subscription-aware decisions and profile controls."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "task-orchestrator/scripts/orchestrate.py"
APP = runpy.run_path(str(SCRIPT))
STRATEGY = APP["strategy"]
SOL = "gpt-6.2-sol"
LUNA = "gpt-6-luna"
LEAD = "gpt-6.3-astra"
FUTURE = "gpt-99-example"
ROWS = [{"id": name, "efforts": ["low", "medium", "high"]} for name in (SOL, LUNA, FUTURE)]


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.home = Path(area.name).resolve() / "test profile"

    def run_script(self, *args, data=None, script=SCRIPT):
        out = subprocess.run(
            [sys.executable, "-I", "-B", str(script), "--codex-home", str(self.home), *args],
            text=True, capture_output=True, input=json.dumps(data), check=True,
        )
        return json.loads(out.stdout)

    def plan(self, *args, used=80, models=ROWS):
        return self.run_script("plan", "--offline", "--stdin", "--leader", LEAD,
                               "--work", "150000", "10000", "2000",
                               "--worker-work", "15000", "1000", "2000", "--eligible", SOL, LUNA, FUTURE,
                               "--task", "code", *args,
                               data={"models": models, "windows": [{"used_percent": used}]})["decision"]

    def test_stricter_active_subscription_window_wins(self):
        self.assertEqual(STRATEGY("adaptive", [{"used_percent": 70}])["mode"], "economy")
        for value in (90, 100, 105):
            state = STRATEGY("adaptive", [{"used_percent": value}, {"used_percent": 15}])
            self.assertEqual(state["mode"], "critical")
            self.assertGreaterEqual(state["account_windows"][0]["remaining_percent"], 0)

    def test_pace_and_expiry(self):
        windows = [{"used_percent": 60, "minutes": 300, "resets_at": 18000}]
        self.assertEqual(STRATEGY("adaptive", windows, 900)["mode"], "economy")
        self.assertEqual(STRATEGY("adaptive", windows, 17000)["mode"], "balanced")
        self.assertEqual(STRATEGY("adaptive", windows, 18000)["quota"], "unavailable")
        self.assertEqual(STRATEGY("performance", windows, 900)["mode"], "performance")

    def test_unknown_is_not_exhausted_or_fully_available(self):
        state = STRATEGY("adaptive", [{"used_percent": True}, {"used_percent": -10},
                                      {"used_percent": 100, "bucket": "unrelated"},
                                      {"used_percent": 95, "resets_at": 0}])
        self.assertEqual(state["quota"], "unavailable")
        self.assertEqual(state["account_windows"], [])
        self.assertEqual(state["mode"], "balanced")

    def test_extraction_can_use_low_but_code_cannot(self):
        code = self.plan()
        self.assertEqual((code["action"], code["model"], code["effort"]), ("delegate", SOL, "medium"))
        self.assertIn(LUNA, code["excluded"])
        self.assertEqual(code["excluded"][FUTURE], "no_verified_price")
        extracted = self.plan("--task", "extract")
        self.assertEqual((extracted["model"], extracted["effort"]), (LUNA, "low"))
        self.assertEqual(self.plan("--task", "extract", used=22)["effort"], "medium")
        self.assertEqual(self.plan("--mode", "performance")["effort"], "high")

    def test_eligibility_and_risk(self):
        self.assertEqual(self.plan("--no-agents")["reason"], "no_agents")
        self.assertEqual(self.plan("--risk", "high")["action"], "direct")
        self.assertEqual(self.plan("--risk", "elevated")["effort"], "high")
        self.assertEqual(self.plan("--leader", FUTURE)["action"], "direct")
        self.assertEqual(self.plan(models=[])["action"], "direct")
        self.assertEqual(self.plan(models=[{"id": SOL, "efforts": ["low"]}])["action"], "direct")

    def test_small_step_or_lost_cache_stays_direct(self):
        self.assertEqual(self.plan("--work", "500", "0", "50")["action"], "direct")
        warm = ("--work", "2000000", "2000000", "10",
                "--worker-work", "1550000", "1550000", "10", "--retry", "0")
        # Fixed setup and handoff reduce the 22.5% nominal margin to just under 20%.
        self.assertEqual(self.plan(*warm, "--miss", "0")["action"], "direct")
        warm = tuple("1500000" if x == "1550000" else x for x in warm)
        self.assertEqual(self.plan(*warm, "--miss", "0")["action"], "delegate")
        self.assertEqual(self.plan(*warm)["action"], "direct")

    def test_strict_dual_gate_and_cached_subset(self):
        full = self.plan("--worker-work", "150000", "10000", "2000")
        self.assertEqual(full["direct_total"], 152000)
        row = full["estimates"][0]
        self.assertLess(row["estimated_credits"], full["direct_credits"])
        self.assertGreater(row["routed_total"], full["direct_total"])
        self.assertFalse(row["eligible"])
        self.assertEqual(full["reason"], "insufficient_token_savings")
        self.assertEqual(self.plan("--setup", "200000", "200000", "0")["action"], "direct")
        for used in (10, 80, 95):
            self.assertGreaterEqual(self.plan(used=used)["minimum_saving_percent"], 20)

    def test_setup_retry_fixed_and_compact_decision(self):
        plan = self.plan("--fixed", "10000", "9000", "0", "--retry", "0.5")
        row = plan["estimates"][0]
        self.assertEqual(plan["direct_total"], 162000)
        self.assertEqual(row["routed_total"], 10000+32300+1400+int(1.5*(17000+18150)))
        self.assertEqual(plan["action"], "delegate")
        args = ("plan", "--offline", "--stdin", "--leader", LEAD, "--work", "150000", "10000",
                "2000", "--eligible", SOL, "--task", "code", "--brief")
        result = self.run_script(*args, data={"models":ROWS})
        self.assertEqual(result["action"], "direct")
        result = self.run_script(*args, "--worker-work", "15000", "0", "2000", data={"models":ROWS})
        self.assertEqual(result["action"], "delegate")
        self.assertLess(result["routed_total"], result["direct_total"])
        self.assertNotIn("models", result)
        self.assertNotIn("estimates", result)
        self.assertNotIn("harness", result)

    def test_opt_in_history_changes_only_the_matching_group(self):
        self.run_script("configure", "--statistics", "on")
        record = APP["module"]("stats")["record"]
        for n in range(10):
            if n == 9:
                self.assertEqual(self.plan()["action"], "delegate")
            record(self.home, "code", "medium", SOL, "medium", 100, 50, 20, 2, "fail", 0)
        self.assertEqual(self.plan()["excluded"][SOL], "below_verified_quality_floor")
        self.assertEqual(self.plan("--size", "large")["action"], "delegate")
        self.run_script("configure", "--statistics", "off")
        self.assertEqual(self.plan()["action"], "delegate")

    def test_history_does_not_count_retries_twice(self):
        self.run_script("configure", "--statistics", "on")
        record = APP["module"]("stats")["record"]
        for _ in range(10):
            record(self.home, "code", "medium", SOL, "medium", 10000, 50, 6000, 2, "pass", 1)
        estimate = self.plan()["estimates"][0]
        self.assertEqual(estimate["verified_history"], 10)
        self.assertEqual(estimate["estimated_output"], 3000)
        self.assertEqual(estimate["retry"], 1)

    def test_profile_and_optional_hook(self):
        subprocess.run([sys.executable, "-I", "-B", str(ROOT / "install.py"), "--core-only",
                        "--codex-home", str(self.home)], check=True, capture_output=True)
        installed = self.home / "skills/task-orchestrator/scripts/orchestrate.py"
        before = self.run_script("start", "--offline", script=installed)
        self.assertEqual(before["settings"]["updates"], "notify")
        self.assertFalse(before["settings"]["statistics"])
        self.assertNotIn("update", before)
        self.run_script("configure", "--mode", "performance", "--updates", "manual", script=installed)
        self.run_script("configure", "--show-report", "on", script=installed)
        after = self.run_script("start", "--stdin", script=installed, data={})
        self.assertTrue(after["settings"]["show_report"])
        self.assertEqual(after["mode"], "performance")
        self.assertEqual(after["update"]["status"], "manual")
        snippet = self.run_script("hook-config", script=installed)
        handler = snippet["hooks"]["SessionStart"][0]["hooks"][0]
        self.assertIn("orchestrate.py", handler["command"])
        self.assertEqual(self.run_script("hook", script=installed, data={"secret": "unused"}), {})
        self.assertFalse((self.home / "hooks.json").exists())


if __name__ == "__main__":
    unittest.main()
