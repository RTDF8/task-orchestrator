"""Evaluate explicitly eligible workers against the cost of the same work on the leader."""
import argparse
import sys
from pathlib import Path
from decimal import Decimal as D
import runpy

# Use only the companion script from this directory, also under Python -I.
_core = runpy.run_path(str(Path(__file__).with_name("pricing.py")))
URL, ZERO, KEYS, totals, checked, credits, rate_card = (
    _core[k] for k in ("URL","ZERO","KEYS","totals","checked","credits","rate_card")
)

def evaluate(rates, leader, worker, work, fixed=ZERO, leader_extra=ZERO, worker_extra=ZERO,
             miss=D("0"), retry=D("0"), worker_work=None):
    """Retry is the probability of one more worker pass at the same estimated cost."""
    if any(not q.is_finite() or not 0 <= q <= 1 for q in (miss,retry)):
        raise ValueError("miss and retry must be fractions between 0 and 1.")
    strong, cheap = rates[leader], rates[worker]
    keep = credits(fixed, strong)
    solo = keep + credits(work, strong)
    if solo <= 0 or sum(work) <= 0:
        raise ValueError("Specify a nonzero delegated workload.")
    candidate = checked(worker_work if worker_work is not None else work)
    if sum(candidate) == 0:
        raise ValueError("Missing worker estimate.")
    extra = credits(leader_extra, strong)
    passes = 1 + retry
    warm = keep + extra + passes * (credits(candidate, cheap) + credits(worker_extra, cheap))
    penalty = passes * (credits(candidate, cheap, candidate[1]) - credits(candidate, cheap))
    routed = warm + penalty * miss
    threshold = (solo-warm)/penalty if penalty > 0 else None
    return solo, routed, (1-routed/solo)*100, threshold


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--leader",default="gpt-6.3-astra")
    p.add_argument("--eligible",nargs="+",default=["gpt-6.2-sol","gpt-6.1-terra","gpt-6-luna"])
    for name in ("work","fixed","leader-extra","worker-extra","worker-work"):
        p.add_argument("--"+name, nargs=3, type=int, metavar=("INPUT","CACHED","OUTPUT"),
                       default=None if name in ("work","worker-work") else ZERO)
    p.add_argument("--miss",type=D,default=D("0"),help="Fraction of previously cached worker input billed as uncached.")
    p.add_argument("--retry",type=D,default=D("0"),help="Chance of one extra same-cost worker pass.")
    p.add_argument("--offline",action="store_true",help="Use bundled dated snapshot, no network.")
    p.add_argument("--refresh",action="store_true",help="Refetch the public price table")
    args=p.parse_args()
    rates, stamp=rate_card(args.offline,args.refresh)
    models=list(dict.fromkeys([args.leader]+args.eligible))
    unknown=[m for m in models if m not in rates]
    if unknown:
        raise ValueError("No current quote for: " + ", ".join(unknown))
    print("Standard credits |",stamp,"|",URL)
    print("Scenario only. Not a bill or a measure of subscription usage.")
    for m in models:
        print(m,"input/cache/output per 1M:",", ".join(rates[m]))
    if args.work is None:
        if args.worker_work or args.miss or args.retry or any(args.fixed+args.leader_extra+args.worker_extra):
            p.error("A simulation requires --work INPUT CACHED OUTPUT")
        return
    print("Assumed cache miss:",args.miss,"| extra-pass probability:",args.retry)
    print("Worker | baseline | delegated | saving | break-even miss share of cached worker input")
    scenarios=[]
    for model in dict.fromkeys(args.eligible):
        base, price, pct, limit=evaluate(rates, args.leader, model, args.work, args.fixed,
            args.leader_extra,args.worker_extra,args.miss,args.retry,args.worker_work)
        scenarios.append((price,model))
        if limit is None:
            marker="n/a"
        elif limit <= 0:
            marker="no gain even at 0%"
        elif limit > 1:
            marker="positive gain even at 100%"
        else:
            marker=f"{limit*100:.2f}%"
        print(f"{model} | {base:.4f} | {price:.4f} | {pct:+.2f}% | {marker}")

    lowest, choice=min(scenarios)
    print("Lowest Standard estimate among eligible options:",
          choice if lowest < base else "keep on leader", "| same acceptance criteria assumed")


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,ArithmeticError) as e:
        sys.exit(f"Estimate unavailable: {e}. Recheck prices or explicitly use --offline for a dated estimate.")
