"""Deterministic App Server event replay. No account, model request or network."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest

R = Path(__file__).resolve().parents[1]
T = runpy.run_path(str(R/"task-orchestrator/scripts/team.py"))
P = T["ROUTE"]["rate_card"](True,False)[0]
ASTRA, SOL, LUNA = "gpt-6.3-astra","gpt-6.2-sol","gpt-6-luna"


class Server:
    def __init__(self):
        self.opened, self.sent, self.stopped, self.events = [],[],[],[]

    def open(self, model, effort):
        self.opened.append((model,effort))
        return str(len(self.opened))

    def start(self, tid, model, effort, prompt):
        self.sent.append(json.loads(prompt))
        return "turn"+tid

    def interrupt(self, tid, turn):
        self.stopped.append((tid,turn))

    def next(self):
        return self.events.pop(0)

    def usage(self, tid, i=5000, c=0, o=100):
        self.events.append(("thread/tokenUsage/updated",dict(threadId=tid,turnId="turn"+tid,
              tokenUsage={"total":dict(inputTokens=i,cachedInputTokens=c,outputTokens=o,totalTokens=i+o)})))

    def finish(self, tid, status="completed", reply=None):
        value = json.dumps(dict(artifact="private payload "+tid,handoff="public interface "+tid))
        self.events.append(("item/completed",dict(threadId=tid,turnId="turn"+tid,
            item=dict(type="agentMessage",text=value if reply is None else reply))))
        self.events.append(("turn/completed",dict(threadId=tid,turn=dict(id="turn"+tid,status=status))))


class TeamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        (self.root/"data.txt").write_text("private other line\nselected evidence\nother\n")
        jobs=[dict(output=f"{task}.txt",task=task,brief="Summarize",estimate=[5000,0,100])
              for task in ("extract","code","planning")]
        jobs[0]["files"]=[dict(path="data.txt",first=2,last=2)]
        self.req=dict(leader=ASTRA,models=[dict(id=m,efforts=["low","medium","high"])
                      for m in (ASTRA,SOL,LUNA)],direct=[120000,1000,4000],
                      host=[4000,0,200],budget=dict(tokens=20000,credits=4),
                      workers=jobs[:2],coordinator=jobs[2])
        self.s = Server()

    def plan(self,mode="balanced",**kw):
        return T["plan"](self.req,T["prepare"](self.req,self.root),P,mode,**kw)

    def runner(self):
        info,jobs=self.plan()
        self.assertEqual(info["action"],"team")
        return T["Supervisor"](self.s,jobs,info,P)

    def test_isolated_concurrent_jobs_and_compact_merge(self):
        self.s.usage("2",1000,250)
        self.s.usage("2",1000,250)
        self.s.usage("2",4000,2500)
        self.s.finish("2")
        self.s.usage("1")
        self.s.finish("1")
        self.s.usage("3")
        self.s.finish("3")
        runner=self.runner()
        self.assertEqual(runner.run(),"completed")
        self.assertEqual(runner.receipt()["team_usage"],(14000,2500,300))
        self.assertEqual(self.s.opened,[(LUNA,"medium"),(SOL,"medium"),(SOL,"medium")])
        self.assertIn("selected evidence",str(self.s.sent[0]))
        self.assertNotIn("private other line",str(self.s.sent))
        self.assertNotIn("selected evidence",str(self.s.sent[1:]))
        self.assertNotIn("private payload",str(self.s.sent))
        self.assertEqual(len(self.s.sent[2]["handoffs"]),2)
        self.assertNotIn("payload",str(runner.receipt()))
        self.assertEqual(len(runner.outputs),3)

    def test_live_limit_stops_only_optional(self):
        self.req["workers"][1]["optional"]=True
        self.s.usage("2",500,0)
        self.s.usage("1",9000)
        self.s.finish("2","interrupted")
        self.s.finish("1")
        self.s.usage("3")
        self.s.finish("3")
        runner=self.runner()
        self.assertEqual(runner.run(),"completed")
        self.assertEqual(self.s.stopped,[("2","turn2")])
        self.assertEqual(runner.receipt()["team_tokens"],14800)
        self.assertNotIn("code.txt",runner.outputs)
        self.assertEqual(runner.rows["code.txt"]["status"],"stopped_budget")

    def test_credit_limit_holds_next_launch_even_with_token_room(self):
        self.req["budget"]=dict(tokens=200000,credits=2)
        self.s.usage("1")
        self.s.finish("1")
        self.s.usage("2",30000)
        self.s.finish("2")
        runner=self.runner()
        self.assertEqual(runner.run(),"budget_stop")
        self.assertEqual(len(self.s.sent),2)

    def test_requested_team_respects_cap_and_model_compatibility(self):
        self.req["direct"]=[15000,0,1000]
        self.assertEqual(self.plan()[0]["reason"],"insufficient_savings")
        self.assertEqual(self.plan(force=True)[0]["reason"],"explicit_team")
        self.req["budget"]["tokens"]=15000
        self.assertEqual(self.plan(force=True)[0]["reason"],"budget")
        self.assertEqual(self.plan(force=True,available=[])[1],[])
        self.req["risk"]="high"
        self.assertEqual(self.plan(force=True)[1],[])

    def test_cached_direct_and_critical_opt_out(self):
        self.req["direct"]=[100000,100000,0]
        self.assertEqual(self.plan()[1],[])
        self.req["workers"][1]["optional"]=True
        info,selected=self.plan("critical",force=True)
        self.assertEqual(info["skipped"],["code.txt"])
        self.assertEqual(selected[0]["effort"],"low")
        self.assertEqual(selected[-1]["effort"],"medium")

    def test_sandboxed_input_and_output_paths(self):
        for name in ("../a",".env","dir/../data.txt","X:/outside","data.txt:stream","./data.txt","/etc/passwd"):
            with self.assertRaises((ValueError,OSError)):
                T["source"](self.root,name)
        for out in ("extract.txt","EXTRACT.TXT","../x","AUX.txt","receipt.json","AGENTS.md"):
            self.req["coordinator"]["output"]=out
            with self.assertRaises(ValueError):
                self.plan()

    def test_no_completion_without_usage_or_valid_envelope(self):
        self.s.finish("1")
        runner=self.runner()
        with self.assertRaises(RuntimeError):
            runner.run()
        self.assertFalse(runner.receipt()["metering_complete"])
        self.s=Server()
        self.s.usage("1")
        self.s.finish("1",reply="malformed")
        with self.assertRaises(ValueError):
            self.runner().run()

    def test_reject_accounting_ambiguity_and_tool_calls(self):
        for event in (("model/rerouted",dict(threadId="1")),
                      ("item/started",dict(threadId="1",item={"type":"commandExecution"})),
                      ("turn/completed",dict(threadId="1",turn={"id":"unknown"}))):
            self.s=Server()
            self.s.events.append(event)
            with self.assertRaises(RuntimeError):
                self.runner().run()
        self.s=Server()
        self.s.usage("1",999)
        self.s.usage("1",100)
        with self.assertRaises(ValueError):
            self.runner().run()

    def test_final_turn_can_overshoot_and_is_reported(self):
        for t in ("1","2","3"):
            self.s.usage(t,7000 if t=="3" else 5000)
            self.s.finish(t)
        runner=self.runner()
        self.assertEqual(runner.run(),"completed_over_budget")
        self.assertEqual(runner.receipt()["team_tokens"],17300)

    def test_no_thread_with_other_provider_or_writable_sandbox(self):
        fake = type("Fake",(),{"directory":"temp"})
        for key,bad in (("model",LUNA),("modelProvider","other"),("reasoningEffort","high"),
                        ("sandbox",{"type":"workspaceWrite"}),("approvalPolicy","on-request")):
            reply=dict(model=SOL,modelProvider="openai",reasoningEffort="medium",approvalPolicy="never",
                       sandbox=dict(type="readOnly",networkAccess=False),thread=dict(id="x"))
            reply[key]=bad
            fake.rpc=lambda self,*a:reply
            with self.assertRaises(RuntimeError):
                T["SESSION"]["Session"].open(fake(),SOL,"medium")
