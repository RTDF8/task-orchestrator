"""Codex Standard rates. The optional local cache contains only public prices."""
import datetime as dt
import html
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.request
from decimal import Decimal as D
from xml.etree import ElementTree

URL = "https://learn.chatgpt.com/docs/pricing.md"
SNAPSHOT = Path(__file__).with_name("standard.json")
KEYS = ("input_tokens", "cached_input_tokens", "output_tokens")
ZERO = (0, 0, 0)
PUBLIC_CACHE = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "codex-task-orchestrator" / "standard.json"

HEADERS = ("credits per 1m tokens", "input tokens", "cached input tokens", "output tokens")
VERSION = r"[0-9]+(?:\.[0-9]+)*"
MODEL = re.compile(rf"gpt-{VERSION}[ -][a-z]+[a-z0-9]*(?:[ -][a-z0-9]+)*", re.I | re.ASCII)
MODEL_PREFIX = re.compile(r"gpt-[0-9]", re.I | re.ASCII)
ROSALIND = re.compile(rf"gpt-{VERSION}[ -]rosalind\b", re.I | re.ASCII)
PRICE = re.compile(r"((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?) credits?")
STORED_PRICE = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def _cell_text(cell):
    return " ".join("".join(cell.itertext()).split())


def parse_rates(page):
    """Read the Standard Codex credit table as model IDs mapped to three decimal strings."""
    headings = list(re.finditer(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*$", page, re.M))
    sections = [heading for heading in headings if heading[2].casefold() == "token rates"]
    if len(sections) > 1:
        raise ValueError("Multiple token rates sections. Review the official rate card.")
    if sections:
        section = sections[0]
        end = next((heading.start() for heading in headings
                    if heading.start() > section.start() and len(heading[1]) <= len(section[1])), len(page))
        page = page[section.end():end]
    elif headings:
        raise ValueError("Missing token rates section. Review the official rate card.")

    tables = re.findall(r"<table\b[^>]*>.*?</table\s*>", page, re.I | re.S)
    candidates = []
    for markup in tables:
        if not re.search(r"credits\s+per\s+1m\s+tokens", html.unescape(markup), re.I):
            continue
        # Convert HTML entities while keeping ampersands and angle brackets escaped for XML.
        markup = re.sub(r"&[A-Za-z][A-Za-z0-9]+;",
                        lambda match: html.escape(html.unescape(match[0])), markup)
        try:
            table = ElementTree.fromstring(markup)
        except ElementTree.ParseError as exc:
            raise ValueError("Malformed Standard credit table. Review the official rate card.") from exc
        for element in table.iter():
            element.tag = element.tag.lower()
        headers = tuple(_cell_text(cell).casefold() for cell in table.iter("th"))
        if headers == HEADERS:
            candidates.append(table)
    if len(candidates) != 1:
        raise ValueError("Expected one Standard credit table. Review the official rate card.")

    table = candidates[0]
    for body in table.findall("tbody"):
        if any(row.tag != "tr" for row in body):
            raise ValueError("Malformed body in Standard credit table.")
    rows = table.findall("tbody/tr") + table.findall("tr")
    rates = {}
    for row in rows:
        if tuple(_cell_text(cell).casefold() for cell in row) == HEADERS and all(cell.tag == "th" for cell in row):
            continue
        if len(row) != 4 or any(
            cell.tag != "td" or {"colspan", "rowspan"}.intersection(attr.lower() for attr in cell.attrib)
            for cell in row
        ):
            raise ValueError("Malformed row in Standard credit table.")
        name, *data = map(_cell_text, row)
        if not name or not all(data):
            raise ValueError("Empty cell in Standard credit table.")
        # The source also lists Daybreak, image generation and Rosalind research products.
        if not MODEL_PREFIX.match(name) or ROSALIND.match(name):
            continue
        if not MODEL.fullmatch(name):
            raise ValueError("Unrecognized Codex Standard model: " + name)
        model = name.lower().replace(" ", "-")
        if model in rates:
            raise ValueError("Duplicate Codex Standard model: " + model)
        values = []
        for field in data:
            match = PRICE.fullmatch(field)
            if not match:
                raise ValueError("Unrecognized credit value for " + model)
            value = D(match[1].replace(",", ""))
            if value <= 0:
                raise ValueError("Expected a positive credit value for " + model)
            values.append(format(value, "f"))
        rates[model] = values
    if not rates:
        raise ValueError("No matching model rates.")
    return rates


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate entry in stored prices: " + key)
        result[key] = value
    return result


def stored(file):
    doc = json.loads(file.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    if not isinstance(doc, dict) or doc.get("source") != URL or not doc.get("rates"):
        raise ValueError("Invalid source or missing rates")
    date = doc.get("date")
    if not isinstance(date, str) or dt.date.fromisoformat(date).isoformat() != date:
        raise ValueError("Invalid stored date")
    if not isinstance(doc["rates"], dict):
        raise ValueError("Expected a mapping of model rates")
    for model, rates in doc["rates"].items():
        if not MODEL.fullmatch(model) or model.lower() != model or " " in model or ROSALIND.match(model):
            raise ValueError("Unrecognized stored model: " + model)
        if not isinstance(rates, list) or len(rates) != len(KEYS):
            raise ValueError("Expected three stored rates for " + model)
        if not all(isinstance(value, str) and STORED_PRICE.fullmatch(value) and D(value) > 0
                   for value in rates):
            raise ValueError("Invalid stored price")
    return doc


def fetch_rates():
    """Fetch only the published Standard credit rates, without using or writing a cache."""
    request = urllib.request.Request(URL, headers={"User-Agent": "codex-task-orchestrator/3"})
    limit = 2_000_000
    with urllib.request.urlopen(request, timeout=12) as res:
        page = res.read(limit + 1)
    if len(page) > limit:
        raise ValueError("Official pricing page exceeds the download limit.")
    return parse_rates(page.decode("utf-8"))


def write_card(file, date, rates):
    """Replace a rate file atomically and remove temporary files on failure."""
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=file.parent,
                                         delete=False, suffix=".tmp") as handle:
            temp = Path(handle.name)
            json.dump({"date": date, "source": URL, "rates": rates}, handle, indent=2)
            handle.write("\n")
        os.replace(temp, file)
        temp = None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def rate_card(offline=False, refresh=False):
    if offline and refresh:
        raise ValueError("Choose either --offline or --refresh.")
    if offline:
        doc = stored(SNAPSHOT)
        return doc["rates"], f"bundled {doc['date']} (offline)"
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    if not refresh and PUBLIC_CACHE.is_file():
        try:
            doc = stored(PUBLIC_CACHE)
            if doc["date"] == today:
                return doc["rates"], f"public rate cache {today}"
        except (OSError, ValueError):
            pass
    rates = fetch_rates()
    try:
        PUBLIC_CACHE.parent.mkdir(exist_ok=True, parents=True)
        write_card(PUBLIC_CACHE, today, rates)
    except OSError:
        pass
    return rates, f"live {today}"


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
