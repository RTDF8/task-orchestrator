"""Adversarial checks on price, quality, ordering and trial integrity. No live model calls."""
from copy import deepcopy
from pathlib import Path
import runpy
import tempfile
import unittest

A = runpy.run_path(str(Path(__file__).resolve().parents[1]/"tools/arena.py"))


def samples():
    def row(size):
        return dict(tokens=100*size,credits=str(size),calls=1,valid=True,seconds=1,usage=[80*size,40*size,20*size])
    return [dict(A=row(100),B=row(80),group="mechanical" if n%10<4 else "independent",
                 identity=str(n),block=n//10,slug=str(n%10)) for n in range(20)]


class ArenaTests(unittest.TestCase):
    def test_equal_floor_accepted_regression_or_one_bad_block_rejected(self):
        rows = samples()
        self.assertTrue(A["summarize"](rows)["gate_passed"])
        rows[1]["B"]["valid"] = False
        self.assertFalse(A["summarize"](rows)["gate_passed"])
        for field in ("tokens","credits"):
            rows = samples()
            rows[1]["B"][field] = int(rows[1]["B"][field])+1
            rows[-1]["B"][field] = 0
            self.assertFalse(A["summarize"](rows)["gate_passed"])
        self.assertFalse(A["summarize"](samples()[:-1])["gate_passed"])

    def test_independent_gate_can_fail_even_when_mixed_workload_wins(self):
        rows = samples()
        rows[0]["B"]["tokens"] = 0
        rows[4]["B"]["tokens"] += 1
        result = A["summarize"](rows)
        self.assertTrue(result["gate_passed"])
        self.assertFalse(result["independent_passed"])

    def test_control_failure_and_duplicate_easy_work_cannot_hide_regression(self):
        rows = samples()
        rows[0]["A"]["valid"] = False
        rows[0]["B"]["tokens"] = 0
        rows[1]["B"]["tokens"] += 1
        self.assertFalse(A["summarize"](rows)["gate_passed"])
        rows[0]["A"]["valid"] = True
        rows[0]["identity"] = rows[10]["identity"]
        rows[10]["B"]["tokens"] = 0
        rows[0]["B"]["tokens"] = 8000
        rows[1]["B"]["tokens"] = 8000
        rows[11]["B"]["tokens"] += 1
        report = A["summarize"](rows)
        self.assertTrue(report["groups"]["all"]["eligible"])
        self.assertFalse(report["gate_passed"])

    def test_frozen_corpus_and_mirrored_order(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()/"run"
            plan = A["prepare"](root)
            self.assertEqual(A["validate"](root),plan)
            orders = [{r["slug"]:r["arm"] for r in plan["schedule"][i:i+20:2]} for i in (0,20)]
            self.assertEqual(list(orders[0].values()).count("A"),5)
            self.assertTrue(all(arm!=orders[1][slug] for slug,arm in orders[0].items()))
            with self.assertRaises(ValueError):
                A["generate"](root/"other",[3,3],0)
            (root/"cases/0/deploy/rollout.log").write_text("changed")
            with self.assertRaises(ValueError):
                A["validate"](root)

    def test_only_exact_verified_local_results_are_free(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            A["LOCAL"]["build"](root,123)
            with A["G"]["Gateway"](home=root) as gw:
                for slug in A["LOCAL"]["NAMES"]:
                    case = root/slug
                    req = A["read"](case/"request.json")
                    row = dict(gw.solve(req,case),arm="B")
                    self.assertTrue(A["LOCAL"]["grade"](case,row["answer"]))
                    self.assertFalse(A["LOCAL"]["grade"](case,row["answer"]+"7"))
                    A["verify"](row,req,case)
                    for fake in (dict(row,arm="A"),dict(row,answer="wrong")):
                        with self.assertRaises(ValueError):
                            A["verify"](fake,req,case)

    def test_verify_reprices_every_attempt_and_cached_input_once(self):
        attempt = dict(model=A["G"]["LEADER"],effort="high",usage=[150,50,10],credits="0.0305",complete=True)
        rec = dict(version=A["G"]["APP"]["VERSION"],route="direct",rates=A["STAMP"],status="ok",
                   metered=True,attempts=[attempt,attempt],tokens=320,usage=[300,100,20],
                   credits="0.061",seconds=3.0,packed=0)
        row = dict(receipt=rec,arm="A",answer="yes")
        A["verify"](row,{},None)
        for changes in (dict(metered=False),dict(tokens=420),dict(credits="0.03"),dict(packed=1),dict(attempts=[attempt])):
            bad = deepcopy(row)
            bad["receipt"].update(changes)
            with self.assertRaises(ValueError):
                A["verify"](bad,{},None)
