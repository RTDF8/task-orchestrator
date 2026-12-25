"""Read-only comparison of local text views. No model calls, no source text persisted."""
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
TEXT = runpy.run_path(str(HERE / "compact.py"))
MAX_LINES = 150_000


def load(path):
    if str(path).startswith(("//", "\\\\")):
        raise ValueError("Expected a local log.")
    path = path.resolve(strict=True)
    if not path.is_file() or str(path).startswith(("//", "\\\\")):
        raise ValueError("Expected a local log.")
    with path.open("rb") as stream:
        raw = stream.read(TEXT["SCAN_BYTES"] + 1)
    if len(raw) > TEXT["SCAN_BYTES"] or not raw or b"\0" in raw or raw.count(b"\n") >= MAX_LINES:
        raise ValueError("Split large files into UTF-8 text slices.")
    lines = raw.decode("utf-8-sig").split("\n")
    if lines[-1] == "":
        lines.pop()
    return TEXT["sanitize"](lines)


def preview(lines, matches, limit, *, experiment=True, preferred=()):
    if not 256 <= limit <= 100000 or len(matches) > 16:
        raise ValueError("Invalid preview limits.")
    if any(not x.strip() or len(x) > 120 or "\n" in x for x in matches):
        raise ValueError("Supply short literal markers.")
    terms = [v.casefold() for v in matches]
    hits, required = set(), set()
    nonempty = [i for i,line in enumerate(lines) if line]
    if not nonempty:
        raise ValueError("Empty evidence.")
    for i in nonempty:
        line = lines[i]
        lower = line.casefold()
        for k,term in enumerate(terms):
            if term in lower:
                hits.add(k)
                required.add(i)
        if TEXT["FAILURE"].search(TEXT["ZERO_FAILURE"].sub("",line)):
            required.add(i)
    anchors = required or {nonempty[0], nonempty[-1]}
    if not terms:
        anchors = anchors | {nonempty[0], nonempty[-1]}
    neighbors = {i+d for i in anchors for d in (-1, 0, 1)}
    render = {i:f"{i+1} | {lines[i]}" for i in nonempty}

    def apply(tags):
        """Apply each edit to the same sanitized, numbered source."""
        kept, seen = [], set()
        for i in nonempty:
            if "filter" in tags and i not in neighbors:
                continue
            if "compact" in tags and i not in anchors:
                if "filter" in tags or lines[i] in seen:
                    continue
            kept.append(i)
            seen.add(lines[i])
        return kept

    variants = {"reference": ()}
    if experiment and required:
        variants.update(general=("compact",), domain=("filter",), combined=("compact", "filter"))
    else:
        variants = {"single_pass": ("filter",)}
    evidence, views = {}, {}
    for key,tags in variants.items():
        view = apply(tags)
        views[key] = view
        evidence[key] = {"chars": sum(len(render[i])+1 for i in view),
                         "retained": len(required.intersection(view)), "lines": len(view)}
    # No untested merge. Re-evaluate the composition and reject any lost evidence.
    safe = [k for k in variants if evidence[k]["retained"] == len(required)]
    winner = min(safe, key=lambda k: (evidence[k]["chars"], set(variants[k]) != set(preferred),
                                      len(variants[k])))
    keep = views[winner]
    shown = []
    remaining = limit
    for i in sorted(keep, key=lambda i:(i not in anchors, i)):
        if len(render[i])+1 <= remaining:
            shown.append(i)
            remaining -= len(render[i])+1
    shown.sort()
    missing = len(terms)-len(hits)
    complete = not missing and bool(required) and required.issubset(shown)
    return dict(selected=winner, strategies=list(variants[winner]), probes=evidence,
                unit="numbered preview characters before display cap", source_lines=len(lines),
                required_lines=len(required), missing_markers=missing, scope_complete=complete,
                omitted_lines=len(lines)-len(shown), truncated=len(shown)<len(keep),
                lines=[render[i] for i in shown])


def run(home, task, size, mode, path, matches, limit, *, risk, record, enabled):
    harness = runpy.run_path(str(HERE / "harness.py"))
    lines, redactions = load(path)
    plan = harness["propose"](home, task, size, mode, signal="context", risk=risk, enabled=enabled)
    result = preview(lines, matches, limit, experiment=bool(plan["candidates"]), preferred=plan["reuse"])
    result.update(redactions=redactions, extra_model_credits=0, learning="skipped")
    baseline = result["probes"].get("reference")
    winner = result["probes"][result["selected"]]
    if (record and enabled and matches and baseline and result["scope_complete"] and not redactions
            and result["strategies"] and winner["chars"] < baseline["chars"]):
        # The verified job is narrower than downstream task success: preserve every
        # marked line and failure with the original 1-based position.
        result["learning"] = harness["learn"](
            home, task, size, result["strategies"],
            dict(score=1, passed=True, cost=baseline["chars"]),
            dict(score=1, passed=True, cost=winner["chars"]), 0, mode, "context",
            identity="\n".join(lines).encode("utf-8"))
    return result
