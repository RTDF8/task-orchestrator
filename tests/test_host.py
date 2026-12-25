"""Frozen, synthetic host counters. No real session or user content is read."""
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest

R = Path(__file__).resolve().parents[1]
H = runpy.run_path(str(R/"task-orchestrator/scripts/host.py"))
T = runpy.run_path(str(R/"task-orchestrator/scripts/team.py"))
A, L = "gpt-6.3-astra", "gpt-6-luna"
P, stamp = T["ROUTE"]["rate_card"](True, False)


def event(kind, **fields):
    val = dict(timestamp="2026-01-01T10:00:00Z", type=kind, payload=fields)
    return (json.dumps(val)+"\n").encode()


def response(name, n, weight=1):
    def usage(n):
        return dict(input_tokens=100*n, cached_input_tokens=80*n, output_tokens=10*n)
    return event("token_usage_record", thread_id="t", turn_id="u", model=A,
                 response_id=name, usage=usage(weight), turn_token_usage=usage(n))


START = event("session_meta", id="t")+event("event_msg", type="task_started", turn_id="u")
END = event("event_msg", type="task_complete", turn_id="u")


class HostTests(unittest.TestCase):
    def test_live_and_completed_counters_never_add_legacy_twice(self):
        data = (START+response("a",1)+response("a",1)
                +event("event_msg",type="token_count",info={})+response("b",2))
        live = H["read_turn"](io.BytesIO(data),"t")
        self.assertEqual(live["usage"], (200,160,20))
        self.assertEqual(live["responses"], 2)
        req = H["remaining"](dict(host=[200,0,50],leader=A),live)
        self.assertEqual(req["host"], [400,160,70])
        with self.assertRaises(ValueError):
            H["remaining"](dict(host=[200,0,50],leader=L),live)
        final = H["read_turn"](io.BytesIO(data+response("c",3)+END),"t",live["host_key"])
        self.assertTrue(final["complete"])
        receipt = dict(host_key=live["host_key"], host_model=A, metering_complete=True, status="completed",
                       rates=stamp, jobs=[dict(output="j",model=L,optional=False)],
                       results={"j":dict(status="completed",usage=[60,0,2])}, team_usage=[60,0,2])
        got = H["reconcile"](final,receipt,P,stamp)
        self.assertEqual(got["tokens"],392)
        self.assertEqual(got["usage"], (360,240,32))
        for bad in (dict(receipt,host_key="other"), dict(receipt,team_usage=[0,0,0]),
                    dict(receipt, metering_complete=False),dict(receipt,jobs=receipt["jobs"]*2)):
            with self.assertRaises(ValueError):
                H["reconcile"](final,bad,P,stamp)
        with self.assertRaises(ValueError):
            H["reconcile"](live,receipt,P,stamp)

    def test_reject_gaps_ownership_conflicts_and_closed_turns(self):
        for fragment in (response("a",2),response("a",1)+response("a",2),response("a",1)+END,
                         response("a",1).replace(b'"thread_id": "t"',b'"thread_id": "x"')):
            with self.assertRaises(ValueError):
                H["read_turn"](io.BytesIO(START+fragment),"t")

    def test_gate_stops_before_workers_if_host_usage_grows(self):
        runner = T["Supervisor"](None, [], dict(host_reserve=10, host_credits="0.1",
                    savings_ceiling=dict(tokens=80, credits="1"), budget=dict(tokens=100, credits=2)),
                    P, lambda:(81,T["D"]("0.3")))
        self.assertEqual(runner.run(),"budget_stop")

    def test_v4_rule_migration_preserves_profile(self):
        a = runpy.run_path(str(R/"task-orchestrator/scripts/activate.py"))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            for old, new in (("V40_BLOCK","BLOCK"),("V40_RU_BLOCK","RU_BLOCK")):
                path = root/"AGENTS.md"
                path.write_bytes(b"before\n"+a[old]+b"\nafter")
                self.assertEqual(a["prepare"](root)[0][2], b"before\n"+a[new]+b"\nafter")
