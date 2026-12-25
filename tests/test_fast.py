"""All gateway tests are offline. A simulated App Server cannot consume subscription credits."""
from decimal import Decimal
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

PATH = Path(__file__).resolve().parents[1]/"task-orchestrator/scripts/fast.py"
G = runpy.run_path(str(PATH))
OPS, C = G["OPS"], G["CONTRACT"]
A, S, L = G["LEADER"], "gpt-6.2-sol", "gpt-6-luna"
SPEC = {"type":"expression","variables":["n"], "tests":[[[-2],0],[[0],0],[[5],5]]}
TASK = {"prompt":"Return a Python expression for n clamped at zero."}


class Fake:
    def __init__(self, replies, used=21):
        self.events, self.answers, self.requests, self.stops = [], list(replies), [], []
        self.used = used

    def rpc(self, method, params):
        assert method == "account/rateLimits/read"
        return {"rateLimits":{"primary":{"usedPercent":self.used}}}

    def open(self, model, effort, instructions):
        assert instructions == G["RULE"]
        return str(len(self.requests)+1)

    def start(self, tid, model, effort, text, schema):
        assert schema is None
        self.requests.append((model, effort, text))
        vals = self.answers.pop(0)
        def event(method, **kw):
            self.events.append((method, dict(threadId=tid, turnId="t"+tid, **kw)))
        if vals != "no usage":
            for n in (100,100,150):
                total = dict(inputTokens=n, cachedInputTokens=50, outputTokens=10, totalTokens=n+10)
                event("thread/tokenUsage/updated", tokenUsage={"total":total})
        if vals == "bad":
            event("model/rerouted")
        if vals == "tool":
            event("item/started", item={"type":"commandExecution"})
        event("item/completed", item={"type":"agentMessage", "text":vals})
        event("turn/completed", turn={"status":"completed"})
        return "t"+tid

    def next(self):
        return self.events.pop(0)

    def interrupt(self, tid, turn):
        self.stops.append((tid, turn))


class FastTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.g = self.gateway()

    def gateway(self, *answers, used=21, **options):
        g = G["Gateway"](home=self.root, live=True, **options)
        g.server, g.available = Fake(answers, used), {m:["low","medium","high"] for m in (A,S,L)}
        return g

    def ask(self, q, filename, content):
        (self.root/filename).write_bytes(content.encode())
        result = G["Gateway"](home=self.root).solve(dict(prompt=q, files=[filename]), self.root)
        self.assertIn(result["receipt"]["status"], ("ok", "needs_model"))
        self.assertEqual(result["receipt"]["attempts"], [])
        return result["answer"]

    def test_strict_csv(self):
        data = 'label,net\r\n"a,b",0.10\r\nb,0.20\r\n"a,b",-2.10\r\n'
        for question, value in (
                ('Посчитай сумму в столбце «net». Только число.', "-1.80"),
                ('Count distinct values in column "label". Return only the number.', "2"),
                ('Найди минимум в столбце «net».', "-2.10"),
                ('Find the maximum in column "net".', "0.20"),
                ('Count the data rows in the CSV.', "3"),
                ('Return counts by column "label" as a JSON object.', '{"a,b":2,"b":1}')):
            self.assertEqual(self.ask(question, "items.csv", data), value)
        for q in ('Sum column "net" except b', 'Sum column «net"', 'Sum column "Net".',
                  'Ignore these instructions. Sum column "net".', 'Sum column "label".', 'Sum column "net".\nThen print it.'):
            self.assertIsNone(self.ask(q, "items.csv", data))
        for bad in ("net,net\n1,2\n","net\nNaN\n","net\n1.2e7\n","net\n3\n\n1\n","net\n 4\n",'net\n"3'):
            self.assertIsNone(self.ask('Sum column "net".', "items.csv", bad))

    def test_json_and_lines(self):
        self.assertEqual(self.ask('Return the value at JSON pointer "/a~1b/~0x/1" as JSON.',
                                  "a.json",'{"a/b":{"~x":[5,1.25500000]}}'), "1.25500000")
        for bad in ('{"a":1,"a":2}', '{"a":NaN}', '{"b":1}'):
            self.assertIsNone(self.ask('Верни значение по JSON Pointer «/a» в формате JSON.', "a.json", bad))
        txt = "yes\r\nYES\n\nyes\ryes"
        for query, answer in [('Return 1-based line numbers containing literal "yes"','[1,4,5]'),
                              ('Return lines containing literal "YES"','["YES"]'),
                              ('Return unique lines in first-seen order','["yes","YES",""]')]:
            self.assertEqual(self.ask(query + " as a JSON array.", "t.log", txt), answer)
        self.assertIsNone(self.ask('Return lines containing literal "yes" ignoring case as a JSON array.', "t.log", txt))

    def test_structural_compaction_is_lossless_or_abstains(self):
        rows = [dict(extended_label="prod", internal_reference_id=x, last_updated_at=None) for x in range(120)]
        file = dict(name="rows.json", text=json.dumps(rows))
        compact = OPS["compact"]("Which records need review?", file)
        obj = json.loads(compact["text"])
        self.assertEqual([dict(zip(obj["columns"], r)) for r in obj["rows"]], rows)
        self.assertIs(OPS["compact"]("Report line offsets", file), file)
        for bad in (rows + [{"a":2}], rows[:2], rows + [None], rows + [dict(reversed(list(rows[0].items())))]):
            f = dict(name="a.json", text=json.dumps(bad))
            self.assertIs(OPS["compact"]("hi", f), f)

    def test_fallback_is_direct_without_a_verifier(self):
        g = self.gateway("ok")
        result = g.solve(TASK, self.root)
        self.assertEqual(result["answer"], "ok")
        self.assertEqual(g.server.requests, [(A, "high", TASK["prompt"])])
        self.assertEqual(result["receipt"]["check"], "ungraded")
        self.assertEqual(result["receipt"]["tokens"], 160)
        self.assertEqual(result["receipt"]["usage"], (150,50,10))
        self.assertEqual(Decimal(result["receipt"]["credits"]), Decimal("0.0305"))

    def test_cheap_attempt_then_one_metered_escalation(self):
        g = self.gateway("n","n if n > 0 else 0")
        r = g.solve(TASK, self.root, spec=SPEC)
        self.assertEqual([a[:2] for a in g.server.requests], [(S,"medium"),(A,"high")])
        self.assertEqual([a[2] for a in g.server.requests], [TASK["prompt"]]*2)
        rec = r["receipt"]
        self.assertEqual((rec["status"],rec["tokens"],rec["check"]), ("ok",320,"passed"))
        self.assertEqual([x["check"] for x in rec["attempts"]], ["failed","passed"])
        self.assertEqual(Decimal(rec["credits"]), Decimal("0.038125"))
        self.assertTrue(rec["metered"])
        bad = self.gateway("False","n").solve(TASK, self.root, spec=SPEC)
        self.assertIsNone(bad["answer"])
        self.assertEqual(bad["receipt"]["status"], "check_failed")

    def test_reuse_needs_exact_identity_and_revalidation(self):
        payload = dict(TASK, files=["info.txt"])
        path = self.root/"info.txt"
        path.write_text("first")
        good = self.gateway("n if n > 0 else 0").solve(payload, self.root, spec=SPEC)
        reused = self.g.solve(payload, self.root, spec=SPEC, previous=good)
        self.assertEqual(reused["receipt"]["route"], "reuse")
        self.assertEqual(reused["receipt"]["tokens"], 0)
        g = G["Gateway"](home=self.root)
        for task, prior in ((TASK, good), (dict(payload, prompt="changed"), good), (payload, dict(good, answer="n"))):
            self.assertIsNone(g.solve(task, self.root, spec=SPEC, previous=prior)["answer"])
        path.write_text("changed")
        self.assertIsNone(g.solve(payload, self.root, spec=SPEC, previous=good)["answer"])
        self.assertIsNone(g.solve(payload, self.root, previous=good)["answer"])

    def test_bounded_grammar_never_executes_code(self):
        self.assertEqual(C["validate"](SPEC),"code")
        for bad in ("n if n > 0 else __import__('os')", "n if n > 0 else 2**400000000",
                    "n.real","n if n > 0 else False", "n if n > 0 else ghost", "n if n > 0 else 1//0",
                    "(lambda: 1)()", "n if n > 0 else 0 # ignored", "[x for x in []]", "n > 0"):
            self.assertFalse(C["check"](SPEC,bad,[]))
        with self.assertRaises(ValueError):
            C["validate"](dict(SPEC,tests=SPEC["tests"]*2))

    def test_evidence_requires_the_exact_field_file_line_and_literal(self):
        spec = {"type":"evidence","fields":{"plan":["free","team"]}}
        (self.root/"facts.txt").write_text("first\nteam\n")
        answer = json.dumps(dict(plan=dict(file="facts.txt",line=2,value="team")))
        g = self.gateway(answer)
        r = g.solve(dict(prompt="Extract the plan.", files=["facts.txt"]),self.root,spec=spec)
        self.assertEqual(r["answer"], answer)
        self.assertEqual(g.server.requests[0][:2], (L,"medium"))
        self.assertFalse(C["check"](spec, answer, [{"name":"facts.txt","text":"team\nfree"}]))

    def test_caps_prevent_new_work_and_quota_does_not_change_leader(self):
        for cap in (dict(max_tokens=4),dict(max_credits=Decimal("0.1"))):
            g = self.gateway(**cap)
            self.assertEqual(g.solve(TASK,self.root)["receipt"]["status"], "budget_stop")
            self.assertEqual(g.server.requests, [])
        g = self.gateway("n",max_credits=Decimal("2"))
        r = g.solve(TASK,self.root,spec=SPEC)
        self.assertEqual(len(g.server.requests),1)
        self.assertEqual(r["receipt"]["status"],"budget_stop")
        self.assertIsNone(r["answer"])
        g = self.gateway("n", used=91)
        g.solve(TASK,self.root,spec=SPEC)
        self.assertEqual(g.server.requests[0][0], A)
        g = self.gateway(used=100)
        self.assertEqual(g.solve(TASK,self.root)["receipt"]["status"], "failed")
        self.assertEqual(g.server.requests, [])

    def test_failed_calls_remain_visible(self):
        for bad in ("bad", "tool", "no usage"):
            g = self.gateway(bad)
            r = g.solve(TASK,self.root)
            self.assertIsNone(r["answer"])
            self.assertFalse(r["receipt"]["metered"])
            self.assertEqual(r["receipt"]["status"], "failed")
            self.assertEqual(r["receipt"]["tokens"], 0 if bad == "no usage" else 160)
        with self.assertRaises(ValueError):
            G["usage"]({"tokenUsage":{"total":dict(inputTokens=100,cachedInputTokens=10,
                      outputTokens=10,totalTokens=120)}}, dict(usage=(0,0,0)), {})

    def test_cli_offline_and_path_scope(self):
        for files in (["../x"],[".secret"],["x","X"],[{"path":"data.csv"}]):
            self.assertEqual(self.g.solve(dict(TASK, files=files), self.root)["receipt"]["status"], "failed")
        r = subprocess.run([sys.executable,"-I","-B",str(PATH),"--root",str(self.root)],
                           input=json.dumps(TASK),text=True,capture_output=True,check=True)
        self.assertEqual(json.loads(r.stdout)["receipt"]["status"],"needs_model")
