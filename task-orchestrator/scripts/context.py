"""Read local text or supported documents. Print only bounded excerpts. No persistent index."""
import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys
import zipfile

OFFICE={".pdf",".docx",".pptx",".xlsx",".xls"}
TEXT={".csv",".tsv",".txt",".jsonl",".ndjson",".json",".md",".log",".xml",".sql",
      ".toml",".yaml",".yml",".py",".js",".ts",".html",".css",".tsx",".jsx",".rst"}
MAX_SOURCE=128*1024*1024


def block_network(event, args):
    if event in {"socket.connect","socket.getaddrinfo","socket.sendto"}:
        raise PermissionError("Network disabled in local document reader")


def local_file(raw):
    if str(raw).startswith(("//", "\\\\")) or "://" in str(raw):
        raise ValueError("Local files only.")
    file=Path(raw).resolve(strict=True)
    if not file.is_file() or str(file).startswith(("//","\\\\")):
        raise ValueError("Expected a regular local file.")
    if file.stat().st_size>MAX_SOURCE:
        raise ValueError("File exceeds the in-memory limit. Filter or split it first.")
    return file


def text_of(file,encoding):
    ext=file.suffix.lower()
    if ext in TEXT:
        return file.read_text(encoding=encoding),"source"
    if ext not in OFFICE:
        raise ValueError("Unsupported format. Use a specific document tool.")
    if zipfile.is_zipfile(file):
        with zipfile.ZipFile(file) as z:
            if sum(f.file_size for f in z.infolist())>256*1024*1024:
                raise ValueError("Expanded document too large. Extract a subset.")
    from markitdown import MarkItDown,StreamInfo
    converter=MarkItDown(enable_plugins=False)
    with file.open("rb") as stream:
        result=converter.convert_stream(stream,stream_info=StreamInfo(extension=ext,filename=file.name))
    return result.text_content or "", "converted Markdown"


def blocks(text):
    # Small overlapping windows make a hit traceable even for single-line exports.
    start=0
    line=1
    while start < len(text):
        end=min(start+1800,len(text))
        yield line,line+text.count("\n",start,end),text[start:end]
        if end==len(text):
            break
        nxt=end-160
        line+=text.count("\n",start,nxt)
        start=nxt


def excerpt(text,query,limit,budget):
    words=re.findall(r"\w+",query,flags=re.UNICODE)
    if not words:
        raise ValueError("Search needs a word or number.")
    db=sqlite3.connect(":memory:")
    try:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(a UNINDEXED,b UNINDEXED,body,tokenize='unicode61')")
        db.executemany("INSERT INTO docs VALUES(?,?,?)",blocks(text))
        match=" AND ".join('"'+w+'"*' for w in dict.fromkeys(words))
        count=db.execute("SELECT COUNT(*) FROM docs WHERE docs MATCH ?",(match,)).fetchone()[0]
        rows=db.execute("""SELECT a,b,snippet(docs,2,'','',' … ',44)
                            FROM docs WHERE docs MATCH ? ORDER BY rank LIMIT ?""",(match,limit))
        chosen=[]
        for a,b,content in rows:
            if budget<=0:break
            item=f"[{a}-{b}] {content.strip()}"
            chosen.append(item[:budget])
            budget-=len(chosen[-1])+1
        return count,chosen
    finally:
        db.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--find",metavar="WORDS")
    parser.add_argument("--chars",type=int,default=3000)
    parser.add_argument("--limit",type=int,default=5)
    parser.add_argument("--encoding",default="utf-8-sig")
    parser.add_argument("--save-md",help="Optional NEW .md file for converted Markdown only")
    args=parser.parse_args()
    if not 200<=args.chars<=24000 or not 1<=args.limit<=20:
        parser.error("Use --chars 200..24000 and --limit 1..20")
    sys.addaudithook(block_network)
    path=local_file(args.file)
    text,kind=text_of(path,args.encoding)
    if not text.strip():
        raise ValueError("No readable text. Check the original or use OCR.")
    if args.save_md:
        dest=Path(args.save_md).resolve()
        if kind=="source" or dest.suffix.lower()!=".md" or str(dest).startswith(("//","\\\\")):
            parser.error("--save-md requires a supported converted document and local .md destination")
        with dest.open("x",encoding="utf-8") as f:
            f.write(text)
    result=dict(file=path.name,lines_in=kind,characters=len(text),partial=True)
    if args.find:
        count,items=excerpt(text,args.find,args.limit,args.chars)
        result.update(matched_windows=count,excerpts=items)
    else:
        result.update(partial=len(text)>args.chars,preview=text[:args.chars])
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except Exception as e:
        sys.exit(f"Document read failed: {type(e).__name__}: {str(e)[:320]}")
