"""Run the local SEC monitor, or inspect its event journal."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import gzip
import hashlib
import json
import logging
from pathlib import Path
import re
import signal
import threading
import time
from zoneinfo import ZoneInfo

import extractor
from secsource import BASE_FORMS, SEC, SecClient
import store

LOG = logging.getLogger("sec_monitor")
EASTERN = ZoneInfo("America/New_York")
VERSION = hashlib.sha256(Path(extractor.__file__).read_bytes()).hexdigest()[:12]

def poll(db, client, form):
    started = store.now()
    key = f"feed_initialized:{form}"
    known = {r[0] for r in db.execute("SELECT accession FROM filings WHERE form IN (?,?) ORDER BY filed_date DESC LIMIT 3000",(form,form+"/A"))}
    initial = db.execute("SELECT 1 FROM checkpoints WHERE key=?", (key,)).fetchone() is None
    try:
        batch = client.discover(form,known,max_pages=1 if initial else 5)
        store.record_discovery(db,batch,form,started,"bootstrap" if initial else "poll")
        with db:
            db.execute("INSERT OR REPLACE INTO checkpoints VALUES(?,?)",(key,store.now()))
    except Exception as exc:
        store.record_discovery(db,[],form,started,"poll",str(exc))
        LOG.warning("%s feed: %s",form,exc)

def reconcile(db, client):
    """Reconcile published daily indexes, resuming across weekends, holidays and outages."""
    started = store.now()
    today = datetime.now(EASTERN).date()
    last = db.execute("SELECT value FROM checkpoints WHERE key='daily_date'").fetchone()
    cursor = datetime.fromisoformat(last[0]).date() if last else today - timedelta(days=7)
    q = (cursor.month-1)//3
    year = cursor.year
    dates = []
    try:
        while (year,q) <= (today.year,(today.month-1)//3):
            listing= json.loads(client.get(f"{SEC}/Archives/edgar/daily-index/{year}/QTR{q+1}/index.json"))
            for item in listing["directory"]["item"]:
                match = re.fullmatch(r"master\.(\d{8})\.idx",item["name"])
                if match:
                    day = datetime.strptime(match[1],"%Y%m%d").date()
                    if cursor < day < today:
                        dates.append(day)
            q += 1
            if q == 4:
                year,q = year+1,0
        dates = sorted(set(dates))
        # Start at the last completed SEC filing day. Thereafter, process every missing day.
        if not last:
            dates = dates[-1:]
        for day in dates:
            rows = client.daily_index(day)
            store.record_discovery(db,rows,"daily:"+day.isoformat(),started,"reconciliation")
            with db:
                db.execute("INSERT OR REPLACE INTO checkpoints VALUES('daily_date',?)",(day.isoformat(),))
        return True
    except Exception as exc:
        store.record_discovery(db,[],"daily-index",started,"reconciliation",str(exc))
        LOG.warning("daily index: %s",exc)
        return False

def parse_target(db, target, client):
    row = db.execute("""SELECT id,raw_gzip FROM documents WHERE accession=? AND url=? ORDER BY id DESC LIMIT 1""",
                     (target["accession"],target["url"])).fetchone()
    if row and not target["refresh_pending"]:
        docid,body = row["id"],gzip.decompress(row["raw_gzip"])
    else:
        body = client.get(target["url"])
        received = store.now()
        with db:
            docid = store.archive(db,target["accession"],target["url"],target["type"],body,received)
    try:
        if not target["url"].lower().split("?")[0].endswith((".htm",".html",".txt")):
            with db:
                db.execute("UPDATE targets SET state='archived_only',retry_after=NULL,last_error=NULL,refresh_pending=0 WHERE id=?",(target["id"],))
            return
        guesses = extractor.extract(body)
        store.parsed(db,docid,guesses,VERSION)
    except Exception as exc:
        with db:
            db.execute("UPDATE documents SET parse_error=? WHERE id=?",(str(exc)[:450],docid))
        raise
    with db:
        db.execute("UPDATE targets SET state='done',retry_after=NULL,last_error=NULL,refresh_pending=0 WHERE id=?",(target["id"],))

def work(db,client):
    filing = db.execute("""SELECT * FROM filings WHERE index_state IN ('queued','retry')
                           AND (retry_after IS NULL OR retry_after<=?)
                           ORDER BY CASE WHEN form IN ('8-K','8-K/A','6-K','6-K/A') THEN 0 ELSE 1 END,
                           filed_date DESC, COALESCE(source_updated_at,'') DESC, accession LIMIT 1""",(store.now(),)).fetchone()
    if filing:
        try:
            store.index_received(db,filing,client.filing_documents(filing["index_url"],filing["form"]))
        except Exception as exc:
            store.failed(db,"filings",filing["accession"],filing["attempts"],exc)
    target = db.execute("""SELECT t.* FROM targets t JOIN filings f USING(accession)
       WHERE t.state IN ('queued','retry') AND (t.retry_after IS NULL OR t.retry_after<=?)
       ORDER BY f.filed_date DESC,COALESCE(f.source_updated_at,'') DESC,
       CASE WHEN t.type LIKE 'EX%' THEN 0 ELSE 1 END,t.id LIMIT 1""",(store.now(),)).fetchone()
    if target:
        try:
            parse_target(db,target,client)
        except Exception as exc:
            store.failed(db,"targets",target["id"],target["attempts"],exc)
    return filing is not None or target is not None

def run(path,interval):
    with store.connect(path) as db:
        store.initialize(db)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig,lambda *_:stop.set())
    client = SecClient()
    def worker():
        db=store.connect(path)
        try:
            while not stop.is_set():
                try:
                    if client.cooldown_remaining > 0:
                        stop.wait(min(60,client.cooldown_remaining))
                    elif not work(db,client):
                        stop.wait(1)
                except Exception:
                    LOG.exception("worker loop failed")
                    stop.wait(10)
        finally:
            db.close()
    thread = threading.Thread(target=worker,name="document-worker",daemon=True)
    thread.start()
    db=store.connect(path)
    next_reconcile = 0.
    try:
        while not stop.is_set():
            started=time.monotonic()
            for form in BASE_FORMS:
                if not stop.is_set():
                    poll(db,client,form)
            if not stop.is_set() and time.monotonic()>=next_reconcile:
                ok = reconcile(db,client)
                next_reconcile = time.monotonic() + (3600 if ok else 600)
            stop.wait(max(1,interval-(time.monotonic()-started)))
    finally:
        db.close()
        stop.set()
        thread.join(timeout=25)

def reprocess(db):
    """Replay archived documents with this parser. Preserve earlier version outcomes."""
    n = 0
    ids = db.execute("""SELECT id FROM documents WHERE type!='INDEX' AND (url LIKE '%.htm' OR url LIKE '%.html' OR url LIKE '%.txt') AND
                         (parser_version IS NULL OR parser_version != ?) ORDER BY id""",(VERSION,)).fetchall()
    for key in ids:
        row = db.execute("SELECT id,raw_gzip FROM documents WHERE id=?",(key[0],)).fetchone()
        try:
            store.parsed(db,row["id"],extractor.extract(gzip.decompress(row["raw_gzip"])),VERSION)
            n += 1
        except Exception as e:
            with db:
                db.execute("UPDATE documents SET parse_error=? WHERE id=?",(str(e)[:450],row["id"]))
    return n

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run","status","reprocess","guidance","latest"])
    parser.add_argument("--db",type=Path,default=store.DEFAULT_DB)
    parser.add_argument("--interval",type=int,default=60)
    parser.add_argument("--limit",type=int,default=10)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    if args.command=="run":
        run(args.db,max(15,args.interval))
    else:
        if not args.db.exists():
            parser.exit(1,"No database at "+str(args.db)+"\n")
        with store.connect(args.db) as db:
            if args.command == "reprocess":
                print("Documents replayed:",reprocess(db))
            elif args.command == "guidance":
                print(json.dumps(store.recent_guidance(db,max(1,args.limit)),indent=2,ensure_ascii=False))
            elif args.command == "latest":
                rows=db.execute("""SELECT f.company,f.form,f.accession,f.index_url,f.source_updated_at,f.accepted_at,
                    f.first_seen_at,f.acquisition,MIN(d.received_at) AS first_document_received_at,
                    MAX(d.parsed_at) AS last_document_parsed_at FROM filings f
                    LEFT JOIN documents d ON d.accession=f.accession AND d.type!='INDEX'
                    GROUP BY f.accession ORDER BY f.first_seen_at DESC,f.accession LIMIT ?""",(max(1,args.limit),))
                print(json.dumps([dict(r) for r in rows],indent=2,ensure_ascii=False))
            else:
                print(json.dumps(store.status(db),indent=2,ensure_ascii=False))
if __name__=="__main__":
    main()
