"""Review the published Standard credit rates against the bundled snapshot."""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import runpy
import sys


ROOT = Path(__file__).resolve().parents[1]
pricing = runpy.run_path(str(ROOT / "task-orchestrator/scripts/pricing.py"))
SNAPSHOT = pricing["SNAPSHOT"]


def rate_diff(previous, published):
    """Report additions, numeric changes and models missing from the source."""
    decimal = pricing["D"]
    entries = []
    for model in sorted(previous.keys() | published.keys()):
        before = previous.get(model)
        after = published.get(model)
        if before is None:
            entries.append(("added", model, before, after))
        elif after is None:
            entries.append(("missing", model, before, after))
        elif list(map(decimal, before)) != list(map(decimal, after)):
            entries.append(("changed", model, before, after))
    return entries


def rate_digest(rates):
    """Hash the exact rates using a stable key order and encoding."""
    data = json.dumps(rates, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="Update the bundled snapshot after review.")
    parser.add_argument("--expect", metavar="SHA256",
                        help="Approve the exact rates shown by an earlier diff. Requires --apply.")
    args = parser.parse_args(argv)
    if args.expect is not None and not args.apply:
        parser.error("--expect requires --apply.")
    if args.apply and args.expect is None and (not sys.stdin.isatty() or not sys.stdout.isatty()):
        raise ValueError("--apply requires an interactive terminal or a previously reviewed --expect SHA256.")

    original = SNAPSHOT.read_bytes()
    previous = pricing["stored"](SNAPSHOT)
    published = pricing["fetch_rates"]()
    changes = rate_diff(previous["rates"], published)
    digest = rate_digest(published)
    print(f"Source: {pricing['URL']}")
    print(f"Bundled snapshot: {previous['date']}")
    print(f"Published rates SHA256: {digest}")
    if changes:
        print("Standard credits per million tokens (input, cached input, output)")
        for kind, model, before, after in changes:
            old = ", ".join(before) if before else "absent"
            new = ", ".join(after) if after else "absent"
            print(f"{kind}: {model} | {old} -> {new}")
    else:
        print(f"No Standard credit rate changes across {len(published)} models.")

    if any(kind == "missing" for kind, *_ in changes):
        print("Snapshot update blocked. Review the missing models and update the snapshot separately if appropriate.")
        return 2
    if args.expect is not None and args.expect != digest:
        raise ValueError("The published rates differ from the approved digest. Review the current diff.")
    if not args.apply or not changes:
        return 0

    if args.expect is None and input("Type 'apply' to update the bundled snapshot with these changes: ") != "apply":
        print("Snapshot update declined.")
        return 0
    if SNAPSHOT.read_bytes() != original:
        raise ValueError("The bundled snapshot changed during review. Check the diff again.")

    updated = previous["rates"].copy()
    for _, model, _, rates in changes:
        updated[model] = rates
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    pricing["write_card"](SNAPSHOT, today, updated)
    print(f"Updated the bundled snapshot for {today}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, EOFError) as exc:
        sys.exit(f"Rate review unavailable: {exc}")
