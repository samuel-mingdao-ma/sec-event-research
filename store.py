"""SQLite event journal. All observation clocks are actual UTC wall times."""
from __future__ import annotations

import gzip
import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_DB = Path.home() / "Library/Application Support/SECEventResearch/data/filings.sqlite3"

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def connect(path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=30000")
    return db

def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS filings (
      accession TEXT PRIMARY KEY, cik TEXT NOT NULL, form TEXT NOT NULL, company TEXT,
      index_url TEXT NOT NULL, filed_date TEXT, source_updated_at TEXT, accepted_at TEXT,
      first_seen_at TEXT NOT NULL, discovery_source TEXT NOT NULL, acquisition TEXT NOT NULL,
      index_state TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
      retry_after TEXT, last_error TEXT
    );
    CREATE TABLE IF NOT EXISTS filing_issuers (
      accession TEXT NOT NULL REFERENCES filings(accession), cik TEXT NOT NULL, name TEXT,
      PRIMARY KEY(accession,cik)
    );
    CREATE TABLE IF NOT EXISTS targets (
      id INTEGER PRIMARY KEY, accession TEXT NOT NULL REFERENCES filings(accession),
      url TEXT NOT NULL, type TEXT NOT NULL, filename TEXT, description TEXT,
      state TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
      retry_after TEXT, last_error TEXT, UNIQUE(accession,url)
    );
    CREATE TABLE IF NOT EXISTS documents (
      id INTEGER PRIMARY KEY, accession TEXT NOT NULL REFERENCES filings(accession),
      url TEXT NOT NULL, type TEXT NOT NULL, sha256 TEXT NOT NULL, received_at TEXT NOT NULL,
      byte_count INTEGER NOT NULL, raw_gzip BLOB NOT NULL, parsed_at TEXT,
      parser_version TEXT, parse_error TEXT, UNIQUE(accession,url,sha256)
    );
    CREATE TABLE IF NOT EXISTS guidance (
      id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id),
      fiscal_year INTEGER NOT NULL, low_usd REAL NOT NULL, high_usd REAL NOT NULL,
      prior_low_usd REAL, prior_high_usd REAL, change_pct REAL, classification TEXT NOT NULL,
      evidence TEXT NOT NULL, ready_at TEXT NOT NULL, parser_version TEXT NOT NULL,
      UNIQUE(document_id, fiscal_year, parser_version)
    );
    CREATE TABLE IF NOT EXISTS parse_runs (
      document_id INTEGER NOT NULL REFERENCES documents(id), parser_version TEXT NOT NULL,
      completed_at TEXT NOT NULL, observations INTEGER NOT NULL,
      PRIMARY KEY(document_id,parser_version)
    );
    CREATE TABLE IF NOT EXISTS polls (
      id INTEGER PRIMARY KEY, source TEXT NOT NULL, started_at TEXT NOT NULL,
      finished_at TEXT NOT NULL, ok INTEGER NOT NULL, returned INTEGER NOT NULL,
      inserted INTEGER NOT NULL, error TEXT
    );
    CREATE TABLE IF NOT EXISTS checkpoints (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_filing_work ON filings(index_state,retry_after,filed_date);
    CREATE INDEX IF NOT EXISTS idx_target_work ON targets(state,retry_after);
    CREATE INDEX IF NOT EXISTS idx_poll_source ON polls(source,id);
    """)
    for table in ("filings","targets"):
        if "refresh_pending" not in {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}:
            db.execute(f"ALTER TABLE {table} ADD COLUMN refresh_pending INTEGER NOT NULL DEFAULT 0")
    db.execute("INSERT OR IGNORE INTO filing_issuers SELECT accession,cik,company FROM filings")
    db.execute("UPDATE targets SET state='queued' WHERE state='unsupported'")
    db.execute("""INSERT OR IGNORE INTO parse_runs
                  SELECT d.id,d.parser_version,d.parsed_at,COUNT(g.id) FROM documents d
                  LEFT JOIN guidance g ON g.document_id=d.id AND g.parser_version=d.parser_version
                  WHERE d.parsed_at IS NOT NULL GROUP BY d.id""")
    db.commit()

def record_discovery(db, records, source, started, mode, error=None):
    finished = now()
    inserted = 0
    with db:
        for f in records:
            cur = db.execute("""INSERT INTO filings
            (accession,cik,form,company,index_url,filed_date,source_updated_at,first_seen_at,discovery_source,acquisition)
            VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(accession) DO NOTHING""",
            (f["accession"],str(f["cik"]),f["form"],f.get("company"),f["index_url"],f.get("filed_date"),
             f.get("source_updated_at"),f.get("observed_at") or finished,f.get("discovery_source") or source,mode))
            inserted += cur.rowcount
            db.execute("INSERT OR IGNORE INTO filing_issuers VALUES(?,?,?)",(f["accession"],str(f["cik"]),f.get("company")))
            if cur.rowcount == 0 and f.get("source_updated_at"):
                stamp = f["source_updated_at"]
                db.execute("""UPDATE filings SET source_updated_at=?,index_state='queued',retry_after=NULL,
                              refresh_pending=1 WHERE accession=? AND source_updated_at < ?""",
                           (stamp,f["accession"],stamp))
                db.execute("""UPDATE filings SET source_updated_at=COALESCE(source_updated_at,?)
                              WHERE accession=? AND source_updated_at IS NULL""",(f["source_updated_at"],f["accession"]))
        db.execute("INSERT INTO polls(source,started_at,finished_at,ok,returned,inserted,error) VALUES(?,?,?,?,?,?,?)",
                   (source,started,finished,int(error is None),len(records),inserted,error))
        db.execute("DELETE FROM polls WHERE finished_at < ?", ((datetime.now(timezone.utc)-timedelta(days=60)).isoformat(),))
    return inserted

def archive(db, accession, url, typ, body, received):
    digest = hashlib.sha256(body).hexdigest()
    db.execute("""INSERT INTO documents(accession,url,type,sha256,received_at,byte_count,raw_gzip)
       VALUES(?,?,?,?,?,?,?) ON CONFLICT(accession,url,sha256) DO NOTHING""",
       (accession,url,typ,digest,received,len(body),gzip.compress(body,compresslevel=4,mtime=0)))
    return db.execute("SELECT id FROM documents WHERE accession=? AND url=? AND sha256=?",
                      (accession,url,digest)).fetchone()[0]

def index_received(db, filing, bundle):
    with db:
        archive(db,filing["accession"],filing["index_url"],"INDEX",bundle["index_bytes"],
                bundle.get("index_observed_at") or now())
        db.execute("""UPDATE filings SET index_state='done',accepted_at=COALESCE(?,accepted_at),retry_after=NULL,last_error=NULL,refresh_pending=0
                      WHERE accession=?""",(bundle.get("accepted_at"),filing["accession"]))
        for d in bundle["documents"]:
            # Only event reports and their exhibits enter the live raw/extraction queue.
            current_report = filing["form"].removesuffix("/A") in ("8-K","6-K")
            db.execute("""INSERT INTO targets(accession,url,type,filename,description,state) VALUES(?,?,?,?,?,?)
                       ON CONFLICT(accession,url) DO NOTHING""",
                       (filing["accession"],d["url"],d["type"],d.get("filename"),d.get("description"),
                        "queued" if current_report else "link_only"))
            if filing["refresh_pending"] and current_report:
                db.execute("""UPDATE targets SET state='queued',refresh_pending=1,retry_after=NULL
                              WHERE accession=? AND url=?""",(filing["accession"],d["url"]))

def parsed(db, docid, guesses, version):
    ready = now()
    with db:
        for g in guesses:
            old_lo, old_hi = g.get("prior_low"), g.get("prior_high")
            change = None
            label = "range_only"
            if old_lo is not None and old_hi is not None and old_lo + old_hi > 0:
                change = 100 * ((g["low"] + g["high"]) / (old_lo + old_hi) - 1)
                label = "increase" if change > 1e-9 else "decrease" if change < -1e-9 else "unchanged_midpoint"
            db.execute("""INSERT INTO guidance(document_id,fiscal_year,low_usd,high_usd,prior_low_usd,
               prior_high_usd,change_pct,classification,evidence,ready_at,parser_version)
               VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(document_id,fiscal_year,parser_version) DO NOTHING""",
               (docid,g["year"],g["low"],g["high"],old_lo,old_hi,change,label,g["evidence"],ready,version))
        db.execute("""INSERT OR IGNORE INTO parse_runs(document_id,parser_version,completed_at,observations)
                      VALUES(?,?,?,?)""",(docid,version,ready,len(guesses)))
        db.execute("UPDATE documents SET parsed_at=?, parser_version=?, parse_error=NULL WHERE id=?",
                   (ready,version,docid))

def failed(db, table, key, attempts, exc):
    col, state = ("accession","index_state") if table == "filings" else ("id","state")
    if table not in {"filings","targets"}:
        raise ValueError(table)
    delay = 86400 if getattr(exc,"code",None)==403 else min(21600, 60 * (2 ** min(attempts,9)))
    retry = (datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat(timespec="milliseconds")
    with db:
        db.execute(f"UPDATE {table} SET {state}='retry', attempts=attempts+1,retry_after=?,last_error=? WHERE {col}=?",
                   (retry,str(exc)[:450],key))

def recent_guidance(db, limit=20):
    """Compare each current range to an explicit prior or the previous observed filing.

    The latter is intentionally labelled as an observation: intervening guidance may be missing.
    Only evidence already parsed at the decision time is eligible as a predecessor.
    """
    rows = db.execute("""SELECT g.*,d.url,f.cik,f.company,f.accession,f.accepted_at
                         FROM guidance g JOIN documents d ON g.document_id=d.id
                         JOIN filings f USING(accession)
                         WHERE g.parser_version=d.parser_version
                         ORDER BY g.ready_at DESC,g.id DESC LIMIT ?""",(limit,)).fetchall()
    events=[]
    for record in rows:
        r=dict(record)
        r["comparison_basis"]="explicit_in_document" if r["prior_low_usd"] is not None else None
        r["prior_url"]=r["url"] if r["comparison_basis"] else None
        if not r["comparison_basis"] and r["accepted_at"]:
            priors=db.execute("""SELECT g.low_usd,g.high_usd,d.url,f.accepted_at,f.accession
                FROM guidance g JOIN documents d ON d.id=g.document_id JOIN filings f USING(accession)
                WHERE f.cik=? AND f.accession!=? AND g.fiscal_year=? AND g.parser_version=?
                  AND f.accepted_at<? AND g.ready_at<=?
                ORDER BY f.accepted_at DESC,g.ready_at DESC""",
                (r["cik"],r["accession"],r["fiscal_year"],r["parser_version"],r["accepted_at"],r["ready_at"])).fetchall()
            if priors:
                latest=[p for p in priors if p["accepted_at"]==priors[0]["accepted_at"]]
                bands={(p["low_usd"],p["high_usd"]) for p in latest}
                if len(bands)==1:
                    lo,hi=bands.pop()
                    r["prior_low_usd"],r["prior_high_usd"]=lo,hi
                    r["comparison_basis"]="versus_last_observed_filing"
                    r["prior_url"]=latest[0]["url"]
                    r["change_pct"]=100*((r["low_usd"]+r["high_usd"])/(lo+hi)-1)
                    direction="increase" if r["change_pct"]>1e-9 else "decrease" if r["change_pct"]< -1e-9 else "unchanged_midpoint"
                    r["classification"]=direction+"_vs_last_observed"
        events.append(r)
    return events

def status(db):
    def grouped(query):
        return {str(r[0]):r[1] for r in db.execute(query)}
    return {
        "at":now(), "filings":grouped("SELECT acquisition,count(*) FROM filings GROUP BY 1"),
        "filing_index":grouped("SELECT index_state,count(*) FROM filings GROUP BY 1"),
        "targets":grouped("SELECT state,count(*) FROM targets GROUP BY 1"),
        "documents":grouped("SELECT type,count(*) FROM documents GROUP BY 1"),
        "parsed":db.execute("SELECT count(*) FROM documents WHERE parsed_at IS NOT NULL").fetchone()[0],
        "parse_errors":db.execute("SELECT count(*) FROM documents WHERE parse_error IS NOT NULL").fetchone()[0],
        "guidance":grouped("""SELECT g.classification,count(*) FROM guidance g JOIN documents d
                            ON d.id=g.document_id AND d.parser_version=g.parser_version GROUP BY 1"""),
        "recent_polls":[dict(r) for r in db.execute("SELECT source,finished_at,ok,returned,inserted,error FROM polls ORDER BY id DESC LIMIT 6")],
    }
