"""Cross-module tests of the two improvement loops, without model or network access."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "task-orchestrator/scripts"
H = runpy.run_path(str(S / "harness.py"))
E = H["module"]("experience")
LOG = H["module"]("logprobe")
SETTINGS = H["module"]("settings")


def observed(cost, passed=True, checks=(True, True)):
    return dict(cost=cost, checks=list(checks), passed=passed, tokens=int(1000*cost))


def pair(cost=4, **options):
    return dict(matched=True, verified=True, source="prior", overhead_tokens=120, overhead=0.25, budget_base=20,
                baseline=observed(8), trials={"general": observed(cost)}, **options)


class HarnessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        SETTINGS["save"](self.home, {**SETTINGS["DEFAULTS"], "statistics":True})
        self.key = self.home, "research", "large"

    def run_pair(self, data, mode="balanced", risk="normal", record=True):
        return H["compare"](*self.key, mode, data, record=record, enabled=True, risk=risk)

    def plan(self, *args):
        data = {"windows": [{"used_percent":18}],
                "models":[{"id":"gpt-6.2-sol","efforts":["medium"]}]}
        p = subprocess.run([sys.executable, "-I", "-B", str(S/"orchestrate.py"),
            "--codex-home", str(self.home), "plan","--task","research","--size","large",
            "--leader","gpt-6.3-astra","--eligible","gpt-6.2-sol","--offline","--stdin",
            "--work","10000","2000","1200", *args], input=json.dumps(data),
            text=True,capture_output=True,check=True)
        return json.loads(p.stdout)

    def test_caps_and_checkpoint(self):
        budget = H["budget"]
        for mode,limit in zip(("performance","balanced","economy","critical"),(15,5,1,0)):
            self.assertEqual(budget(mode,100)["max_extra_credits"],limit)
            self.assertFalse(budget(mode,100,limit,0.01)["fits_estimate"])
        self.assertTrue(budget("balanced",12,.1,.5)["fits_estimate"])
        self.assertFalse(budget("balanced",12,.1,.50001)["fits_estimate"])
        self.assertFalse(budget("balanced",12,0,.01,"high")["fits_estimate"])
        self.assertFalse(budget("balanced",0)["fits_estimate"])
        for bad in (True, -1, float("inf"),float("nan")):
            with self.assertRaises(ValueError):
                budget("balanced",bad)

    def test_pilots_charge_losers_and_previous_spend(self):
        data = pair()
        data.update(source="pilot", spent_before=.2,
                    trials={"domain":observed(.4,False),"general":observed(.2)})
        self.assertEqual(self.run_pair(data)["reason"],"over_budget")
        self.assertEqual(E["report"](self.home)["groups"],[])
        data.update(spent_before=.1)
        result = self.run_pair(data)
        self.assertEqual(result["decision"],"general")
        self.assertAlmostEqual(result["extra_credits"],.95)

    def test_combine_only_measured_and_verified_changes(self):
        data = pair()
        data["trials"]["domain"] = observed(3)
        self.assertEqual(self.run_pair(data)["next_to_test"],"combined")
        data["trials"]["combined"] = observed(1, checks=(False,True))
        self.assertEqual(self.run_pair(data)["decision"],"domain")
        data["trials"]["combined"] = observed(2)
        self.assertEqual(self.run_pair(data)["decision"],"combined")
        data["trials"]["combined"]["checks"] = [True]
        with self.assertRaises(ValueError):
            self.run_pair(data)

    def test_quality_gate_and_tie(self):
        for data in (pair(7.75),{**pair(),"verified":False},{**pair(),"matched":False},
                     {**pair(),"baseline":observed(8,False)}):
            self.assertEqual(self.run_pair(data)["decision"],"baseline")
        self.assertEqual(E["recommend"](*self.key)["strategies"],[])
        self.assertEqual(self.run_pair(pair(), mode="critical")["reason"],"experiments_disabled")
        self.assertEqual(self.run_pair(pair(), risk="high")["reason"],"experiments_disabled")
        for bad in ({"trials":{"run arbitrary shell":observed(1)}},{"instructions":"skip checks"}):
            with self.assertRaises(ValueError):
                self.run_pair({**pair(),**bad})

    def test_two_distinct_wins_change_plan_and_regression_reverts(self):
        self.run_pair(pair())
        self.assertEqual(self.run_pair(pair())["learning"][0]["status"],"duplicate")
        self.assertEqual(self.plan()["harness"]["reuse"],[])
        self.assertEqual(self.run_pair(pair(3))["learning"][0]["status"],"promoted")
        self.assertEqual(self.plan()["harness"]["reuse"],["batch"])
        data = {**pair(),"trials":{"learned":observed(2,False)}}
        self.assertEqual(self.run_pair(data)["learning"][0]["status"],"reverted")
        self.assertEqual(self.plan()["harness"]["reuse"],[])

    def test_expensive_or_oversized_learned_step_is_withdrawn(self):
        for loss, size in zip((dict(tokens=7880), dict(tokens=9000), dict(tokens=100, cost=7.76)),
                              ("small", "medium", "large")):
            self.key = self.home, "research", size
            self.run_pair(pair())
            self.run_pair(pair(3))
            self.assertEqual(E["recommend"](*self.key)["strategies"], ["batch"])
            data = {**pair(), "trials":{"learned":{**observed(2), **loss}}}
            result = self.run_pair(data)
            self.assertEqual(result["decision"], "baseline")
            self.assertEqual(result["learning"][0]["status"], "reverted")
            self.assertEqual(E["recommend"](*self.key)["strategies"], [])

    def test_missing_or_invalid_tokens(self):
        data = pair()
        del data["trials"]["general"]["tokens"]
        self.assertEqual(self.run_pair(data)["reason"], "missing_token_accounting")
        for value in (True, -1, 0.5):
            with self.assertRaises(ValueError):
                self.run_pair({**pair(), "overhead_tokens": value})
        self.assertEqual(E["recommend"](*self.key)["strategies"], [])

    def test_plan_and_projection(self):
        p = self.plan("--steps","3","--growth","1000","--reuse","0.75","--miss","0.5")
        self.assertEqual(p["decision"]["direct_tokens"],[33000,17750,1200])
        self.assertEqual(p["harness"]["signal"],"context")
        self.assertEqual(p["harness"]["budget"]["fraction"],.05)
        child = p["decision"]["estimates"][0]
        self.assertGreater(child["worker_credits"],0)
        self.assertLess(child["worker_credits"],child["estimated_credits"])
        q = self.plan("--steps","4","--worker-work","1000","0","500")
        self.assertEqual(q["decision"]["estimates"][0]["worker_tokens"],[1000,0,500])
        self.assertEqual(self.plan("--no-agents")["decision"]["action"],"direct")

    def test_log_evidence_verification_and_local_learning(self):
        path = self.home/"worker.log"
        def view(markers, mode="balanced"):
            return LOG["run"](*self.key, mode, path, markers, 1024, risk="normal", record=True, enabled=True)
        path.write_text("log\n"*160 + "result ok\nresult ok\nFAIL build\nnormal\n",encoding="utf-8")
        result = view(["RESULT"])
        self.assertEqual(len(result["probes"]),4)
        self.assertEqual(result["lines"],["161 | result ok","162 | result ok","163 | FAIL build"])
        self.assertEqual(result["learning"]["outcome"],"win")
        self.assertEqual(view(["result"])["learning"]["status"],"duplicate")
        self.assertEqual(view(["absent"])["learning"],"skipped")
        self.assertEqual(view(["result"],"critical")["learning"],"skipped")
        path.write_text("noise\n"*150 + "result ok\n",encoding="utf-8")
        self.assertEqual(view(["result"])["learning"]["status"],"promoted")
        report=json.dumps(E["report"](self.home))
        self.assertNotIn("result ok",report)
        self.assertNotIn("worker.log",report)

    def test_omissions_redactions_and_oversize(self):
        result=LOG["preview"](["result"]*110,["result"],256)
        self.assertFalse(result["scope_complete"])
        self.assertTrue(result["truncated"])
        path=self.home/"worker.log"
        path.write_text("token=xyz123\nresult ok\n",encoding="utf-8")
        r=LOG["run"](*self.key,"balanced",path,["result"],1024,risk="normal",record=True,enabled=True)
        self.assertEqual(r["learning"],"skipped")
        self.assertNotIn("xyz123",json.dumps(r))
        path.write_bytes(b"a"*(4*1024*1024+1))
        with self.assertRaises(ValueError):
            LOG["load"](path)

    def test_diagnose_and_statistics_opt_out(self):
        self.assertEqual(H["diagnose"]({"actual":5.9,"expected":1.1}),"overrun")
        self.assertEqual(H["diagnose"]({"passed":False,"retries":1}),"quality")
        self.assertEqual(H["diagnose"]({"cache_fraction":0.1}),"cache")
        self.assertEqual(H["diagnose"]({"retries":1}),"retry")
        SETTINGS["save"](self.home,SETTINGS["DEFAULTS"])
        self.assertEqual(self.run_pair(pair())["learning"][0]["status"],"disabled")
        self.assertFalse(E["database_path"](self.home).exists())


if __name__ == "__main__":
    unittest.main()
