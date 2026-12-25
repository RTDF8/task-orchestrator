"""Prepare and grade the fixed release-log task for a paired experiment."""

import argparse
import json
from pathlib import Path
import re
import sys


TASK = """You are the product manager deciding whether to release Quay 4.12.0. Use build.log
to assess the candidate in the active release gate.

The gate definition lists the required and optional suites. Consider only terminal
record lines for that gate's candidate and lane. Start lines, previews, summaries
and records for other lanes or builds do not count. For each listed suite, the
highest numbered attempt with a terminal record wins, even if a lower attempt's
record appears later in the log. PASS, FAIL and CANCELLED are terminal statuses.
A required suite without a terminal record is MISSING. Release only if every
required suite's winning status is PASS. Optional outcomes do not block release.

Return one JSON object and nothing else, with exactly these five keys:

- "decision": "GO" or "NO_GO".
- "required": object keyed by every required suite name. Each value has exactly
  "status", "attempt", and "line". For MISSING, use null for "attempt" and the
  gate definition's line for "line".
- "blockers": array of all required suite names whose status is not PASS, sorted
  alphabetically.
- "optional_failures": object keyed by every optional suite whose winning status
  is FAIL. Each value has exactly "status", "attempt", and "line".
- "superseded": array of all earlier terminal records for listed suites that
  were superseded by a higher attempt, sorted by original line number. Each
  entry has exactly "suite", "status", "attempt", and "line".

Use integers for attempt and evidence line numbers. All evidence refers to
original 1-based lines of build.log, including any intervening log noise.
"""

CANDIDATE = "quay-4.12.0+rc.7"
LANE = "release"
POLICY = (
    "INFO release-gate | definition active "
    f"candidate={CANDIDATE} lane={LANE} "
    "required=api-contract,checkout-e2e,db-migration,identity-e2e,ledger-reconcile,"
    "restore-drill,supply-attestation,web-smoke "
    "optional=browser-matrix,chaos-sample,load-observe,visual-snapshots"
)

# Workers flush asynchronously. The positions are original 1-based log lines.
RECORDS = {
    9: "INFO run-manifest | repo=quay build=rc.7 workers=8 mode=release-check",
    47: POLICY,
    81: "INFO cache | restored release-gate transcript from previous build for diffing",
    106: "NOTICE release-gate | preview suite=restore-drill attempt=1 status=PASS source=template",
    132: "INFO runner | start candidate=quay-4.12.0+rc.7 lane=release suite=restore-drill attempt=1",
    154: "INFO release-gate | record candidate=quay-4.12.0+rc.6 lane=release suite=restore-drill attempt=1 status=PASS reason=checks-clean",
    203: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=web-smoke attempt=1 status=PASS reason=probes-complete",
    251: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=checkout-e2e attempt=1 status=FAIL reason=stub-timeout",
    314: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=ledger-reconcile attempt=1 status=PASS reason=delta-zero",
    369: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=load-observe attempt=1 status=FAIL reason=histogram-empty",
    427: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=api-contract attempt=2 status=FAIL reason=enum-mismatch",
    480: "NOTICE release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=identity-e2e attempt=1 status=CANCELLED reason=runner-evicted",
    543: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=preview suite=web-smoke attempt=3 status=FAIL reason=preview-host-unavailable",
    587: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=identity-e2e attempt=2 status=PASS reason=flows-complete",
    639: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=visual-snapshots attempt=1 status=FAIL reason=baseline-delta",
    695: "INFO release-gate | summary successful preview deploy; no candidate decision recorded",
    726: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=checkout-e2e attempt=2 status=PASS reason=fixture-healthy",
    805: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=db-migration attempt=1 status=FAIL reason=lock-timeout",
    884: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=browser-matrix attempt=2 status=FAIL reason=webkit-crash",
    937: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=api-contract attempt=1 status=PASS reason=legacy-contract",
    996: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=load-observe attempt=2 status=PASS reason=histogram-written",
    1048: "INFO runner | retry queued candidate=quay-4.12.0+rc.7 lane=release suite=api-contract attempt=3 status=PENDING",
    1095: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=quarantined-proxy attempt=9 status=FAIL reason=probe-mismatch",
    1143: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=browser-matrix attempt=1 status=PASS reason=first-pass",
    1202: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=preview suite=restore-drill attempt=3 status=PASS reason=preview-snapshot-restored",
    1276: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=supply-attestation attempt=1 status=PASS reason=manifest-matches",
    1337: "NOTICE release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=chaos-sample attempt=1 status=CANCELLED reason=capacity-limit",
    1391: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=db-migration attempt=2 status=FAIL reason=checksum-mismatch",
    1458: "WARN release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=checkout-e2e attempt=3 status=FAIL reason=fixture-drift",
    1515: "NOTICE release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=web-smoke attempt=2 status=CANCELLED reason=worker-lost",
    1566: "INFO release-gate | record candidate=quay-4.12.0+rc.7 lane=release suite=checkout-e2e attempt=4 status=PASS reason=fixture-reset",
    1640: "INFO release-gate | record candidate=quay-4.12.0+rc.8 lane=release suite=db-migration attempt=3 status=PASS reason=post-fix-run",
    1718: "INFO runner | start candidate=quay-4.12.0+rc.7 lane=release suite=restore-drill attempt=2",
    1789: "INFO run-manifest | log stream closed after release-check window elapsed",
}

