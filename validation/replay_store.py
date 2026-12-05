"""Replay the two held-out earnings sets via the live writer in disposable SQLite."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent))
import collector
import store


def read(path):
    return json.loads(path.read_bytes())


class SourceArchive:
    def __init__(self, exhibits):
        self.exhibits = exhibits

    def get(self, url):
        path, expected = self.exhibits[url]
        data = path.read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Original exhibit hash mismatch: {url}")
        return data


def replay():
    samples, files, gold, offline = [], {}, {}, {}
    for name in ("extended_a", "extended_b"):
        folder = BASE / name
        original = read(folder / "sources.json")
        scored = read(folder / "results.json")
        if not scored["extractor_sha256"].startswith(collector.VERSION):
            raise ValueError("Offline and runtime parser digests differ")
        for label in read(folder / "gold.json"):
            sid = label["id"]
            src = original[sid]
            url = src["sec_url"]
            if url in files:
                raise ValueError(f"Duplicate exhibit {url}")
            files[url] = (folder / src["file"], src["sha256"])
            gold[(name, sid)] = label
            samples.append((datetime.fromisoformat(src["accepted_utc"]), name, sid, src))
        offline.update({(name, r["id"]): r["checks"].get("change") for r in scored["rows"]})
    counts, disagreements, bases = Counter(), [], Counter()
    with TemporaryDirectory(prefix="sec-replay-") as tmp, closing(store.connect(Path(tmp) / "test.sqlite3")) as db:
        store.initialize(db)
        archive = SourceArchive(files)
        for when, _, _, src in sorted(samples):
            url = src["sec_url"]
            cik = str(int(urlparse(url).path.split("/")[4]))
            accession = src["accession"]
            # This is the fixture boundary. The index values are historical;
            # first_seen, received, ready are real times produced during this replay.
            accepted = when.astimezone(timezone.utc).isoformat(timespec="microseconds")
            store.record_discovery(db, [{"accession": accession, "form": "8-K",
                "cik": cik, "company": src["issuer"], "filed_date": src.get("filed_date"),
                "index_url": src.get("index_url", url.rsplit("/", 1)[0]+"/"+accession+"-index.html")}],
                "historical_fixture", store.now(), "offline_replay")
            with db:
                db.execute("UPDATE filings SET accepted_at=? WHERE accession=?", (accepted, accession))
                db.execute("INSERT INTO targets(accession,url,type) VALUES(?,?,'EX-99')", (accession, url))
            target = db.execute("SELECT * FROM targets WHERE url=?", (url,)).fetchone()
            collector.parse_target(db, target, archive)
        rows = store.recent_guidance(db, len(samples) * 4)
        by_url = defaultdict(list)
        for event in rows:
            by_url[event["url"]].append(event)
        if len(rows) != db.execute("SELECT count(*) FROM guidance").fetchone()[0]:
            raise ValueError("Incomplete guidance result pagination")
        for _, name, sid, src in sorted(samples):
            g = gold[(name, sid)]
            if offline[(name, sid)] is None:
                continue
            prior = g.get("prior_in_doc")
            if prior is None:
                before = gold[(name, g["prior_doc"])]
                ref = next(v for v in [before] + before.get("additional_ranges", []) if v["year"] == g["year"])
                prior = [ref["low"], ref["high"]]
            records = by_url[src["sec_url"]]
            year_records = [r for r in records if r["fiscal_year"] == g["year"]]
            expected = sorted((v["year"],v["low"],v["high"]) for v in [g]+g.get("additional_ranges", []))
            observed = sorted((r["fiscal_year"],round(r["low_usd"]),round(r["high_usd"])) for r in records)
            counts["trials"] += 1
            ok = False
            if len(year_records) == 1:
                row = year_records[0]
                direction = {"up":"increase","down":"decrease","unchanged":"unchanged_midpoint"}[g["status"]]
                prior_usd = [round(x) if x is not None else None for x in (row["prior_low_usd"],row["prior_high_usd"])]
                reference_pct = 100 * ((g["low"] + g["high"]) / sum(prior) - 1)
                ok = (expected == observed and prior_usd == prior
                      and row["classification"].removesuffix("_vs_last_observed") == direction
                      and math.isclose(row["change_pct"], reference_pct, abs_tol=1e-10))
                if ok:
                    bases[row["comparison_basis"]] += 1
            counts["correct"] += ok
            if ok != offline[(name, sid)]:
                disagreements.append(f"{name}/{sid}")
        for event in rows:
            if event["comparison_basis"] == "versus_last_observed_filing":
                prior_rows = by_url[event["prior_url"]]
                if not any(p["fiscal_year"] == event["fiscal_year"] and
                           p["accepted_at"] < event["accepted_at"] and p["ready_at"] <= event["ready_at"]
                           for p in prior_rows):
                    raise AssertionError("Future predecessor selected")
        docs = db.execute("SELECT count(*) FROM documents WHERE parsed_at IS NOT NULL").fetchone()[0]
    return {"extractor_version":collector.VERSION,"store_sha256":sha256((BASE.parent/"store.py").read_bytes()).hexdigest(),
            "held_out_filings":len(samples),"archived_and_parsed":docs,"stored_range_rows":len(rows),
            "amount_tolerance":"1 USD rounded; midpoint change in percentage points must agree within floating-point precision",
            "full_old_new_and_direction":{"correct":counts["correct"],"total":counts["trials"]},
            "correct_by_comparison_basis":dict(bases),"offline_disagreements":disagreements,
            "clock":"archived SEC acceptance determines order; local receive and ready times are generated during the replay",
            "scope":"temporary database; verified archived exhibit bytes substitute for network discovery and download"}


if __name__ == "__main__":
    result = replay()
    text = json.dumps(result, ensure_ascii=False, indent=2)
    (BASE / "store_replay.json").write_text(text + "\n")
    print(text)
