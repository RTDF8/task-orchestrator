from __future__ import annotations

import ast
import csv
import json
import re
import runpy
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any


def read(case: Path, filename: str) -> str:
    return (case / filename).read_text(encoding="utf-8")


def rows(case: Path, filename: str) -> list[dict[str, str]]:
    return list(csv.DictReader(read(case, filename).splitlines()))


def prompt(case: Path) -> str:
    return json.loads(read(case, "request.json"))["prompt"]


def pagination(case: Path) -> str:
    tree = ast.parse(read(case, "collect.py"))
    condition = next(
        node.test for node in ast.walk(tree)
        if isinstance(node, ast.If) and isinstance(node.test, ast.UnaryOp)
        and isinstance(node.test.op, ast.Not)
    )
    return f"if {condition.operand.id} is None:"


def pilot(case: Path) -> dict[str, Any]:
    decisions = defaultdict(list)
    for line in read(case, "decisions.md").splitlines():
        if line.startswith("|"):
            day, status, topic, value, _ = [cell.strip() for cell in line.strip("|").split("|")]
            if status == "утверждено":
                decisions[topic].append((day, value))
    audience = max(decisions["аудитория"])[1]
    channels = sorted(channel.strip() for channel in max(decisions["каналы"])[1].split(","))
    blockers = sorted(
        row["issue"] for row in rows(case, "tickets.csv")
        if row["priority"] == "showstopper"
        and row["status"] in {"open", "doing"}
        and row["channel"] in {"all", *channels}
    )
    return {"audience": audience, "channels": channels, "blockers": blockers}


def release_note(case: Path) -> str:
    draft = read(case, "draft.txt").splitlines()
    version = draft[0].removeprefix("Version: ").strip()
    bullets = defaultdict(list)
    for line in draft:
        if line.startswith("public | "):
            _, group, entry = line.split(" | ", 2)
            title, detail = entry.split(": ", 1)
            bullets[group].append(f"- **{title}** — {detail}")
    sections = [f"# Release {version}"]
    for group, heading in (("improvement", "Improvements"), ("fix", "Fixes")):
        sections.append(f"## {heading}\n\n" + "\n".join(bullets[group]))
    return "\n\n".join(sections)


def rollout(case: Path) -> str:
    wanted = re.search(r"Triage production rollout ([\d.]+) from", prompt(case))[1]
    events = defaultdict(lambda: defaultdict(list))
    for line in read(case, "rollout.log").splitlines():
        stamp, level, release, environment, service, attempt, stage, code = line.split(" | ", 1)[0].split()
        if release == f"release={wanted}" and environment == "env=production":
            key = service.removeprefix("service=")
            number = int(attempt.removeprefix("attempt="))
            events[key][number].append((stamp, level, stage.removeprefix("stage="), code.removeprefix("code=")))
    output = []
    for service, attempts in sorted(events.items()):
        latest = attempts[max(attempts)]
        if max(latest)[3] == "ROLLOUT_FAILED":
            _, _, stage, code = min(event for event in latest if event[1] == "ERROR")
            output.append(f"{service} | {stage} | {code}")
    return "\n".join(output)


def routing(case: Path) -> dict[str, Any]:
    candidates = defaultdict(list)
    locales = {"fr-CA": 0, "en-CA": 1}
    for line in read(case, "routes.jsonl").splitlines():
        route = json.loads(line)
        if (
            route["workspace"] == "billing"
            and route["environment"] == "production"
            and route["status"] == "active"
            and route["verification"] == "verified"
            and route["locale"] in locales
        ):
            candidates[route["channel"]].append(route)
    result = {}
    for channel, eligible in candidates.items():
        choice = min(eligible, key=lambda route: (locales[route["locale"]], route["priority"]))
        result[channel] = {field: choice[field] for field in ("route_id", "locale", "retry_limit")}
    return result