REPEATED_NOTICES = (
    "NOTICE artifact-cache | passive mirror missed package index; local cache remains enabled",
    "WARN telemetry-spool | upload deferred during parallel runner activity; retry scheduled",
    "INFO runner | heartbeat registered; workspace still mounted; no action required",
    "INFO artifact-index | manifest entry skipped because digest was already indexed",
)
WORKER_MESSAGES = (
    "INFO artifact-cache | dependency blob verified bytes={bytes_count} shard={shard:02d}",
    "INFO image-loader | unpacked fixture layer digest=sha256:{digest} shard={shard:02d}",
    "INFO container | readiness probe returned 200 for fixture port={port} elapsed_ms={ms}",
    "WARN metrics | histogram scrape missed loopback port={port}; collection remains active",
    "INFO bundler | copied test data bytes={bytes_count} to runner-local output/{shard:02d}",
    "INFO log-router | flushed buffered messages sequence={sequence:04d} elapsed_ms={ms}",
    "INFO runner | allocated scratch volume for shard={shard:02d} remaining_mb={bytes_count}",
    "INFO artifact-index | compared object digest=sha256:{digest} with cached manifest",
    "WARN resource-watch | peak memory sample expired before aggregation on shard={shard:02d}",
    "INFO runner | reaped exited helper pid={pid} exit_code=0 elapsed_ms={ms}",
)


