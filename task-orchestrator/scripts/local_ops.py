"""Exact, read-only operations. Unknown or ambiguous requests always abstain."""
from collections import Counter
import csv
from decimal import Decimal, localcontext
import io
import json
import re
from pathlib import Path
import runpy

PACK = runpy.run_path(str(Path(__file__).with_name("packing.py")))


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key.")
    return obj


def reject(value):
    raise ValueError("Unsupported numeric literal.")


def parse(text):
    return json.loads(text, object_pairs_hook=unique, parse_constant=reject, parse_float=Decimal)


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def value_text(value):
    # Keep exact decimal numbers, including trailing zeros and exponents.
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return "[" + ",".join(value_text(x) for x in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(encode(k) + ":" + value_text(v) for k, v in value.items()) + "}"
    return encode(value)


def pointer(value, path):
    if not path.startswith("/") or re.search(r"~(?![01])", path):
        raise ValueError("Invalid pointer.")
    for raw in path[1:].split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict):
            value = value[key]
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", key):
            value = value[int(key)]
        else:
            raise ValueError("Missing or invalid array index.")
    return value


def table(text):
    # A strict rectangular UTF-8 CSV with a header. No dialect inference.
    rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    if len(rows) < 2:
        raise ValueError("Empty table.")
    header, *body = rows
    if (len(header) != len(set(header)) or any(not h or h.strip() != h for h in header)
            or any(len(row) != len(header) for row in body)):
        raise ValueError("Ambiguous table.")
    return header, body


def aggregate(op, column, text):
    header, rows = table(text)
    if op == "rows":
        return str(len(rows))
    index = header.index(column)
    values = [row[index] for row in rows]
    if any(not x or x.strip() != x for x in values):
        raise ValueError("Missing or padded value.")
    if op in ("distinct", "histogram"):
        counts = Counter(values)
        if sum(counts.values()) != len(rows) or len(counts) != len(set(values)):
            raise ValueError("Inconsistent counts.")
        return str(len(counts)) if op == "distinct" else encode(dict(sorted(counts.items())))
    if not all(re.fullmatch(r"-?[0-9]{1,32}(?:\.[0-9]{1,12})?", x) for x in values):
        raise ValueError("Expected unformatted decimal numbers.")
    numbers = [Decimal(x) for x in values]
    with localcontext() as ctx:
        # Source size is bounded. Even a column of maximum-length decimals fits.
        ctx.prec = 64
        if op == "sum":
            result = sum(numbers, Decimal(0))
            check = sum(int(x.replace(".", "")) * 10**(12 - len(x.partition(".")[2])) for x in values)
            if result * 10**12 != check:
                raise ValueError("Sum does not reconcile.")
        else:
            result = min(numbers) if op == "min" else max(numbers)
            if result not in numbers or any((x < result if op == "min" else x > result) for x in numbers):
                raise ValueError("Extremum does not reconcile.")
        return format(result, "f") if result else "0"


# The entire request must match. Never parse extra conditions, filenames or filters from a partial hit.
NUMBER = r"(?:[.?]?\s+(?:Return only the number|Answer with just the number|Только число|Верни только число))?[.!?]?"
FIELD = r'["«`]([^"»«`\r\n]{1,128})["»`]'
CSV_OPS = {
    "rows": r"(?:Count the data rows in (?:this |the )?CSV|Сколько строк данных в CSV без заголовка)",
    "distinct": r"(?:Count (?:the )?(?:distinct|unique) values in (?:CSV |the )?column|How many distinct values are in column|Сколько уникальных значений в столбце|Посчитай уникальные значения в столбце)",
    "sum": r"(?:Sum (?:the values in )?(?:CSV |the )?column|What is the sum of column|Посчитай сумму (?:значений )?в столбце|Просуммируй столбец)",
    "min": r"(?:Find the minimum in column|Найди минимум в столбце)",
    "max": r"(?:Find the maximum in column|Найди максимум в столбце)",
    "histogram": r"(?:Return counts by column|Верни количество строк по столбцу)",
}
ARRAY = r"(?: as a JSON array| в виде JSON-массива)[.]?"


