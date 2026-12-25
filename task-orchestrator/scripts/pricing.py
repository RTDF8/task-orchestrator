"""Codex Standard rates. The optional local cache contains only public prices."""
import argparse
import datetime as dt
import html
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import urllib.request
from decimal import Decimal as D

URL = "https://learn.chatgpt.com/docs/pricing.md"
SNAPSHOT = Path(__file__).with_name("standard.json")
KEYS = ("input_tokens", "cached_input_tokens", "output_tokens")
ZERO = (0, 0, 0)


def parse_rates(page):
    table = next((t for t in re.findall(r"<table\b[^>]*>.*?</table>", page, re.I | re.S)
                  if "Credits per 1M tokens" in t), "")
    def cells(row, tag):
        parts = re.findall(r"<" + tag + r"\b[^>]*>(.*?)</" + tag + ">", row, re.I | re.S)
        return [" ".join(html.unescape(re.sub(r"<[^>]*>", "", p)).split()) for p in parts]
    if [v.lower() for v in cells(table, "th")] != [
            "credits per 1m tokens", "input tokens", "cached input tokens", "output tokens"]:
        raise ValueError("Unrecognized Standard credit table. Review the official rate card.")
    rates = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.I | re.S):
        data = cells(row, "td")
        if not data or not re.fullmatch(r"GPT-\d+(?:\.\d+)? [A-Za-z]+", data[0]):
            continue
        model = data[0].lower().replace(" ", "-")
        if len(data) != 4 or model in rates:
            raise ValueError("Ambiguous rate: " + model)
        values = []
        for field in data[1:]:
            m = re.fullmatch(r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))? credits?", field)
            if not m:
                raise ValueError("Unrecognized credit value for " + model)
            values.append(str(D(field.split()[0].replace(",", ""))))
        rates[model] = values
    if not rates:
        raise ValueError("No matching model rates.")
    return rates



PUBLIC_CACHE = Path(os.environ.get("LOCALAPPDATA") or Path.home()/".cache")/"codex-task-orchestrator"/"standard.json"


def stored(file):
    doc=json.loads(file.read_text(encoding="utf-8"))
    if doc.get("source") != URL or not doc.get("rates"):
        raise ValueError("Invalid source or missing rates")
    for model, rates in doc["rates"].items():
        if not re.fullmatch(r"gpt-\d+(?:\.\d+)?-[a-z]+",model) or len(rates)!=3:
            raise ValueError("Unrecognised stored model")
        if not all(D(v).is_finite() and D(v)>0 for v in rates):
            raise ValueError("Invalid stored price")
    return doc


def rate_card(offline=False, refresh=False):
    if offline and refresh:
        raise ValueError("Choose either --offline or --refresh.")
    if offline:
        doc=stored(SNAPSHOT)
        return doc["rates"], "bundled "+doc["date"]+" (offline)"
    today=str(dt.datetime.now(dt.timezone.utc).date())
    if not refresh and PUBLIC_CACHE.is_file():
        try:
            doc=stored(PUBLIC_CACHE)
            if doc["date"]==today:
                return doc["rates"], "public rate cache "+today
        except (OSError,ValueError,TypeError,KeyError,ArithmeticError,AttributeError):
            pass
    request=urllib.request.Request(URL, headers={"User-Agent":"codex-task-orchestrator/3"})
    with urllib.request.urlopen(request,timeout=12) as res:
        rates=parse_rates(res.read(2_000_000).decode("utf-8"))
    try:
        PUBLIC_CACHE.parent.mkdir(exist_ok=True,parents=True)
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=PUBLIC_CACHE.parent,
                                         delete=False,suffix=".tmp") as f:
            json.dump({"source":URL,"date":today,"rates":rates}, f, ensure_ascii=True)
        os.replace(f.name,PUBLIC_CACHE)
    except OSError:
        pass
    return rates,"live "+today


def totals(values):
    return tuple(sum(t) for t in zip(ZERO, *values))


def checked(row):
    i, c, o = row
    if any(type(n) is not int or n < 0 for n in row) or c > i:
        raise ValueError("Expected 0 <= cached <= input and nonnegative output.")
    return row


def credits(usage, rates, replay=0):
    i, c, o = checked(usage)
    if not 0 <= replay <= c:
        raise ValueError("Replay must be between zero and cached input.")
    a, b, d = map(D, rates)
    return ((i - c + replay) * a + (c - replay) * b + o * d) / D(1_000_000)