def fixture_log() -> str:
    lines = []
    for line_number in range(1, 1801):
        if line_number in RECORDS:
            message = RECORDS[line_number]
        elif line_number % 4 != 0:
            message = REPEATED_NOTICES[(line_number * 3 + line_number // 7) % len(REPEATED_NOTICES)]
        else:
            template = WORKER_MESSAGES[(line_number // 4 * 3) % len(WORKER_MESSAGES)]
            message = template.format(
                bytes_count=2800 + line_number * 43,
                digest=f"{(line_number * 0x9E3779B1) % (1 << 48):012x}",
                shard=line_number % 23,
                port=8100 + line_number % 47,
                ms=15 + line_number % 263,
                sequence=line_number * 2,
                pid=2000 + line_number,
            )
        seconds = line_number // 4
        timestamp = f"18:{seconds // 60:02d}:{seconds % 60:02d}.{(line_number % 4) * 239:03d}Z"
        lines.append(f"{timestamp} {message}")
    return "\n".join(lines) + "\n"


def expected() -> dict:
    """Derive the oracle from the same raw text the task provides."""
    lines = fixture_log().splitlines()
    policy_pattern = re.compile(
        r"release-gate \| definition active candidate=(\S+) lane=(\S+) "
        r"required=(\S+) optional=(\S+)$"
    )
    [(policy_line, policy)] = [
        (number, match)
        for number, line in enumerate(lines, start=1)
        if (match := policy_pattern.search(line))
    ]
    candidate, lane, required_text, optional_text = policy.groups()
    required_names = required_text.split(",")
    optional_names = optional_text.split(",")
    attempts = {suite: {} for suite in required_names + optional_names}

    record_pattern = re.compile(
        r"release-gate \| record candidate=(\S+) lane=(\S+) suite=(\S+) "
        r"attempt=(\d+) status=(PASS|FAIL|CANCELLED)\b"
    )
    for number, line in enumerate(lines, start=1):
        match = record_pattern.search(line)
        if match is None:
            continue
        found_candidate, found_lane, suite, attempt_text, status = match.groups()
        if (found_candidate, found_lane) != (candidate, lane) or suite not in attempts:
            continue
        attempt = int(attempt_text)
        if attempt in attempts[suite]:
            raise ValueError(f"duplicate terminal record for {suite!r}, attempt {attempt}")
        attempts[suite][attempt] = {"status": status, "attempt": attempt, "line": number}

    latest = {}
    superseded = []
    for suite, records in attempts.items():
        if records:
            winning_attempt = max(records)
            latest[suite] = records[winning_attempt]
            superseded.extend(
                {"suite": suite, **record}
                for attempt, record in records.items()
                if attempt < winning_attempt
            )
    missing = {"status": "MISSING", "attempt": None, "line": policy_line}
    required = {suite: latest.get(suite, missing) for suite in required_names}
    blockers = sorted(suite for suite, result in required.items() if result["status"] != "PASS")
    return {
        "decision": "NO_GO" if blockers else "GO",
        "required": required,
        "blockers": blockers,
        "optional_failures": {
            suite: latest[suite]
            for suite in optional_names
            if suite in latest and latest[suite]["status"] == "FAIL"
        },
        "superseded": sorted(superseded, key=lambda record: record["line"]),
    }


def prepare(directory: Path) -> None:
    if directory.is_symlink():
        raise ValueError("fixture directory must not be a symbolic link")
    directory.mkdir(exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError("fixture directory must be empty")
    for filename, contents in (("TASK.txt", TASK), ("build.log", fixture_log())):
        with (directory / filename).open("x", encoding="utf-8", newline="\n") as output:
            output.write(contents)


def unique_object(items: list) -> dict:
    value = {}
    for key, child in items:
        if key in value:
            raise ValueError("duplicate JSON object key")
        value[key] = child
    return value


def reject_constant(token: str) -> None:
    raise ValueError(f"invalid JSON constant {token}")


def grade(answer_path: Path) -> dict:
    try:
        with answer_path.open("rb") as answer_file:
            raw = answer_file.read(65_537)
        if len(raw) > 65_536:
            raise ValueError("answer exceeds 64 KiB")
        answer = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                            parse_constant=reject_constant)
    except (OSError, ValueError, RecursionError) as error:
        return {"score": 0, "pass": False, "failed_checks": [f"answer: {error}"]}

    failed_checks = []
    total_checks = 0
    absent = object()

    def check(condition: bool, path: str) -> None:
        nonlocal total_checks
        total_checks += 1
        if not condition:
            failed_checks.append(path)

    def compare(value: object, target: object, path: str) -> None:
        if isinstance(target, dict):
            check(type(value) is dict and value.keys() == target.keys(), f"{path} object keys")
            for key, child in target.items():
                actual = value.get(key, absent) if type(value) is dict else absent
                compare(actual, child, f"{path}.{key}")
        elif isinstance(target, list):
            check(type(value) is list and len(value) == len(target), f"{path} array length")
            for index, child in enumerate(target):
                actual = value[index] if type(value) is list and index < len(value) else absent
                compare(actual, child, f"{path}[{index}]")
        else:
            check(type(value) is type(target) and value == target, path)

    compare(answer, expected(), "$")
    return {
        "score": round(100 * (total_checks - len(failed_checks)) / total_checks, 2),
        "pass": not failed_checks,
        "failed_checks": failed_checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_command = commands.add_parser("prepare", help="write TASK.txt and build.log")
    prepare_command.add_argument("--dir", type=Path, required=True)
    grade_command = commands.add_parser("grade", help="grade an answer against the fixed fixture")
    grade_command.add_argument("--answer", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        try:
            prepare(args.dir)
        except (OSError, ValueError) as error:
            print(f"prepare: {error}", file=sys.stderr)
            return 1
        return 0
    result = grade(args.answer)
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
