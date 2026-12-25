"""Sum numeric columns by exact keys in local CSV, TSV or XLSX. Fail closed on ambiguous data."""
import argparse
from collections import defaultdict
import csv
from decimal import Decimal as D, localcontext
import json
from pathlib import Path
import re
import sys


def rows(path, args):
    if path.suffix.lower()==".xlsx":
        import openpyxl
        book=openpyxl.load_workbook(path,read_only=True,data_only=False,keep_links=False)
        try:
            if not args.sheet and len(book.sheetnames)!=1:
                raise ValueError("Select --sheet explicitly from "+str(book.sheetnames[:15]))
            tab=book[args.sheet] if args.sheet else book.active
            for row in tab.iter_rows():
                yield tuple(c.value if c.data_type not in {"f","e"} else BAD for c in row)
        finally:
            book.close()
    elif path.suffix.lower() in {".tsv",".csv"}:
        delim=args.delimiter or ("\t" if path.suffix.lower()==".tsv" else ",")
        with path.open(encoding=args.encoding,newline="") as src:
            yield from csv.reader(src,delimiter=delim,strict=True)
    else:
        raise ValueError("Use CSV, TSV or XLSX.")


BAD=object()


def number(value, decimal):
    if isinstance(value,str):
        s=value.strip()
        if decimal==",":s=s.replace(",",".") if "." not in s else "invalid"
    else:
        s=str(value)
    if not re.fullmatch(r"[+-]?[0-9]{1,28}(\.[0-9]{1,18})?",s):
        raise ValueError("Missing or ambiguous number, formula or error in selected columns.")
    return D(s)


def aggregate(stream,args):
    names=next(stream,None)
    if not names or BAD in names:
        raise ValueError("No usable header.")
    names=[str(k).strip() if k is not None else "" for k in names]
    requested=args.by+args.sums+args.once
    if len(set(requested))!=len(requested):
        raise ValueError("A column cannot be used in more than one rule.")
    if any(not col or names.count(col)!=1 for col in requested):
        raise ValueError("Expected unique exact headers. Found "+str(names[:24]))
    keys=[names.index(col) for col in args.by]
    vals=[names.index(col) for col in args.sums]
    constant=[names.index(col) for col in args.once]
    per_key={}
    results=defaultdict(lambda:[0]+[D(0)]*len(vals))
    totals=[D(0)]*len(vals)
    count=0
    blank=0
    with localcontext() as ctx:
        ctx.prec=64
        for rownum,row in enumerate(stream,2):
            if all(x is None or x=="" for x in row):
                blank+=1
                continue
            if len(row)!=len(names) or any(row[i] in (None,BAD) or not str(row[i]).strip() for i in keys):
                raise ValueError(f"Bad row width, blank key or unsupported formula at row {rownum}")
            key=tuple(str(row[i]) for i in keys)
            bucket=results[key]
            if len(results)>100000:
                raise ValueError("Too many distinct keys. Aggregate at the source.")
            bucket[0]+=1
            count+=1
            for n,idx in enumerate(vals):
                try:
                    v=number(row[idx],args.decimal)
                except ValueError as exc:
                    raise ValueError(f"Row {rownum}, column {names[idx]}. {exc}") from exc
                totals[n]+=v
                bucket[n+1]+=v
            if constant:
                fixed=tuple(number(row[i],args.decimal) for i in constant)
                if per_key.setdefault(key,fixed)!=fixed:
                    raise ValueError(f"Different values in --once columns at row {rownum}. Check grouping keys.")
        once_totals=[sum(row[k] for row in per_key.values()) for k in range(len(constant))]
        if not count:
            raise ValueError("No data rows.")
        if any(sum(b[k+1] for b in results.values())!=v for k,v in enumerate(totals)):
            raise ValueError("Group totals do not reconcile.")
    def amounts(row):
        return {k:str(v) for k,v in zip(args.sums,row)}
    groups=[dict(key=dict(zip(args.by,key)),rows=b[0],sums=amounts(b[1:]))
            for key,b in sorted(results.items())[:args.limit]]
    result=dict(rows=count,empty_rows=blank,totals=amounts(totals),group_count=len(results),
                partial_groups=len(results)>args.limit,groups=groups)
    if constant:
        result["once_per_group_totals"]=dict(zip(args.once,map(str,once_totals)))
        for item in groups:
            key=tuple(item["key"][col] for col in args.by)
            item["once"]=dict(zip(args.once,map(str,per_key[key])))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--by",nargs="+",default=[])
    parser.add_argument("--sum",dest="sums",nargs="+",default=[])
    parser.add_argument("--once",nargs="+",default=[],help="Count these numeric fields once per group, requiring equal values on all rows.")
    parser.add_argument("--sheet")
    parser.add_argument("--delimiter")
    parser.add_argument("--decimal",choices=[".",","],default=".")
    parser.add_argument("--encoding",default="utf-8-sig")
    parser.add_argument("--limit",type=int,default=20,choices=range(1,101),metavar="1..100")
    args=parser.parse_args()
    if not args.sums and not args.once:
        parser.error("Provide --sum or --once.")
    if args.once and not args.by:
        parser.error("Explicit --by keys required for --once.")
    file=Path(args.file).resolve(strict=True)
    if not file.is_file() or str(file).startswith(("//","\\\\")):
        parser.error("Use a regular local file.")
    stream=rows(file,args)
    try:
        result=aggregate(stream,args)
    finally:
        stream.close()
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except Exception as e:
        sys.exit(f"Aggregation failed: {type(e).__name__}: {str(e)[:320]}")