def recovery(case: Path) -> list[dict[str, Any]]:
    project, cutoff = re.search(r"for ([a-z-]+) deliveries as of ([^ ]+Z)", prompt(case)).groups()
    attempts = sorted(rows(case, "attempts.csv"), key=lambda row: int(row["attempt"]))
    latest = {row["delivery"]: row for row in attempts if row["project"] == project}
    allowed = {
        row["destination"] for row in rows(case, "destinations.csv")
        if (row["mode"], row["replay_enabled"]) == ("active", "true")
    }
    receipted = {
        (row["delivery"], row["attempt"]) for row in rows(case, "receipts.csv")
        if row["state"] in {"accepted", "delivered"}
    }
    held = {
        row["delivery"] for row in rows(case, "holds.csv")
        if not row["expires_at"] or row["expires_at"] >= cutoff
    }
    return [
        {"delivery": delivery, "attempt": int(row["attempt"]),
         "destination": row["destination"], "outcome": row["outcome"]}
        for delivery, row in sorted(latest.items())
        if row["outcome"] in {"transport_timeout", "provider_throttled"}
        and row["destination"] in allowed
        and (delivery, row["attempt"]) not in receipted
        and delivery not in held
    ]


ORACLES = {
    "pagination": pagination,
    "pilot-scope": pilot,
    "release-note": release_note,
    "rollout-triage": rollout,
    "notification-routing": routing,
    "delivery-recovery": recovery,
}


def unique_keys(items: list[tuple[str, Any]]) -> dict[str, Any]:
    value = dict(items)
    if len(value) != len(items):
        raise ValueError("Duplicate JSON key")
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def grade(case: Path, answer: str) -> bool:
    """Check a plain-text answer against the case's supplied source files."""
    expected = ORACLES[case.name](case)
    if isinstance(expected, str):
        if case.name == "pagination":
            return len(answer.strip().splitlines()) == 1 and answer.split() == expected.split()
        if case.name == "rollout-triage":
            def table(text: str) -> list[tuple[str, ...]]:
                return [tuple(field.strip() for field in line.split("|")) for line in text.strip().splitlines()]
            return table(answer) == table(expected)
        normalized = "\n".join(line.rstrip() for line in answer.strip().splitlines())
        return normalized == expected
    try:
        submitted = json.loads(answer, object_pairs_hook=unique_keys)
        return canonical_json(submitted) == canonical_json(expected)
    except (ValueError, RecursionError):
        return False


def wrong_answer(slug: str, expected: Any) -> str:
    if slug == "pagination":
        return expected.replace(" is None", " == None")
    if slug == "release-note":
        return expected.replace(" — ", " - ", 1)
    if slug == "rollout-triage":
        return expected.split("\n", 1)[1]
    if slug == "pilot-scope":
        expected["blockers"].pop()
    if slug == "notification-routing":
        expected["push"]["locale"] = "fr-CA"
    if slug == "delivery-recovery":
        expected[0]["attempt"] = 1
    return canonical_json(expected)


def self_test() -> None:
    base = Path(__file__).resolve().parent
    build = runpy.run_path(str(base / "build.py"))["build"]
    for seed in (811, 29735, 20261225):
        with TemporaryDirectory(prefix="suite-check-", dir=base) as scratch:
            destination = Path(scratch)
            build(destination, seed)
            assert len(list(destination.iterdir())) == 6
            sizes = []
            for slug, oracle in ORACLES.items():
                case = destination / slug
                request = json.loads(read(case, "request.json"))
                assert set(request) == {"prompt", "files"} and request["prompt"].strip()
                assert {file.name for file in case.iterdir()} == set(request["files"]) | {"request.json"}
                sizes.append(sum((case / filename).stat().st_size for filename in request["files"]))
                expected = oracle(case)
                answer = expected if isinstance(expected, str) else canonical_json(expected)
                assert grade(case, answer)
                assert not grade(case, wrong_answer(slug, expected))
                for corrupted in ("", "no applicable items", answer + "\nUnexpected extra text"):
                    assert not grade(case, corrupted)
            assert 75_000 <= sum(sizes) <= 160_000 and max(sizes) <= 70_000
            print(f"seed={seed} cases={len(sizes)} source_bytes={sum(sizes)} per_case={sorted(sizes)}")
    print("Self-test passed (18 valid answers and 72 bad answers).")


if __name__ == "__main__":
    self_test()
