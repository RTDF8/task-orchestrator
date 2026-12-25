"""Route and supervise an isolated team over the signed-in Codex App Server."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import sys
import time
from decimal import Decimal as D

HERE = Path(__file__).resolve().parent
APP = runpy.run_path(str(HERE/"orchestrate.py"))
SESSION = APP["module"]("session")
ROUTE = APP["ROUTE"]
POLICY = APP["POLICY"]
ZERO = (0, 0, 0)
SAFE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")
COORD = "coordinator"
BOUNDS = 256 * 1024


def add(a, b):
    return tuple(x+y for x,y in zip(a,b))


def tokens(row):
    return row[0]+row[2]


def usage(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("Provide input, cached subset and output.")
    row = ROUTE["checked"](tuple(value))
    if max(row)>10**10:
        raise ValueError("Token estimate outside supported range.")
    return row


def amount(value):
    if type(value) not in (int,float,D) or not D(str(value)).is_finite() or not 0 < value <= 10**8:
        raise ValueError("Expected a finite positive credit limit.")
    return D(str(value))


def source(root, item):
    if isinstance(item, str):
        item = {"path":item}
    if not isinstance(item,dict) or set(item) - {"path","first","last"}:
        raise ValueError("Invalid input reference.")
    name = item["path"]
    if not isinstance(name,str) or not name or len(name)>240 or "\\" in name or ":" in name:
        raise ValueError("Use relative paths.")
    parts = name.split("/")
    if any(not x or x.startswith(".") or x.endswith((" ",".")) for x in parts):
        raise ValueError("Use visible ordinary files.")
    path = root.joinpath(*parts)
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>BOUNDS:
        raise ValueError("Expected a small unlinked file inside the task directory.")
    with path.open("rb") as f:
        data = f.read(BOUNDS+1)
    if len(data)>BOUNDS or b"\0" in data:
        raise ValueError("Oversized or binary file.")
    lines = data.decode("utf-8-sig").splitlines(keepends=True)
    lo, hi = item.get("first",1), item.get("last",len(lines))
    if type(lo) is not int or type(hi) is not int or not 1<=lo<=hi<=len(lines):
        raise ValueError("Invalid 1-based inclusive line range.")
    return {"name":name, "first":lo, "text":"".join(lines[lo-1:hi])}


def prompt(job, handoffs):
    value = {"role":job["role"], "assignment":job["brief"], "output":job["output"],
             "sources":job["sources"], "handoffs":handoffs if job["role"]==COORD else []}
    return json.dumps(value,ensure_ascii=False,separators=(",",":"))


def prepare(request, root):
    root = root.resolve(strict=True)
    if not root.is_dir() or not isinstance(request,dict):
        raise ValueError("Missing task directory or request.")
    if set(request)-{"leader","direct","host","budget","workers",COORD,"models","windows","risk","size"}:
        raise ValueError("Unknown request fields.")
    budget = request["budget"]
    if not isinstance(budget,dict) or set(budget)!={"tokens","credits"}:
        raise ValueError("Supply both budget limits.")
    if type(budget.get("tokens")) is not int or not 0 < budget["tokens"] <= 10**10:
        raise ValueError("Require positive token cap.")
    amount(budget["credits"])
    direct, host = usage(request["direct"]), usage(request["host"])
    if not tokens(direct) or not tokens(host):
        raise ValueError("Reserve host setup, instructions, checks and final answer.")
    workers = request["workers"]
    if not isinstance(workers,list) or not 1 <= len(workers) <= 6:
        raise ValueError("Specify one to six workers.")
    jobs = []
    used = {"receipt.json"}
    for index, row in enumerate([*workers,request[COORD]]):
        if not isinstance(row,dict) or set(row)-{"output","task","brief","files","estimate","optional","eligible"}:
            raise ValueError("Invalid job.")
        name = row["output"]
        if (not isinstance(name,str) or not SAFE.fullmatch(name) or name.endswith(".")
                or name.lower() in used or name.lower()=="agents.md"
                or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?",name)):
            raise ValueError("Choose distinct plain output names.")
        used.add(name.lower())
        role = COORD if index==len(workers) else "worker"
        if row["task"] not in POLICY["task_floors"] or not isinstance(row["brief"],str) or not 1<=len(row["brief"])<=3000:
            raise ValueError("Invalid task or brief.")
        files = row.get("files",[])
        optional = row.get("optional",False)
        if type(optional) is not bool or optional and role==COORD or not isinstance(files,list) or len(files)>16:
            raise ValueError("Invalid dependencies.")
        if "eligible" in row and (not isinstance(row["eligible"],list)
                                  or not all(isinstance(m,str) for m in row["eligible"])):
            raise ValueError("Invalid model restriction.")
        job = dict(row, role=role, optional=optional, estimate=usage(row["estimate"]),
                   sources=[source(root,f) for f in files])
        if not tokens(job["estimate"]) or len(prompt(job,[]).encode())>BOUNDS:
            raise ValueError("Invalid estimate or oversized prompt.")
        jobs.append(job)
    if not any(not j["optional"] for j in jobs[:-1]):
        raise ValueError("Require a substantive worker.")
    return jobs


def choose(job, available, mode, risk, rates, home=None, size="large"):
    options = []
    for model, levels in available.items():
        family = POLICY["families"].get(model)
        if model not in rates or model not in job.get("eligible",available):
            continue
        if job["role"]==COORD and family!="sol":
            continue
        effort = APP["pick_task_effort"](job["task"],model,levels,mode,risk)
        if not effort:
            continue
        estimate = job["estimate"]
        if home is not None:
            try:
                info = APP["module"]("stats")["profile"](home,job["task"],size,model,effort)
            except (OSError,ValueError,RuntimeError):
                continue
            if (info and info["verified"]>=POLICY["history"]["min_verified"]
                    and info["success_rate"]<POLICY["history"]["success_floor"]):
                continue
        price = ROUTE["credits"](estimate,rates[model])
        options.append((price,model,effort))
    if not options:
        return None
    # The catalog order breaks rate ties. Age is never a price signal.
    price,model,effort = min(options,key=lambda x:x[0])
    return dict(job, model=model, effort=effort, price=price)


def plan(req, jobs, rates, mode, *, force=False, available=None, home=None):
    leader, risk, size = req["leader"],req.get("risk","normal"),req.get("size","large")
    if risk not in ("normal","elevated") or size not in ("small","medium","large") or leader not in rates:
        return {"action":"direct","reason":"risk_or_unknown_leader"}, []
    models = APP["catalog"](req["models"])
    if available is not None:
        live = APP["catalog"](available)
        models = {k:[v for v in levels if v in live.get(k,[])] for k,levels in models.items()}
    picks, skipped = [], []
    for j in jobs:
        candidate = choose(j,models,mode,risk,rates,home,size)
        if j["optional"] and (not candidate or mode=="critical" or risk!="normal"):
            skipped.append(j["output"])
            continue
        if not candidate:
            return {"action":"direct","reason":"no_qualified_worker"}, []
        picks.append(candidate)
    direct, host = usage(req["direct"]),usage(req["host"])
    base = ROUTE["credits"](direct,rates[leader])
    keep = D(1)-D(str(POLICY["modes"][mode]["minimum_gain"]))
    limit = req["budget"]
    host_price = ROUTE["credits"](host,rates[leader])
    def forecast(rows):
        return (tokens(host)+sum(tokens(j["estimate"]) for j in rows),
                host_price+sum(j["price"] for j in rows))
    def fits(n,c):
        return n<=limit["tokens"] and c<=amount(limit["credits"])
    def saves(n,c):
        return n<=tokens(direct)*keep and c<=base*keep
    chosen = [p for p in picks if not p["optional"]]
    for j in picks:
        if j["optional"]:
            n,c = forecast([*chosen,j])
            if fits(n,c) and (force or saves(n,c)):
                chosen.insert(-1,j)
            else:
                skipped.append(j["output"])
    n,c = forecast(chosen)
    allowed = fits(n,c) and (saves(n,c) or force)
    reason = ("budget" if not fits(n,c) else "both_margins" if saves(n,c)
              else "explicit_team" if force else "insufficient_savings")
    # User limits may be looser than the break-even boundary. Enforce both at runtime.
    ceiling = dict(tokens=int(tokens(direct)*keep), credits=str(base*keep)) if not force else None
    summary = dict(savings_ceiling=ceiling, action="team" if allowed else "direct",reason=reason,mode=mode,
        auto_recommends_team=fits(n,c) and saves(n,c), skipped=skipped, direct_tokens=tokens(direct),
        direct_credits=str(base), host_reserve=tokens(host),host_credits=str(host_price),
        projected_tokens=n,projected_credits=str(c),budget=limit,
        jobs=[{k:j[k] for k in ("output","role","task","model","effort","optional","estimate")}
              for j in chosen])
    return summary, chosen if allowed else []

class Supervisor:
    """One event loop for all workers. Count cumulative usage once per isolated thread."""
    def __init__(self, server, jobs, summary, rates, host_probe=None):
        self.server, self.rates, self.jobs = server, rates, jobs
        self.summary = summary
        self.host_probe = host_probe
        self.running, self.turns, self.outputs, self.handoffs = {},{}, {}, []
        self.rows = {j["output"]:dict(status="queued",usage=ZERO,credits="0",observed=False)
                     for j in jobs}
        self.started = time.monotonic()

    def fits(self, include_optional=False):
        n = self.summary["host_reserve"]
        c = D(self.summary["host_credits"])
        for j in self.jobs:
            row = self.rows[j["output"]]
            actual,price = tokens(row["usage"]),D(row["credits"])
            if row["status"] in ("running","queued") and (not j["optional"] or include_optional):
                actual = max(actual,tokens(j["estimate"]))
                price = max(price,j["price"])
            n += actual
            c += price
        limit = self.summary["budget"]
        edge = self.summary.get("savings_ceiling")
        return (n <= limit["tokens"] and c <= amount(limit["credits"]) and
                (not edge or (n <= edge["tokens"] and c <= D(edge["credits"]))))

    def refresh_host(self):
        if self.host_probe:
            n, c = self.host_probe()
            self.summary["host_reserve"] = max(n, self.summary["host_reserve"])
            self.summary["host_credits"] = str(max(c, D(self.summary["host_credits"])))

    def start(self, job):
        name = job["output"]
        row = self.rows[name]
        tid = self.server.open(job["model"],job["effort"])
        if tid in self.turns:
            raise RuntimeError("Thread isolation failed.")
        row.update(status="running",started=round(time.monotonic()-self.started,3))
        self.running[tid] = job
        self.turns[tid] = self.server.start(tid,job["model"],job["effort"],prompt(job,self.handoffs))

    def stop_optional(self):
        for j in self.jobs:
            row = self.rows[j["output"]]
            if j["optional"] and row["status"]=="queued":
                row["status"]="skipped_budget"
        for tid,j in list(self.running.items()):
            row = self.rows[j["output"]]
            if j["optional"] and row["status"]=="running":
                row["status"]="stopping"
                self.server.interrupt(tid,self.turns[tid])

    def event(self, method, p):
        tid = p.get("threadId")
        if tid not in self.running:
            return
        job = self.running[tid]
        name = job["output"]
        row = self.rows[name]
        turn = p.get("turnId") or (p.get("turn") or {}).get("id")
        if turn and turn!=self.turns[tid]:
            raise RuntimeError("Unattributed turn.")
        if method=="thread/tokenUsage/updated":
            data = p["tokenUsage"]["total"]
            value = usage([data[k] for k in ("inputTokens","cachedInputTokens","outputTokens")])
            if (any(x<y for x,y in zip(value,row["usage"])) or
                    tokens(value)!=data["totalTokens"]):
                raise ValueError("Ambiguous usage.")
            row.update(usage=value, observed=tokens(value)>0,
                       credits=str(ROUTE["credits"](value,self.rates[job["model"]])))
            if not self.fits(True):
                self.stop_optional()
        elif method=="model/rerouted":
            row["observed"]=False
            raise RuntimeError("Unexpected model change.")
        elif method in ("item/started","item/completed"):
            item = p["item"]
            if item["type"] not in ("agentMessage","reasoning","userMessage","plan"):
                raise RuntimeError("Unexpected tool or external action.")
            if method=="item/completed" and item["type"]=="agentMessage" and item.get("phase")!="commentary":
                self.outputs[name] = item["text"]
        elif method=="turn/completed":
            del self.running[tid]
            row["seconds"] = round(time.monotonic()-self.started-row["started"],3)
            if not row["observed"]:
                row["status"]="unmetered"
                raise RuntimeError("No complete usage record.")
            if row["status"]=="stopping":
                row["status"]="stopped_budget"
                self.outputs.pop(name,None)
                return
            if p["turn"]["status"]!="completed":
                row["status"]="failed"
                raise RuntimeError("Turn did not complete.")
            value = json.loads(self.outputs.pop(name,""))
            if not isinstance(value,dict) or set(value)!={"artifact","handoff"}:
                raise ValueError("Malformed result envelope.")
            body,note = value["artifact"],value["handoff"]
            if (not isinstance(note,str) or not isinstance(body,str) or not body.strip()
                    or "\0" in body or len(body.encode())>BOUNDS):
                raise ValueError("Invalid text result.")
            self.outputs[name] = body
            self.handoffs.append({"file":name,"note":note[:360]})
            row["status"]="completed"

    def run(self):
        try:
            self.refresh_host()
            if not self.fits(True):
                return "budget_stop"
            for j in sorted(self.jobs[:-1], key=lambda j:j["optional"]):
                self.start(j)
            while self.running:
                self.event(*self.server.next())
            self.refresh_host()
            if not self.fits():
                return "budget_stop"
            self.start(self.jobs[-1])
            while self.running:
                self.event(*self.server.next())
            self.refresh_host()
            return "completed" if self.fits() else "completed_over_budget"
        finally:
            for tid,job in list(self.running.items()):
                if tid in self.turns:
                    try:
                        self.server.interrupt(tid,self.turns[tid])
                    except (OSError,ValueError,RuntimeError,KeyError):
                        pass
                self.rows[job["output"]]["status"]="incomplete"

    def receipt(self):
        rows = list(self.rows.values())
        spent = ZERO
        for r in rows:
            spent=add(spent,r["usage"])
        return dict(results=self.rows,team_tokens=tokens(spent),team_usage=spent,
                    team_credits=str(sum(D(r["credits"]) for r in rows)),
                    metering_complete=all(r["status"] in ("queued","skipped_budget") or
                       r["observed"] and r["status"] not in ("incomplete","running","unmetered","stopping")
                       for r in rows))


def cli():
    p = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,help="New directory for outputs and aggregate receipt.")
    p.add_argument("--execute",action="store_true",help="Run real Codex turns using the signed-in subscription.")
    p.add_argument("--host-live", action="store_true", help="Count the active host and reserve only its remaining work.")
    p.add_argument("--force-team",action="store_true",help="Explicit user request for a team despite lower savings.")
    p.add_argument("--bundled",action="store_true",help="Use bundled dated prices instead of refreshing.")
    p.add_argument("--timeout",type=int,default=240)
    args = p.parse_args()
    if not 10<=args.timeout<=1800 or args.execute and not args.out:
        p.error("Use a bounded timeout (10–1800s) and provide --out for live runs.")
    raw = sys.stdin.buffer.read(BOUNDS+1)
    if len(raw)>BOUNDS:
        raise ValueError("Oversized team manifest.")
    req = json.loads(raw.decode("utf-8-sig"))
    jobs = prepare(req,args.root)
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
    prefs = APP["CONFIG"]["load"](home)
    state = APP["strategy"](prefs["mode"],req.get("windows",[]))
    rates, stamp = ROUTE["rate_card"](args.bundled or not args.execute,False)
    probe = None
    if args.execute and os.environ.get("CODEX_THREAD_ID") and not args.host_live:
        p.error("Inside Codex use --host-live and reserve remaining host work.")
    if args.host_live:
        host = APP["module"]("host")
        initial = host["current"](home)
        source_request = req
        req = host["remaining"](source_request, initial)

        def probe():
            sample = host["current"](home)
            if sample["host_key"] != initial["host_key"]:
                raise RuntimeError("Host turn changed.")
            row = usage(host["remaining"](source_request, sample)["host"])
            return tokens(row), ROUTE["credits"](row, rates[req["leader"]])

    opts = dict(force=args.force_team,home=home if prefs["statistics"] else None)
    summary, selected = plan(req,jobs,rates,state["mode"],**opts)
    if not args.execute or not selected:
        print(json.dumps(dict(summary,rates=stamp,executed=False),separators=(",",":")))
        return 0
    if not args.bundled and HERE.parent == home/"skills"/"task-orchestrator":
        try:
            update = APP["module"]("update")["check"](home,prefs["updates"])
        except Exception:
            update = {"status":"error"}
        if update.get("status")=="updated":
            print(json.dumps({"executed":False,"update":"updated","next":"Reload the installed skill."}))
            return 0
    out = args.out.absolute()
    if out.resolve()!=out or not out.parent.is_dir():
        raise ValueError("Use a new unlinked directory under an existing path.")
    out.mkdir(mode=0o700,exist_ok=False)
    started = time.monotonic()
    run = None
    status = "setup_failed"
    error = None
    try:
        with SESSION["connect"](args.timeout) as server:
            available = server.initialize()
            summary, selected = plan(req,jobs,rates,state["mode"],available=available,**opts)
            if selected:
                if probe:
                    summary.update(host_key=initial["host_key"], host_model=initial["model"],
                                   host_at_start=initial["usage"], remaining_reserve=source_request["host"])
                run = Supervisor(server,selected,summary,rates,probe)
                status = run.run()
            else:
                status = "direct"
        if status.startswith("completed"):
            for name,body in run.outputs.items():
                with (out/name).open("x", encoding="utf-8",newline="\n") as f:
                    f.write(body)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,ArithmeticError,RecursionError) as exc:
        status = "failed"
        error = type(exc).__name__
        if type(exc) in (RuntimeError,TimeoutError) and str(exc).isascii():
            error = str(exc)[:96]
    finally:
        receipt = dict(summary,rates=stamp,status=status,elapsed=round(time.monotonic()-started,3),
                       error=error,scope="App Server team only. Add actual host usage separately.")
        if run:
            receipt.update(run.receipt())
            if probe:
                receipt["priced_models"] = {m: list(map(str, rates[m])) for m in
                                             {initial["model"], *(j["model"] for j in selected)}}
        with (out/"receipt.json").open("x",encoding="utf-8") as f:
            json.dump(receipt,f,indent=2)
    print(json.dumps({k:v for k,v in receipt.items() if k in
          ("action","reason","status","elapsed","team_tokens","team_credits","metering_complete","error")}))
    return 0 if status in ("completed","direct") else 2


if __name__=="__main__":
    try:
        sys.exit(cli())
    except (OSError,ValueError,KeyError,TypeError,ArithmeticError,RecursionError) as exc:
        sys.exit("No usable team result. Check manifest, paths, models and prices. " + type(exc).__name__)
