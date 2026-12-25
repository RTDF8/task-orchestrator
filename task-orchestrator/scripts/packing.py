"""Reversible dictionaries for repeated text fields. No external tokenizer or model call."""
import json
import re
import string


CLOCK = re.compile(r"(\d{4}-\d\d-\d\d[T ])([0-2]\d):([0-5]\d):([0-5]\d)(Z|[+-]\d\d:\d\d|) (.+)", re.ASCII)
LABELS = string.ascii_uppercase + string.ascii_lowercase + string.digits


def unpack_log(packed):
    """An independent pass over only the serialized representation, including original line endings."""
    header, *body = packed.split("\n")
    meta = json.loads(header)
    text = []
    for index, row in enumerate(body, 1):
        number, clock, *codes = row.split(" ")
        if int(number) != index or len(clock) != 6 or not clock.isdigit() or len(codes) != meta["parts"]:
            raise ValueError("Invalid source position or field count.")
        stamp = meta["prefix"] + clock[:2] + ":" + clock[2:4] + ":" + clock[4:] + meta["zone"]
        fields = [meta["dictionary"][c] for c in codes]
        text.append(" ".join([stamp, *fields]))
    return meta["eol"].join(text) + (meta["eol"] if meta["trailing"] else "")


def partition(matrix):
    """Find contiguous phrases that minimize repeated cells plus the cost of their legend."""
    width, length = len(matrix[0]), len(matrix)
    if not 2 <= width <= 16 or any(len(row) != width for row in matrix):
        return None
    best = {0:(0, [])}
    for lo in range(width):
        if lo not in best:
            continue
        cost, phrases = best[lo]
        for hi in range(lo+1,width+1):
            values = [" ".join(row[lo:hi]) for row in matrix]
            vocab = dict.fromkeys(values)
            if len(vocab) > 40:
                break
            # One short label per line plus each phrase and its key once in the header.
            score = cost + length + sum(4 + len(v.encode())/3 for v in vocab)
            if hi not in best or score < best[hi][0]:
                best[hi] = (score, [*phrases, values])
    return best.get(width, (0, None))[1]


def pack_log(raw):
    """Only factor repeated timestamped messages, never discard records or fields."""
    if len(raw) < 8192 or "\x00" in raw:
        return None
    eol = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.removesuffix(eol).split(eol)
    if not 64 <= len(lines) <= 5000 or any(len(line) > 2048 for line in lines):
        return None
    times, matrix = [], []
    prefix = zone = None
    for line in lines:
        match = CLOCK.fullmatch(line)
        if not match or "\r" in line or "\t" in line:
            return None
        day,h,m,s,suffix,body = match.groups()
        if prefix is not None and (day != prefix or suffix != zone):
            return None
        prefix, zone = day, suffix
        times.append(h+m+s)
        fields, sep, message = body.partition(" | ")
        row = fields.split(" ")
        if sep:
            row.append("| " + message)
        matrix.append(row)
    phrases = partition(matrix)
    if not phrases or len(phrases)>6:
        return None
    legend, columns = {}, []
    for phrase in phrases:
        keys = {}
        for v in phrase:
            if v not in keys:
                if len(legend) >= len(LABELS):
                    return None
                label = LABELS[len(legend)]
                keys[v] = label
                legend[label] = v
        columns.append([keys[v] for v in phrase])
    header = dict(prefix=prefix, zone=zone, eol=eol, trailing=raw.endswith(eol),
                  parts=len(columns), dictionary=legend)
    rows = [" ".join((str(i), stamp, *codes)) for i,(stamp,*codes) in enumerate(zip(times,*columns),1)]
    packed = "\n".join([json.dumps(header, ensure_ascii=False, separators=(",",":")), *rows])
    if len(packed.encode()) < len(raw.encode())*0.65 and unpack_log(packed) == raw:
        return packed
    return None


LOG_GUIDE = ("Lossless event log. First line is a legend, not a record. Each row is original 1-based "
             "line number, HHMMSS, then case-sensitive dictionary codes. Reconstruct as prefix + HH:MM:SS "
             "+ zone, then each dictionary phrase separated by one space. Preserve the row numbers.")


def pack_table(keys, matrix):
    """Unquoted TSV for records with consistent types and no ambiguous whitespace."""
    if any(not isinstance(k, str) or not re.fullmatch(r"[\w.-]{1,80}", k) for k in keys):
        return None
    labels = {str:"string", int:"integer", bool:"boolean"}
    types = [type(x) for x in matrix[0]]
    if any(t not in labels for t in types):
        return None
    rows = []
    for row in matrix:
        fields = []
        for value,kind in zip(row, types, strict=True):
            if type(value) != kind:
                return None
            if kind is str:
                if (not value or value != value.strip() or "\t" in value or len(value.splitlines()) != 1
                        or len(value) > 200 or "\0" in value):
                    return None
                fields.append(value)
            else:
                fields.append(json.dumps(value))
        rows.append("\t".join(fields))
    header = dict(zip(keys, (labels[t] for t in types)))
    packed = "\n".join([json.dumps(header, separators=(",",":"), ensure_ascii=False), *rows])
    if unpack_table(packed) == [dict(zip(keys,row,strict=True)) for row in matrix]:
        return packed
    return None


def unpack_table(text):
    header, *rows = text.split("\n")
    fields = json.loads(header)
    result = []
    for line in rows:
        rec = {}
        for (key, kind), cell in zip(fields.items(), line.split("\t"), strict=True):
            rec[key] = cell if kind == "string" else json.loads(cell)
        result.append(rec)
    return result


TABLE_GUIDE = ("Original ordered JSON records. Header maps columns to original types, followed by "
               "one unquoted tab-separated row per record in header order. Strings are literal.")
