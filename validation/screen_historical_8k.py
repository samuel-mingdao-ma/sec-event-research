"""Rebuild the October 2026 supplemental SEC accession discovery manifest.

From the project root, with DuckDB installed in an optional research environment:

    python -m pip install duckdb==2.0.1
    python validation/screen_historical_8k.py --cache /tmp/filingdesk-replay --output /tmp/screen.json
    python historical_replay.py --help

Pass the manifest to historical_replay.py with --screened. Downloads about
814 MiB of pinned Apache-2.0 Parquet data on first use. The local SEC cache
and dated exchange directory follow the same inputs as the historical replay.
No prices, outcomes or current ticker lists are read.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from historical_replay import Cache, daily_filings, exhibit_headlines, guidance, universe, write_bytes
from rank_news import identities
from rank_sec import text_events

DATASET = "ZipLime/sec-8k-events"
REVISION = "7ff9dffb98dd67cdcacbff3190910a625f8d554c"
BASE = "https://huggingface.co/datasets/" + DATASET
VERSION_URL = f"{BASE}/tree/{REVISION}"
USER_AGENT = "FilingDesk/1.0 (historical SEC research)"


def shard_paths(cache, table):
    """Check all official LFS file digests, including already cached files."""
    url = f"https://huggingface.co/api/datasets/{DATASET}/tree/{REVISION}/data/{table}?limit=1000"
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), context=cache.client.context, timeout=30) as response:
        files = json.load(response)
        if response.headers.get("Link"):
            raise ValueError("Unexpected pagination for the pinned 100-shard release")
    if len(files) != 100 or len({f["path"] for f in files}) != 100:
        raise ValueError("Incomplete pinned Parquet file listing")

    def fetch(descriptor):
        filename = descriptor["path"]
        if not re.fullmatch("data/" + table + r"/part-\d{5}\.parquet", filename):
            raise ValueError("Unexpected pinned shard filename")
        path = cache.root / "hf" / (table + "-" + Path(filename).name)
        digest = descriptor["lfs"]["oid"]
        if path.exists() and sha256(path.read_bytes()).hexdigest() == digest:
            return str(path)
        req = Request(f"{BASE}/resolve/{REVISION}/{filename}", headers={"User-Agent": USER_AGENT})
        with urlopen(req, context=cache.client.context, timeout=90) as response:
            body = response.read(descriptor["size"] + 1)
        if len(body) != descriptor["size"] or sha256(body).hexdigest() != digest:
            raise ValueError("Pinned shard length or SHA-256 mismatch")
        write_bytes(path, body)
        return str(path)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(fetch, files))


def discover(cache):
    import duckdb  # Optional dependency only for regenerating this discovery screen.

    stocks = universe(cache)["stocks"]
    issuers = identities(stocks)
    listings = defaultdict(list)
    for stock in stocks:
        if stock["cik"]:
            listings[stock["cik"]].append(stock)
    rows, _, _ = daily_filings(cache)
    owners = defaultdict(dict)
    for row in rows:
        cik = row["cik"].zfill(10)
        if row["form"] == "8-K" and cik in listings:
            owners[row["accession"]][cik] = row["company"]

    accessions, stats = set(), {}
    with duckdb.connect() as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("CREATE TABLE scope (accession_no VARCHAR)")
        db.executemany("INSERT INTO scope VALUES (?)", [(k,) for k in owners])
        for primary, table, filter_sql in ((True, "documents", "is_primary"),
                                            (False, "exhibits", "upper(exhibit_type) LIKE 'EX-99%'")):
            paths = shard_paths(cache, table)
            result = db.execute("SELECT accession_no, cik, url, accepted_at, text FROM "
                                "read_parquet(?) JOIN scope USING(accession_no) WHERE " + filter_sql, [paths])
            total, text_rows, ambiguous = 0, 0, 0
            seen, with_text = set(), set()
            while batch := result.fetchmany(40):
                for acc, cik, url, accepted, text in batch:
                    total += 1
                    seen.add(acc)
                    if not text or not url or not re.search(r"\.(?:html?|txt)$", url, re.I):
                        continue
                    with_text.add(acc)
                    text_rows += 1
                    if len(owners[acc]) != 1 or cik not in owners[acc]:
                        ambiguous += 1
                        continue
                    company = owners[acc][cik]
                    raw = text.encode("utf-8")
                    matched = any(text_events(raw, company, primary, accepted))
                    if not matched and re.search(r"guidance|outlook|forecast|expects revenue", text, re.I):
                        if re.search(r"previous|prior|from", text, re.I):
                            matched = any(guidance(raw, company, primary))
                    if primary:
                        matched = matched or re.search(r"\bItem\s+(?:1\.03|3\.01)\b", text, re.I)
                    elif not matched:
                        stock = min(listings[cik], key=lambda s: s["symbol"])
                        matched = any(exhibit_headlines(raw, stock, issuers, [], True))
                    if matched:
                        accessions.add(acc)
            stats["primary" if primary else "exhibit"] = {
                "rows": total, "unique_accessions": len(seen), "usable_html_or_txt_text_rows": text_rows,
                "usable_text_accessions": len(with_text), "ambiguous_or_mismatched_owner_rows": ambiguous}
    return {"accessions": sorted(accessions), "reference_unamended_8k_accessions": len(owners), "stats": stats,
            "sources": [{"label": "Pinned public 8-K discovery archive", "url": VERSION_URL}],
            "source_license": "Apache-2.0", "source_license_url": f"{BASE}/blob/{REVISION}/LICENSE",
            "note": "Normalized text nominates accessions only. Production SEC, prior-range guidance and exhibit "
                    "headline rules, plus primary reports mentioning Item 1.03 or 3.01. Original SEC document "
                    "verification is required. Third-party clocks are excluded from ranking decisions."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    data = discover(Cache(options.cache))
    write_bytes(options.output, (json.dumps(data, indent=2) + "\n").encode())
    print(f"Nominated {len(data['accessions'])} of {data['reference_unamended_8k_accessions']} primary accessions.")
