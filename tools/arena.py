"""Frozen, paired text-gateway evaluation. Live Codex use requires a separate --execute command."""
import argparse
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import platform
import random
import runpy
import secrets
import subprocess
import tempfile
import time

TOOLS = Path(__file__).resolve().parent
SKILL = TOOLS.parent/"task-orchestrator"
G = runpy.run_path(str(SKILL/"scripts/fast.py"))
LOCAL = runpy.run_path(str(TOOLS/"workloads.py"))
INDEPENDENT = runpy.run_path(str(TOOLS/"blind/build.py"))
JUDGE = runpy.run_path(str(TOOLS/"blind/judge.py"))
PRICES, STAMP = G["PRICE"]["rate_card"](True, False)
MINIMUM = D("0.20")


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")


def read(path):
    if path.resolve() != path or path.stat().st_size > 4*1024*1024:
        raise ValueError("Invalid trial file.")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=G["OPS"]["unique"])


def digest(paths, root):
    h = hashlib.sha256()
    for path in sorted(paths, key=lambda p:p.relative_to(root).as_posix()):
        if path.resolve() != path or not path.is_file():
            raise ValueError("Expected unlinked regular files.")
        name = path.relative_to(root).as_posix().encode()
        h.update(name + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def code():
    files = [TOOLS/p for p in ("arena.py","workloads.py","blind/build.py","blind/judge.py")]
    files += [f for f in SKILL.rglob("*") if f.is_file() and f.suffix in (".json",".py")]
    files += [SKILL/"VERSION", SKILL/"SKILL.md"]
    return digest(files, TOOLS.parent)


def schedule(seeds, order, groups):
    slugs = sorted(groups)
    rng = random.Random(order)
    rng.shuffle(slugs)
    first = {slug: "AB" if i%2 == 0 else "BA" for i,slug in enumerate(slugs)}
    rows = []
    for block,seed in enumerate(seeds):
        sequence = sorted(groups)
        random.Random(seed ^ order).shuffle(sequence)
        for slug in sequence:
            arms = first[slug][::-1] if block else first[slug]
            for arm in arms:
                rows.append(dict(block=block, slug=slug, group=groups[slug], arm=arm))
    return rows


def generate(folder, seeds, order):
    if (len(seeds) != 2 or len(set(seeds)) != 2
            or not all(type(k) is int and 0 <= k < 2**53 for k in [*seeds,order])):
        raise ValueError("Two distinct seeds and a randomized order are required.")
    groups, cases = {}, {}
    for block,seed in enumerate(seeds):
        base = folder/str(block)
        base.mkdir(parents=True, exist_ok=False)
        INDEPENDENT["build"](base,seed)
        LOCAL["build"](base,seed)
        for path in sorted(base.iterdir()):
            slug = path.name
            data = read(path/"request.json")
            if set(data) != {"prompt","files"}:
                raise ValueError("Invalid fixture.")
            G["request"](data,path)
            if set(data["files"]) | {"request.json"} != {p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()}:
                raise ValueError("Unexpected case material.")
            groups[slug] = "mechanical" if slug in LOCAL["NAMES"] else "independent"
            cases[f"{block}/{slug}"] = digest([p for p in path.rglob("*") if p.is_file()],path)
    if len(groups) != 10 or len(cases) != 20 or list(groups.values()).count("mechanical") != 4:
        raise ValueError("Incomplete task strata.")
    return dict(code=code(), seeds=seeds, order=order, cases=cases, schedule=schedule(seeds, order, groups),
                version=G["APP"]["VERSION"], rates=STAMP, leader=G["LEADER"], effort="high",
                threshold=str(MINIMUM), policy="all B pass, both savings floors for each block and matched passes")


def prepare(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    plan = generate(root/"cases", [secrets.randbits(52), secrets.randbits(52)], secrets.randbits(52))
    write(root/"plan.json",plan)
    return plan


def validate(root):
    plan = read(root/"plan.json")
    with tempfile.TemporaryDirectory() as d:
        expected = generate(Path(d).resolve(),plan["seeds"],plan["order"])
    if plan != expected:
        raise ValueError("Trial code, plan or generated material changed.")
    for key,sha in plan["cases"].items():
        path = root/"cases"/key
        if digest([p for p in path.rglob("*") if p.is_file()],path) != sha:
            raise ValueError("A frozen input changed.")
    return plan


def execute(root):
    plan = validate(root)
    out = root/"answers"
    out.mkdir(mode=0o700, exist_ok=False)
    exe = G["SESSION"]["BRIDGE"]["_codex_executable"]()
    if not exe:
        raise RuntimeError("Codex CLI required.")
    cli = subprocess.run([exe,"--version"],text=True,capture_output=True,timeout=30,check=True)
    identity = dict(cli=cli.stdout.strip(), os=platform.system(), python=platform.python_version(), code=plan["code"])
    write(out/"environment.json", identity)
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory() as blank, G["Gateway"](home=Path(blank).resolve(),live=True,seconds=5400) as gateway:
        gateway.connect()
        write(out/"setup.json", dict(seconds=time.monotonic()-t0, models=gateway.available, mode=gateway.state["mode"]))
        for index,row in enumerate(plan["schedule"]):
            case = root/"cases"/str(row["block"])/row["slug"]
            data = read(case/"request.json")
            result = gateway.solve(data, case, direct=row["arm"]=="A")
            rec = result["receipt"]
            write(out/f"{index:02}.json", dict(**row, **result))
            print(index+1, row["block"]+1, row["arm"], rec["status"], rec["route"],
                  rec["tokens"], rec["credits"], rec["seconds"], flush=True)
            if rec["status"] != "ok" or not rec["metered"]:
                raise RuntimeError("Incomplete run. Attempt retained. No automatic retry.")
        end = time.monotonic()
    write(out/"elapsed.json",dict(wall=time.monotonic()-t0, shutdown=time.monotonic()-end))


def verify(row, data, case):
    rec = row["receipt"]
    if (rec["status"] != "ok" or rec["metered"] is not True or rec["rates"] != STAMP
            or rec["version"] != G["APP"]["VERSION"] or not isinstance(row["answer"],str)
            or not row["answer"].strip() or not 0 <= rec["seconds"] <= 5400):
        raise ValueError("Incomplete response.")
    rows = rec["attempts"]
    if not isinstance(rows,list):
        raise ValueError("Unknown attempts.")
    if not rows:
        if row["arm"] != "B":
            raise ValueError("Missing baseline.")
        q, src = G["request"](data, case)
        if G["OPS"]["local"](q,src) != (rec["route"],row["answer"]):
            raise ValueError("Unverified free answer.")
    elif rec["route"] != "direct" or row["arm"] == "A" and rec.get("packed") != 0:
        raise ValueError("Unexpected route or control compression.")
    for r in rows:
        value = G["TEAM"]["usage"](r["usage"])
        if (r["model"] != G["LEADER"] or r["effort"] != "high" or not r["complete"]
                or not value[0] or not value[2] or D(r["credits"]) != G["PRICE"]["credits"](value, PRICES[r["model"]])):
            raise ValueError("Unknown price, meter or unauthorized model.")
    actual = G["totals"](rows)
    if (tuple(rec["usage"]) != actual["usage"] or rec["tokens"] != actual["tokens"]
            or D(rec["credits"]) != D(actual["credits"]) or not actual["metered"]):
        raise ValueError("Receipt does not reconcile.")


def pairs(root, plan):
    out = root/"answers"
    expected = {"elapsed.json","setup.json","environment.json"} | {f"{i:02}.json" for i in range(len(plan["schedule"]))}
    if expected != {p.name for p in out.iterdir()} or read(out/"environment.json")["code"] != plan["code"]:
        raise ValueError("Incomplete or unexpected trial files.")
    setup = read(out/"setup.json")["seconds"] + read(out/"elapsed.json")["shutdown"]
    rows = []
    for i, entry in enumerate(plan["schedule"]):
        row = read(out/f"{i:02}.json")
        if any(row[k]!=v for k,v in entry.items()):
            raise ValueError("Invalid pairing or order.")
        case = root/"cases"/str(row["block"])/row["slug"]
        verify(row,read(case/"request.json"),case)
        grade = LOCAL["grade"] if row["group"]=="mechanical" else JUDGE["grade"]
        passed = grade(case,row["answer"])
        r = row["receipt"]
        rows.append(dict(**entry, valid=passed is True, tokens=r["tokens"], credits=r["credits"],
                         usage=r["usage"], calls=len(r["attempts"]), seconds=r["seconds"],
                         route=r["route"], packed=r.get("packed",0)))
    calls = sum(r["calls"] for r in rows)
    matches = []
    for i in range(0,len(rows),2):
        x,y = rows[i:i+2]
        single = dict(block=x["block"], slug=x["slug"], group=x["group"], order=x["arm"]+y["arm"])
        for r in (x,y):
            r["seconds"] += r["calls"]*setup/calls
            single[r["arm"]] = {k:v for k,v in r.items() if k not in ("block","slug","arm","group")}
        single["identity"] = plan["cases"][str(x["block"])+"/"+x["slug"]]
        matches.append(single)
    return matches


def stats(matches):
    summary = {"pairs":len(matches)}
    for arm in ("A","B"):
        rows = [m[arm] for m in matches]
        used = G["PRICE"]["totals"](row["usage"] for row in rows)
        summary[arm] = dict(passed=sum(r["valid"] for r in rows), calls=sum(r["calls"] for r in rows),
            tokens=sum(r["tokens"] for r in rows), credits=str(sum((D(r["credits"]) for r in rows), D(0))),
            seconds=round(sum(r["seconds"] for r in rows),4), input=used[0], cached=used[1], output=used[2],
            cold_credits=str(G["PRICE"]["credits"](used,PRICES[G["LEADER"]],used[1])))
    summary["eligible"] = bool(matches) and summary["B"]["passed"] == len(matches)
    for field in ("tokens","credits","seconds","cold_credits"):
        a,b = (D(str(summary[arm][field])) for arm in ("A","B"))
        summary[field+"_saved_pct"] = round(float((1-b/a)*100),3) if a > 0 else None
        if field in ("tokens","credits") and (a<=0 or b>(1-MINIMUM)*a):
            summary["eligible"] = False
    return summary


def summarize(matches):
    if not matches:
        raise ValueError("Missing pairs.")
    unique = {}
    for m in matches:
        unique.setdefault(m["identity"], m)
    groups = {"all":matches, "unique":list(unique.values())}
    groups.update({g:[m for m in matches if m["group"]==g] for g in ("mechanical","independent")})
    gate = ["all", "unique"]
    for block in (0,1):
        name = f"block{block+1}"
        groups[name] = [m for m in matches if m["block"]==block]
        gate.append(name)
        groups[name+"_independent"] = [m for m in groups[name] if m["group"]=="independent"]
    for name in list(gate):
        groups[name+"_matched"] = [m for m in groups[name] if m["A"]["valid"] and m["B"]["valid"]]
        gate.append(name+"_matched")
    result = {k:stats(group) for k,group in groups.items()}
    passed = len(matches)==20 and all(result[name]["eligible"] for name in gate)
    independent = all(result[name]["eligible"] for name in ("independent","block1_independent","block2_independent"))
    return dict(gate_passed=passed, independent_passed=independent, required=gate, groups=result, pairs=matches)


def score(root):
    plan = validate(root)
    return summarize(pairs(root,plan))


def cli():
    p = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare",action="store_true",help="Freeze code, prompts, files and order offline.")
    action.add_argument("--execute",action="store_true",help="Consume real Codex quota for the complete frozen trial.")
    action.add_argument("--score",action="store_true",help="Regrade and reprice every stored attempt offline.")
    p.add_argument("directory",type=Path)
    a = p.parse_args()
    root = a.directory.absolute()
    if root.resolve() != root or root.is_relative_to(TOOLS.parent):
        p.error("Use a private unlinked trial path outside the repository.")
    if a.prepare:
        plan = prepare(root)
        print(plan["code"],len(plan["schedule"]),"frozen attempts")
    elif a.execute:
        execute(root)
    else:
        print(json.dumps(score(root),indent=2))


if __name__ == "__main__":
    cli()
