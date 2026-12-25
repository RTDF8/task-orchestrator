"""Cross-check routing against independent arithmetic without an account or LLM."""
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import math
import runpy
from types import SimpleNamespace
import unittest

APP = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                         "task-orchestrator/scripts/orchestrate.py"))
LEADER, WORKER = "gpt-6.3-astra", "gpt-6.2-sol"
RATES = {LEADER: (200, 10, 1000), WORKER: (50, D("2.5"), 250)}


class RouteBudgetTests(unittest.TestCase):
    def test_decisions_across_cache_size_price_and_retry(self):
        decisions = set()
        for mode, size, cached, part, miss, retry in product(
                ("performance", "balanced", "economy", "critical"),
                (2000, 100000, 500000), (0, 50, 100), (10, 70, 100), (0, 1),
                (D("0"), D("0.15"), D("0.8"))):
            i = size * part // 100
            c = i * cached // 100
            direct = size + 500 + 2000
            routed = 2000 + 32300 + 1400 + math.ceil((i + 500 + 18150) * (1 + retry))
            direct_cost = 400000 + (size - size*cached//100)*200 + size*cached//100*10 + 500000
            worker_cost = (i - c + c*miss + 18000)*50 + c*(1-miss)*D("2.5") + 650*250
            route_cost = 400000 + 6700000 + 440000 + (1+retry)*worker_cost
            keep = D("0.80") if mode == "performance" else D("0.90")
            expect = routed <= direct*keep and route_cost <= direct_cost*keep
            args = SimpleNamespace(
                leader=LEADER, eligible=[WORKER], task="code", size="large", risk="normal",
                no_agents=False, steps=1, growth=0, reuse=D(0), miss=D(miss), retry=retry,
                work=(size, size*cached//100, 500), worker_work=(i, c, 500),
                fixed=(2000, 0, 0), setup=(32000, 0, 300),
                leader_extra=(1200, 0, 200), worker_extra=(18000, 0, 150))
            plan = APP["select"](args, {"mode":mode, "models":{WORKER:["medium", "high"]}},
                                 RATES, None)
            choice = plan["action"]
            decisions.add(choice)
            self.assertEqual(choice, "delegate" if expect else "direct", (mode, args))
            self.assertEqual(plan["estimates"][0]["routed_total"], routed)
        self.assertEqual(decisions, {"delegate", "direct"})
