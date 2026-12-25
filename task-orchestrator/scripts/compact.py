"""Summarize piped UTF-8 output or a local log with a bounded text preview."""

import argparse
from collections import Counter
import os
from pathlib import Path
import re
import sys


SCAN_BYTES = 4 * 1024 * 1024
ANSI = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)"
    r"|(?:\x1b[P\^_X]|[\x90\x98\x9e\x9f])[^\x1b\x9c]*(?:\x1b\\|\x9c|$)"
    r"|\x1b[ -/]*[@-Z\\-_]"
)
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
PRIVATE_KEY_BEGIN = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")
PRIVATE_KEY_END = re.compile(r"-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----")
HEADER = re.compile(r"(?i)\b((?:proxy-)?authorization|(?:set-)?cookie)[\"']?\s*[:=]\s*.*")
ASSIGNMENT = re.compile(
    r"(?i)(?<![a-z0-9])(password|passwd|passphrase|secret|client[-_]?secret|session[-_]?id|"
    r"api[-_]?key|access[-_]?token|refresh[-_]?token|auth[-_]?token|"
    r"github[-_]?token|openai[-_]?api[-_]?key|aws[-_]?secret[-_]?access[-_]?key|"
    r"token)[\"']?\s*[:=]\s*"
    r"(?:\"(?:\\.|[^\"\\])*\"?|\'(?:\\.|[^\'\\])*\'?|[^\s,;}\]]+)"
)
URL_CREDENTIALS = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)[^/@\s]+@")
KNOWN_TOKEN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:proj-)?[A-Za-z0-9_\-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}|eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)\b"
)
BEARER = re.compile(r"(?i)\bbearer\s+[-._~+/=A-Za-z0-9]{8,}")
FAILURE = re.compile(
    r"(?i)(?:^|[\s\[\]:])(?:fatal|critical|fail|failed|failure|panic|segmentation fault)\b"
    r"|\b(?:timed? out|timeout exceeded|permission denied|"
    r"exit(?:ed with)? (?:code|status)\s*[:=]?\s*[1-9]\d*)\b"
    r"|\b(?:error\s*[:\]]|[A-Za-z]*(?:Error|Exception):|traceback\s*\()"
    r"|\b[1-9]\d*\s+(?:errors?|failures?)\b"
)
ZERO_FAILURE = re.compile(r"(?i)\b(?:0|no)\s+(?:errors?|failures?|failed)\b")
TRUNCATED = "[truncated: output and scan limits]"


def sanitize(lines):
    cleaned = []
    redactions = 0
    in_private_key = False
    for line in lines:
        line = CONTROL.sub("", ANSI.sub("", line)).strip()
        begin = PRIVATE_KEY_BEGIN.search(line)
        if in_private_key or begin:
            in_private_key = not PRIVATE_KEY_END.search(line, begin.end() if begin else 0)
            cleaned.append("[REDACTED PRIVATE KEY]")
            redactions += 1
            continue
        if not line:
            cleaned.append("")
            continue
        for pattern, replacement in (
            (HEADER, r"\1=[REDACTED]"),
            (ASSIGNMENT, r"\1=[REDACTED]"),
            (URL_CREDENTIALS, r"\1[REDACTED]@"),
            (KNOWN_TOKEN, "[REDACTED]"),
            (BEARER, "Bearer [REDACTED]"),
        ):
            line, count = pattern.subn(replacement, line)
            redactions += count
        cleaned.append(line)
    return cleaned, redactions


def summary(scanned, lines, shown, repeats, omitted, blank, clipped, redactions):
    return (
        f"Summary | scanned_bytes={scanned} lines={lines} shown={shown} repeats={repeats} "
        f"omitted={omitted} blank={blank} clipped={clipped} redactions={redactions}"
    )


def compact(source, limit):
    raw = source.read(SCAN_BYTES + 1)
    scan_limited = len(raw) > SCAN_BYTES
    raw = raw[:SCAN_BYTES]
    scanned = len(raw)
    if b"\x00" in raw:
        raise ValueError("Input must be a plain UTF-8 log.")
    if scan_limited and not raw.endswith(b"\n"):
        # A partial line can contain a partially read credential or an incomplete escape.
        raw = raw[:raw.rfind(b"\n") + 1]
    lines, redactions = sanitize(raw.decode("utf-8-sig", errors="replace").splitlines())
    counts = Counter(lines)
    blank = counts.pop("", 0)
    failures = {index for index, line in enumerate(lines) if FAILURE.search(ZERO_FAILURE.sub("", line))}
    context = {adjacent for index in failures for adjacent in (index - 1, index + 1)}
    representatives = {}
    for index, line in enumerate(lines):
        if not line:
            continue
        priority = 2 if index in failures else 1 if index in context else 0
        if line not in representatives or priority > representatives[line][0]:
            representatives[line] = priority, index

    total = len(lines)
    # Reserve enough room for both the summary and the longest possible marker.
    reserved = len(summary(scanned, total, total, total, total, total, total, redactions))
    budget = limit - reserved - len(TRUNCATED) - 2
    selected = []
    repeats = clipped = 0
    ordered = sorted(representatives, key=lambda line: (-representatives[line][0], representatives[line][1]))
    for line in ordered:
        priority, index = representatives[line]
        count = counts[line]
        prefix = f"{index + 1} | "
        suffix = f" [x{count}]" if count > 1 else ""
        width = min(500, budget - 1) - len(prefix) - len(suffix)
        if len(line) > width:
            if width < 24 or (selected and priority < 2 and budget <= 500):
                continue
            line = line[:width - 3] + "..."
            clipped += 1
        entry = prefix + line + suffix
        selected.append((index, entry))
        budget -= len(entry) + 1
        repeats += count - 1

    omitted = total - blank - len(selected) - repeats
    output = [entry for _, entry in sorted(selected)]
    if scan_limited and (omitted or clipped):
        output.append(TRUNCATED)
    elif scan_limited:
        output.append("[truncated: scan limit]")
    elif omitted or clipped:
        output.append("[truncated: output limit]")
    output.append(summary(scanned, total, len(selected), repeats, omitted, blank, clipped, redactions))
    return "\n".join(output) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", help="Local log path. Omit or pass - for piped stdin.")
    parser.add_argument("--chars", type=int, default=4000, help="Maximum output characters (256–100000).")
    args = parser.parse_args()
    if not 256 <= args.chars <= 100000:
        parser.error("--chars must be between 256 and 100000.")
    try:
        if args.path in (None, "-"):
            if sys.stdin.isatty():
                parser.error("Pipe input or supply a local log path.")
            output = compact(sys.stdin.buffer, args.chars)
        else:
            if args.path.startswith(("//", "\\\\")):
                parser.error("Use a local regular file.")
            candidate = Path(args.path).resolve(strict=True)
            if os.fspath(candidate).startswith(("//", "\\\\")) or not candidate.is_file():
                parser.error("Use a local regular file.")
            with candidate.open("rb") as source:
                output = compact(source, args.chars)
        sys.stdout.buffer.write(output.encode("utf-8"))
    except OSError:
        parser.exit(1, "Could not read the log or write the preview.\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
