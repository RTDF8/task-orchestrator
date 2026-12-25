from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone, timedelta
from io import StringIO
from pathlib import Path
from random import Random


def case_files(destination: Path, slug: str, prompt: str, **files: str) -> None:
    case = destination / slug
    case.mkdir()
    for name, content in files.items():
        (case / name).write_text(content, encoding="utf-8", newline="\n")
    request = {"prompt": prompt, "files": list(files)}
    (case / "request.json").write_text(
        json.dumps(request, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def csv_text(headings: str, rows: list[tuple]) -> str:
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headings.split(","))
    writer.writerows(rows)
    return output.getvalue()


def pagination(destination: Path, rng: Random) -> None:
    cursor = rng.choice(("next_cursor", "page_token", "continuation"))
    source = f'''from collections.abc import Callable, Iterable

Row = dict[str, str]
Fetch = Callable[[str | None], tuple[Iterable[Row], str | None]]


def collect_pages(fetch: Fetch) -> list[Row]:
    """Collect all records from a paginated feed."""
    cursor = None
    records = []
    while True:
        page, {cursor} = fetch(cursor)
        records.extend(page)
        if not {cursor}:
            break
        cursor = {cursor}
    return records
'''
    prompt = (
        "Fix the pagination guard in collect.py. The partner feed uses None for the last page. "
        "It can also return an empty string as a valid cursor, and we must fetch that page too. "
        "Only change the if line. Use a Python identity check with the existing variable on the "
        "left. Return the replacement line as plain text with no surrounding explanation."
    )
    case_files(destination, "pagination", prompt, **{"collect.py": source})


def pilot(destination: Path, rng: Random) -> None:
    channels = ["email", "push", "sms", "webhook"]
    approved = sorted(rng.sample(channels, 2))
    earlier = next(channel for channel in channels if channel not in approved)
    audience = rng.choice(("support-tier-1", "support-nights", "support-eu"))
    ticket_base = rng.randint(310, 790)
    items = [
        ("all", "showstopper", "doing", "Сверить права в журнале повторов"),
        (approved[0], "showstopper", "open", "Восстановить уведомление об ошибке отправки"),
        (approved[1], "showstopper", "done", "Обновить шаблон причины повтора"),
        (earlier, "showstopper", "open", "Дождаться обновления адаптера"),
        (approved[1], "cosmetic", "open", "Выровнять иконку строки"),
        (approved[1], "showstopper", "doing", "Снять лимит предыдущего тестового клиента"),
        ("all", "showstopper", "done", "Собрать согласованную группу операторов"),
    ]
    rng.shuffle(items)
    tickets = [(f"OPS-{ticket_base+i}", *item) for i, item in enumerate(items)]
    tracker = csv_text("issue,channel,priority,status,title", tickets)
    notes = f"""# Пилот ручного повтора уведомлений

| Дата | Статус | Тема | Значение | Контекст |
| --- | --- | --- | --- | --- |
| 2026-03-10 | утверждено | каналы | {earlier} | Предварительный план до проверки адаптеров. |
| 2026-03-10 | утверждено | аудитория | support-all | Договорились начать с дежурных без выделения группы. |
| 2026-03-13 | утверждено | каналы | {', '.join(approved)} | Решение действует для первого дня пилота. |
| 2026-03-14 | утверждено | аудитория | {audience} | Руководитель поддержки согласовал список после проверки обучения. |
| 2026-03-15 | обсуждение | аудитория | support-all | На демо предложили расширить доступ после первой смены. |
| 2026-03-15 | черновик | каналы | email, push, sms, webhook | Базовый шаблон описания второй фазы. |
"""
    prompt = (
        "Собери статус запуска первого дня пилота по журналу решений и выгрузке задач. "
        "По каждой теме бери последнее по дате решение со статусом «утверждено». "
        "В блокеры включи только задачи showstopper со статусом open или doing, "
        "если их канал входит в пилот либо указан all. "
        'Ответь одним JSON-объектом с полями "audience" (одна строка), '
        '"channels" (массив строк) и "blockers" (массив идентификаторов задач). '
        "Отсортируй оба массива по алфавиту."
    )
    case_files(destination, "pilot-scope", prompt, **{"decisions.md": notes, "tickets.csv": tracker})


def release_note(destination: Path, rng: Random) -> None:
    version = f"{rng.randint(2, 6)}.{rng.randint(4, 18)}"
    source = f"""Version: {version}
Content owner: Desktop Platform
Reviewer: Customer Support

public | improvement | Saved Views: Reopen the last view from the sidebar.
internal | fix | Upload queue: Restore test coverage for retry events.
public | fix | CSV exports: Preserve leading zeros in account codes.
public | improvement | Activity panel: Show who renamed a shared workspace.
public | fix | Page filters: Keep the selected date range when switching tabs.
internal | improvement | Logging: Include worker IDs in staging traces.
"""
    prompt = (
        f"Turn this draft into the public Markdown release note for {version}. Start with "
        f"'# Release {version}', then use '## Improvements' and '## Fixes' in that order. "
        "Keep only public entries and preserve their order within each section. Format each "
        "as a Markdown bullet with a bold title, an em dash surrounded by spaces, and the "
        "original sentence after the colon. Keep the wording, capitalization, and punctuation. "
        "Leave blank lines around each section heading. Return just the Markdown."
    )
    case_files(destination, "release-note", prompt, **{"draft.txt": source})


DEPLOY_STAGES = (
    ("prepare", "RUN_CREATED", "Loaded service manifest and pinned the build inputs"),
    ("artifact", "ARTIFACT_READY", "Resolved signed image and mirrored the runtime layer"),
    ("configuration", "CONFIG_READY", "Merged environment defaults and rendered the task spec"),
    ("capacity", "CAPACITY_READY", "Scheduler found a node pool with room for a canary"),
    ("migration", "SCHEMA_READY", "Database migration check finished within the lock budget"),
    ("canary", "CANARY_READY", "Canary replaced one instance and passed startup probes"),
    ("smoke", "SMOKE_PASSED", "Public health and internal dependency checks passed"),
    ("traffic", "TRAFFIC_MOVED", "Updated routing weights and drained the previous instances"),
)
DEPLOY_ERRORS = {
    "artifact": ("IMAGE_MIRROR_TIMEOUT", "Registry mirror did not respond before the pull deadline"),
    "configuration": ("SECRET_VERSION_MISSING", "Configured secret revision is absent in this environment"),
    "capacity": ("SCHEDULER_QUOTA", "Node pool quota rejected the canary admission request"),
    "migration": ("LOCK_BUDGET_EXCEEDED", "Schema runner could not acquire the migration lock"),
    "canary": ("CANARY_NOT_READY", "New instance did not pass startup probes before the deadline"),
    "smoke": ("DEPENDENCY_MISMATCH", "Canary query returned an incompatible dependency schema"),
    "traffic": ("ROUTE_GENERATION_STALE", "Router rejected publication against an older generation"),
}


def deploy_log(destination: Path, rng: Random) -> None:
    services = ("accounts", "catalog", "checkout", "digest", "ledger", "returns", "search", "shipping")
    release = f"{rng.randint(3, 8)}.{rng.randint(30, 93)}.{rng.randint(12, 97)}"
    previous = release.rsplit(".", 1)[0] + f".{int(release.rsplit('.', 1)[1])-1}"
    blocked = rng.sample(services, 3)
    recovered = rng.choice([service for service in services if service not in blocked])
    error_stages = list(DEPLOY_ERRORS)
    final_errors = dict(zip(blocked, rng.sample(error_stages, len(blocked))))
    base = datetime(2026, 8, rng.randint(3, 26), 11, 0, tzinfo=timezone.utc)
    events = []
    for group, (revision, environment) in enumerate(
        ((previous, "staging"), (previous, "production"), (release, "staging"), (release, "production"))
    ):
        for index, service in enumerate(services):
            latest_error = final_errors.get(service) if (revision, environment) == (release, "production") else None
            if (revision, environment) != (release, "production") and index % 3 == group % 3:
                latest_error = rng.choice(error_stages)
            attempts = [latest_error]
            if environment == "production" and service in (blocked[0], recovered):
                attempts.insert(0, rng.choice(error_stages))
            partition = f"{environment[0]}-{index % 3 + 1}"
            for attempt, error in enumerate(attempts, start=1):
                prefix = f"release={revision} env={environment} service={service} attempt={attempt}"
                start = base + timedelta(minutes=group * 12 + attempt * 3, seconds=index * 4)
                records = []
                for stage, code, message in DEPLOY_STAGES:
                    if rng.random() < 0.15:
                        records.append(("WARN", stage, "RETRY_BACKOFF", "One transient endpoint retry was scheduled"))
                    if stage == error:
                        error_code, reason = DEPLOY_ERRORS[stage]
                        records.append(("ERROR", stage, error_code, reason))
                        break
                    records.append(("INFO", stage, code, message))
                status = "ROLLOUT_FAILED" if error else "ROLLOUT_SUCCEEDED"
                if error:
                    records.append(("ERROR", "cleanup", "ATTEMPT_ABORTED", "Removed rollout lease after failure"))
                records.append(("INFO", "complete", status, f"Rollout controller saved status on {partition}"))
                for offset, (level, stage, code, message) in enumerate(records):
                    stamp = (start + timedelta(seconds=offset * 6)).isoformat(timespec="seconds")
                    events.append(f"{stamp} {level} {prefix} stage={stage} code={code} | {message}")
    prompt = (
        f"Triage production rollout {release} from rollout.log. For each service, consider just "
        "its highest-numbered production attempt for that release. Include the service only "
        "if that attempt ends with ROLLOUT_FAILED. Report the stage and code of its earliest "
        "ERROR event in timestamp order. Output one line per service as 'service | stage | code', "
        "sorted by service name, with no heading."
    )
    case_files(destination, "rollout-triage", prompt, **{"rollout.log": "\n".join(sorted(events)) + "\n"})


def routing_export(destination: Path, rng: Random) -> None:
    channels = ("email", "push", "sms", "webhook")
    profiles = {
        "billing": ("receipts", "card-retries", "account-notices"),
        "fulfillment": ("delivery", "status-update", "returns"),
        "support": ("case-digest", "opt-in", "queue-alert"),
        "identity": ("account-access", "mfa-events", "device-change"),
        "insights": ("reports", "weekly-summary", "data-ready"),
    }
    identifiers = iter(rng.sample(range(12000, 89999), 150))
    routes = []

    def add(workspace, environment, channel, locale, status, verification, priority):
        profile = rng.choice(profiles[workspace])
        routes.append({
            "route_id": f"rt-{next(identifiers)}",
            "workspace": workspace,
            "environment": environment,
            "channel": channel,
            "locale": locale,
            "status": status,
            "verification": verification,
            "priority": priority,
            "retry_limit": rng.randint(2, 6),
            "routing_profile": profile,
            "last_change": f"2026-09-{rng.randint(3, 26):02}T13:{rng.randint(0, 59):02}:00Z",
            "owner": f"{workspace}-operations",
            "purpose": f"{profile.replace('-', ' ').capitalize()} via {channel}",
        })

    for workspace in profiles:
        for environment in ("production", "staging"):
            locales = rng.sample(["de-DE", "fr-FR", "fr-CA", "en-CA", "en-US", "es-MX"], 3)
            for channel in channels:
                for locale in locales:
                    if workspace == "billing" and environment == "production" and locale in ("fr-CA", "en-CA"):
                        continue
                    add(workspace, environment, channel, locale,
                        rng.choice(("active", "active", "disabled")),
                        rng.choice(("verified", "verified", "pending")),
                        rng.randint(1, 80))
    choices = [
        ("email", "fr-CA", "active", "verified", 20),
        ("email", "fr-CA", "active", "verified", 40),
        ("email", "en-CA", "active", "verified", 5),
        ("push", "fr-CA", "active", "pending", 15),
        ("push", "en-CA", "active", "verified", 20),
        ("sms", "fr-CA", "disabled", "verified", 10),
        ("sms", "fr-CA", "active", "verified", 35),
        ("sms", "en-CA", "active", "verified", 15),
        ("webhook", "fr-CA", "active", "pending", 10),
        ("webhook", "en-CA", "disabled", "verified", 5),
    ]
    for choice in choices:
        add("billing", "production", *choice)
    rng.shuffle(routes)
    snapshot = "\n".join(json.dumps(route, ensure_ascii=False) for route in routes) + "\n"
    prompt = (
        "We need the eligible production notification routes for billing, for locale fr-CA. "
        "For each channel, filter to active and verified entries. Use fr-CA where eligible, "
        "otherwise use en-CA. Within the selected locale pick the lowest numeric priority. "
        "Skip channels with no eligible entry in either locale. Return a JSON object keyed by "
        "channel, where each value contains exactly route_id, locale, and retry_limit copied "
        "from the chosen record."
    )
    case_files(destination, "notification-routing", prompt, **{"routes.jsonl": snapshot})


RETRY_OUTCOMES = ("transport_timeout", "provider_throttled")
RECOVERY_SCENARIOS = (
    ("transport_timeout", "active", "true", "", "expired", ""),
    ("provider_throttled", "active", "true", "failed", "", "accepted"),
    ("transport_timeout", "active", "true", "pending", "", ""),
    ("provider_throttled", "active", "true", "accepted", "", ""),
    ("transport_timeout", "active", "true", "delivered", "", ""),
    ("transport_timeout", "active", "true", "pending", "boundary", ""),
    ("provider_throttled", "active", "true", "", "indefinite", ""),
    ("provider_throttled", "active", "true", "", "future", ""),
    ("transport_timeout", "paused", "true", "", "", ""),
    ("transport_timeout", "active", "false", "", "", ""),
    ("invalid_address", "active", "true", "failed", "", ""),
    ("sent", "active", "true", "", "", ""),
)


def delivery_recovery(destination: Path, rng: Random) -> None:
    cutoff = "2026-11-18T16:30:00Z"
    deliveries = iter(rng.sample(range(10000, 98000), 50))
    targets = iter(rng.sample(range(1000, 7000), 50))
    attempts, registry, receipts, holds = [], [], [], []
    dates = {"expired": "2026-11-18T16:25:00Z", "boundary": cutoff,
             "future": "2026-11-18T17:15:00Z", "indefinite": ""}
    projects = ["weekly-reports", "invoice-summaries", "inventory-digests", "billing-audit"]
    for index in range(44):
        delivery = f"d-{next(deliveries)}"
        target = f"dest-{next(targets)}"
        owner = rng.choice(("data-platform", "customer-ops", "finance-ops", "merchant-tools"))
        project = "weekly-reports" if index < len(RECOVERY_SCENARIOS) else rng.choice(projects[1:])
        if index < len(RECOVERY_SCENARIOS):
            outcome, mode, enabled, receipt, hold, older_receipt = RECOVERY_SCENARIOS[index]
        else:
            outcome = rng.choice((*RETRY_OUTCOMES, "invalid_address", "sent"))
            mode = rng.choice(("active", "active", "paused"))
            enabled = rng.choice(("true", "true", "false"))
            receipt = rng.choice(("failed", "accepted", "pending", ""))
            hold = rng.choice(("", "", "", "expired", "future"))
            older_receipt = ""
        registry.append((target, mode, enabled, owner, rng.choice(("email", "webhook", "sftp"))))
        attempts.append((delivery, 1, project, target, "provider_throttled", f"2026-11-18T15:{index:02}:00Z"))
        attempts.append((delivery, 2, project, target, outcome, f"2026-11-18T16:{index % 25:02}:00Z"))
        if receipt:
            receipts.append((delivery, 2, receipt, f"rcpt-{rng.randrange(100000, 900000)}",
                             f"2026-11-18T16:{index % 25 + 2:02}:00Z"))
        if older_receipt:
            receipts.append((delivery, 1, older_receipt, f"rcpt-{rng.randrange(100000, 900000)}",
                             f"2026-11-18T15:{index + 2:02}:00Z"))
        if hold:
            reason = rng.choice(("Ownership confirmation", "Customer maintenance", "Duplicate investigation"))
            holds.append((delivery, dates[hold], reason))
    for rows in (attempts, registry, receipts, holds):
        rng.shuffle(rows)
    prompt = (
        "Build the replay list for weekly-reports deliveries as of 2026-11-18T16:30:00Z. "
        "Evaluate only the highest-numbered attempt of each delivery. Its outcome must be "
        "transport_timeout or provider_throttled. The destination must be active with "
        "replay_enabled=true, and the provider must have no accepted or delivered receipt "
        "for that same attempt. An empty hold expiry or a hold expiry at or after the cutoff "
        "blocks replay. Holds that expired before the cutoff do not block it. "
        "Return a JSON array sorted by delivery with exactly four fields per item: delivery, "
        "attempt (integer), destination, and outcome."
    )
    files = {
        "attempts.csv": csv_text("delivery,attempt,project,destination,outcome,submitted_at", attempts),
        "destinations.csv": csv_text("destination,mode,replay_enabled,owner,protocol", registry),
        "receipts.csv": csv_text("delivery,attempt,state,provider_ref,confirmed_at", receipts),
        "holds.csv": csv_text("delivery,expires_at,reason", holds),
    }
    case_files(destination, "delivery-recovery", prompt, **files)


def build(destination: Path, seed: int) -> None:
    """Write six synthetic cases into a fresh or empty destination directory."""
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise FileExistsError(f"Destination is not empty: {destination}")
    rng = Random(seed)
    for create in (pagination, pilot, release_note, deploy_log, routing_export, delivery_recovery):
        create(destination, rng)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build a synthetic evaluation suite.")
    parser.add_argument("destination", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    build(args.destination, args.seed)