def local(prompt, sources):
    """Return a checked answer or None. Never coerce a file into another format."""
    if len(sources) != 1 or len(prompt) > 1024:
        return None
    src = sources[0]
    name, text = src["name"].lower(), src["text"]
    q = prompt.strip()
    if any(x in q for x in ("\n", "\r", "\0")):
        return None
    def match(pattern):
        m = re.fullmatch(pattern, q, re.IGNORECASE)
        if m and m.lastindex:
            opening, closing = q[m.start(1) - 1], q[m.end(1)]
            if closing != ("»" if opening == "«" else opening):
                return None
        return m
    try:
        if name.endswith(".csv"):
            for op, pat in CSV_OPS.items():
                suffix = r"(?: as a JSON object| в виде JSON-объекта)[.]?" if op == "histogram" else NUMBER
                m = match(pat + ("" if op == "rows" else " " + FIELD) + suffix)
                if m:
                    return "csv." + op, aggregate(op, m[1] if op != "rows" else None, text)
        if name.endswith(".json"):
            m = match(r"(?:Return (?:only )?the (?:JSON )?value at (?:JSON )?pointer|Верни (?:только )?значение по JSON Pointer) "
                      + FIELD + r"(?: as JSON| в формате JSON)[.]?")
            if m:
                value = pointer(parse(text), m[1])
                result = value_text(value)
                if parse(result) == value:
                    return "json.pointer", result
        m = match(r"(?:Return (?:the )?1-based line numbers containing (?:the )?literal|Верни номера строк с единицы с подстрокой) "
                  + FIELD + ARRAY)
        if m:
            needle = m[1]
            lines = io.StringIO(text, newline=None).readlines()
            found = [i for i, line in enumerate(lines, 1) if needle in line]
            if len(found) == sum(line.find(needle) >= 0 for line in lines):
                return "text.line_numbers", encode(found)
        m = match(r"(?:Return (?:the )?lines containing (?:the )?literal|Верни строки с подстрокой) " + FIELD + ARRAY)
        if m:
            return "text.lines", encode([x.removesuffix("\n") for x in io.StringIO(text, newline=None) if m[1] in x])
        if match(r"(?:Return unique lines in first-seen order|Верни уникальные строки в порядке появления)" + ARRAY):
            return "text.distinct", encode(list(dict.fromkeys(x.removesuffix("\n") for x in io.StringIO(text, newline=None))))
    except (ValueError, KeyError, IndexError, TypeError, RecursionError, csv.Error, ArithmeticError):
        return None
    return None


def compact(prompt, source):
    """Factor repeated JSON object keys into a table only on an exact structural round trip."""
    raw, name = source["text"], source["name"].lower()
    if name.endswith((".log",".txt")) and not re.search(
            r"\b(raw|bytes?|characters?|whitespace|regex|offsets?|verbatim|hash|patch|diff)\b|байт|символ|отступ|дослов|форматир", prompt, re.I):
        packed = PACK["pack_log"](raw)
        return dict(source, text=packed, representation=PACK["LOG_GUIDE"]) if packed else source
    sensitive = (r"\b(lines?|bytes?|characters?|offsets?|spacing|indentation|whitespace|raw|verbatim|"
                 r"exact text|quotes?|patch|diff|hash|regex)\b|строк|байт|символ|отступ|дослов|форматир|цитат")
    if len(raw) < 4096 or not name.endswith((".json", ".jsonl", ".ndjson")) or re.search(sensitive, prompt, re.I):
        return source
    try:
        is_array = name.endswith(".json")
        rows = parse(raw) if is_array else [parse(line) for line in raw.splitlines()]
        if not isinstance(rows, list) or not 12 <= len(rows) <= 5000 or not isinstance(rows[0], dict):
            return source
        keys = list(rows[0])
        if not 2 <= len(keys) <= 40 or not all(isinstance(r, dict) and list(r) == keys for r in rows):
            return source
        matrix = [list(r.values()) for r in rows]
        if encode([dict(zip(keys, row)) for row in matrix]) != encode(rows):
            return source
        packed = encode({"columns": keys, "rows": matrix})
        if len(raw) >= 8192:
            tsv = PACK["pack_table"](keys, matrix)
            if tsv and len(tsv.encode()) < min(len(raw.encode()) * 0.8, len(packed.encode()) * 0.90):
                return dict(source, text=tsv, representation=PACK["TABLE_GUIDE"])
        if len(packed.encode()) < len(raw.encode()) * 0.8:
            return dict(source, text=packed, representation="Same ordered JSON records. Zip columns with each row.")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        pass
    return source
