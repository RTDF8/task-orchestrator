"""Four synthetic, mechanically checkable file tasks. Inputs never include solutions."""
import csv
from decimal import Decimal
import io
import json
from pathlib import Path
import random
import re

NAMES = ("components", "deploy", "release", "effort")


def build(destination: Path, seed: int):
    rng = random.Random(seed)
    def write(slug, filename, content, prompt):
        root = destination/slug
        root.mkdir(parents=True, exist_ok=False)
        (root/filename).write_bytes(content.encode("utf-8"))
        (root/"request.json").write_text(json.dumps(dict(prompt=prompt, files=[filename]),
                                                    ensure_ascii=False), encoding="utf-8")
    def csv_text(*rows):
        buf = io.StringIO(newline="")
        csv.writer(buf, lineterminator="\n").writerows(rows)
        return buf.getvalue()
    modules = rng.sample(["feed","search","billing","profile","login","alerts","export","store","editor"],
                         rng.randint(4,8))
    states = ["open","in_review","merged","queued","verified"]
    teams = ["core","product","platform","growth"]
    tickets = [("UI-"+str(n), rng.choice(modules), rng.choice(states), rng.choice(teams), rng.choice(["P1","P2","P3"]))
               for n in range(510,510+rng.randint(70,105))]
    write("components", "issues.csv", csv_text(("issue","component","state","team","priority"), *tickets),
          'Сколько уникальных значений в столбце «component»? Только число.')
    signals = ["build","fetch","verify","promote","warmup","probe"]
    logs = []
    size = rng.randint(50,85)
    fails = set(rng.sample(range(size),rng.randint(2,4)))
    for i in range(size):
        state = "DEFERRED" if i in fails else rng.choice(["READY","DONE","SKIPPED"])
        logs.append(f"11:{i//30:02d}:{i%30*2:02d} {rng.choice(modules)} {rng.choice(signals)} {state} "
                    f"node={rng.choice('abcd')} duration_ms={rng.randint(10,890)}")
    write("deploy", "rollout.log", "\n".join(logs)+"\n",
          'Return 1-based line numbers containing literal "DEFERRED" as a JSON array.')
    release = {}
    for platform in ("android","ios","web"):
        release[platform] = {m: {"owner":rng.choice(teams), "channel":rng.choice(["stable","canary","beta"]),
                                 "build":rng.randrange(14020,15120), "rollout":rng.choice([5,10,20,50,100])}
                             for m in sorted(modules)}
    release["web"]["shell"] = {"owner":"core", "build":rng.randrange(15010,17010), "rollout":100}
    write("release", "release.json", json.dumps({"targets":release}, indent=2),
          'Return only the JSON value at pointer "/targets/web/shell/build" as JSON.')
    items = [(f"DEV-{k}", rng.choice(modules), rng.choice(["development","review","test"]),
              str(Decimal(rng.choice([1,2,3,4,6,8,10,12]))/2)) for k in range(80,80+rng.randint(13,20))]
    write("effort", "time.csv", csv_text(("ticket","module","activity","hours"), *items),
          'Посчитай сумму в столбце «hours». Верни только число.')


def grade(case: Path, answer: str):
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 1024:
        return False
    try:
        if case.name in ("effort","components"):
            path = case/("time.csv" if case.name == "effort" else "issues.csv")
            with path.open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            if case.name == "components":
                return answer.strip() == str(len({row["component"] for row in rows}))
            if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?",answer.strip()):
                return False
            return Decimal(answer.strip().replace(",",".")) == sum(Decimal(row["hours"]) for row in rows)
        value = json.loads(answer)
        if case.name == "release":
            expected = json.loads((case/"release.json").read_text(encoding="utf-8"))["targets"]["web"]["shell"]["build"]
            return type(value) is int and value == expected
        if case.name == "deploy":
            rows = (case/"rollout.log").read_text(encoding="utf-8").splitlines()
            return (isinstance(value,list) and all(type(v) is int for v in value)
                    and value == [i+1 for i,line in enumerate(rows) if line.split()[3]=="DEFERRED"])
    except (ValueError,TypeError,ArithmeticError,RecursionError):
        return False
    return False
