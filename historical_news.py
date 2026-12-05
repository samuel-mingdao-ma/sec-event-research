"""Corroborate historical issuer headlines in contemporaneous public GDELT archives.

Press Release Feed's present-day metadata is discovery only. A headline can
enter a retrospective ranking only if the same words occur in a contemporaneous
GDELT record for the named issuer. Date the signal at that archived observation,
and no earlier than the object upload. No release body or raw archive is published.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
import re
import ssl
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from zipfile import ZipFile

from backtest_engine import is_session
from rank_news import evidence, fetch_page, headline, identities, instant, normalized, save_cache, stamp

UTC = timezone.utc
SOURCE = "https://data.gdeltproject.org/gdeltv2/"
DATA_DOC = "https://www.gdeltproject.org/data.html"
TITLE = re.compile(rb"<PAGE_TITLE>(.*?)</PAGE_TITLE>")
CONTEXT = ssl.create_default_context()
if not CONTEXT.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
    CONTEXT.load_verify_locations("/etc/ssl/cert.pem")


def find_candidates(directory, start, end):
    issuers = identities(directory)
    candidates = {}
    for page in range(1, 501):
        packet = fetch_page(page, start, end)
        if packet["meta"]["page"] != page:
            raise ValueError("Unexpected discovery page")
        for raw in packet["data"]:
            row = headline(raw)
            if row and start <= instant(row["published_at"]) < end:
                row["first_seen_at"] = stamp(datetime.now(UTC))
                if evidence(row, issuers):
                    candidates[row["id"]] = row
        if page * 100 >= packet["meta"]["total"]:
            return {"candidates": list(candidates.values()), "pages": page, "total": packet["meta"]["total"]}
        time.sleep(.3)
    raise ValueError("Discovery pagination exceeded 500 pages")


def archive_titles(slot, allowed_hosts=None):
    key = slot.strftime("%Y%m%d%H%M%S")
    url = SOURCE + key + ".gkg.csv.zip"
    req = Request(url, headers={"User-Agent": "FilingDesk/1.0 (historical public news research)"})
    with urlopen(req, timeout=35, context=CONTEXT) as resp:
        payload = resp.read(32_000_001)
        if len(payload) > 32_000_000:
            raise ValueError("Oversized GDELT archive")
        modified = parsedate_to_datetime(resp.headers["Last-Modified"])
    digest = sha256(payload).hexdigest()
    with ZipFile(BytesIO(payload)) as archive, archive.open(key + ".gkg.csv") as stream:
        for line in stream:
            fields = line.split(b"\t", 5)
            if len(fields) < 6:
                continue
            record_id, record_time, _, domain, article_url = [f.decode("utf-8", "replace") for f in fields[:5]]
            if allowed_hosts and domain.removeprefix("www.") not in allowed_hosts:
                continue
            match = TITLE.search(line)
            if not match:
                continue
            parsed = urlsplit(article_url)
            if (record_time != key or not record_id.startswith(key + "-")
                    or parsed.scheme not in {"https", "http"} or not parsed.hostname
                    or (allowed_hosts and parsed.hostname.removeprefix("www.") not in allowed_hosts)):
                continue
            yield {"archive": url, "record": record_id, "url": article_url, "domain": domain,
                   "title": unescape(match.group(1).decode("utf-8", "replace")),
                   "archived_at": stamp(slot), "uploaded_at": stamp(modified), "archive_sha256": digest}


def match_archive(slot, candidates):
    matches = []
    for row in archive_titles(slot):
        text = row["title"]
        # Require a complete title or the same title plus a site-name suffix.
        variants = {normalized(text)}
        for splitter in (" | ", " - ", " – ", " — "):
            if splitter in text:
                variants.add(normalized(text.rsplit(splitter, 1)[0]))
        matches.extend({**row, "key": title} for title in variants & candidates.keys())
    return matches


def verify(catalog, directory, cache_dir, hours=4):
    issuers = identities(directory)
    candidates = defaultdict(list)
    by_slot = defaultdict(set)
    for row in catalog["candidates"]:
        title = normalized(row["title"])
        candidates[title].append(row)
        published = instant(row["published_at"])
        floor = published.replace(minute=(published.minute // 15) * 15, second=0, microsecond=0)
        for increment in range(0, 4 * hours + 1):
            by_slot[floor + timedelta(minutes=increment * 15)].add(title)
    # Cache only compact title matches and coverage. Changed inputs get a new cache key.
    cache_dir.mkdir(parents=True, exist_ok=True)
    def run(slot):
        selected = {title: candidates[title] for title in by_slot[slot]}
        digest = sha256(json.dumps(sorted(selected)).encode()).hexdigest()[:16]
        target = cache_dir / (slot.strftime("%Y%m%d%H%M") + "-" + digest + ".json")
        if target.exists():
            return json.loads(target.read_text()), None
        for attempt in range(2):
            try:
                rows = match_archive(slot, selected)
                save_cache(target, rows)
                return rows, None
            except (OSError, ValueError, KeyError) as exc:
                if attempt:
                    return [], {"archive_time": stamp(slot), "error": str(exc)}
                time.sleep(1)
    results, errors = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for rows, error in pool.map(run, sorted(by_slot)):
            results.extend(rows)
            if error:
                errors.append(error)
    proofs = {}
    for row in results:
        proof_time = max(row["uploaded_at"], row["archived_at"])
        title = row["key"]
        # Never let PRF's current timestamp move an observation back in time.
        if proof_time < min(r["published_at"] for r in candidates[title]):
            continue
        if title not in proofs or (proof_time, row["url"]) < (proofs[title]["available_at"], proofs[title]["url"]):
            proofs[title] = {**row, "available_at": proof_time}
    events, audit = [], []
    for title, proof in sorted(proofs.items()):
        versions = sorted(candidates[title], key=lambda r: (r["published_at"], r["id"]))
        # Reject ambiguous symbols even if a present-day discovery feed changed tags.
        if len({tuple(r["tickers"]) for r in versions}) != 1:
            continue
        row = versions[0]
        archived = {**row, "published_at": proof["archived_at"], "first_seen_at": proof["available_at"],
                    "publisher": proof["domain"], "page_url": proof["url"]}
        for event in evidence(archived, issuers):
            event.update(event_id="gdelt:" + proof["record"] + ":" + event["category"])
            events.append(event)
        audit.append({k: v for k, v in proof.items() if k != "key"} |
                     {"ticker": row["tickers"][0], "feed_url": row["page_url"],
                      "feed_reported_at": row["published_at"], "issuer_release_url": row["original_url"]})
    return {"events": events, "proofs": audit, "coverage": {
        "discovery_rows": catalog["total"], "pages": catalog["pages"], "matching_feed_rows": len(catalog["candidates"]),
        "distinct_candidate_titles": len(candidates), "verified_titles": len(audit),
        "archive_windows": len(by_slot), "failed_windows": errors, "search_hours_after_release": hours,
        "archive_documentation": DATA_DOC,
        "method": "Present-day feed discovery. Exact normalized archived title, dated at GDELT observation and upload. Partial issuer-news history."}}


WIRE_HOSTS = frozenset({"prnewswire.com", "businesswire.com", "globenewswire.com", "accessnewswire.com"})


def sample_wire_windows(directory, start, end, cache_dir):
    """Fixed original-wire GKG windows. Reconstruct ticker only from unique issuer subject."""
    eastern = ZoneInfo("America/New_York")
    issuers = identities(directory)
    subjects = defaultdict(set)
    for symbol, (_, aliases) in issuers.items():
        for alias in aliases:
            subjects[alias.split()[0]].add(symbol)
    cache_dir.mkdir(parents=True, exist_ok=True)
    clocks = []
    day = start.date()
    while day < end.date():
        if is_session(day):
            for hour in (8, 16):
                clocks.extend(datetime(day.year, day.month, day.day, hour, minute, tzinfo=eastern).astimezone(UTC)
                              for minute in (0, 15, 30, 45))
        day += timedelta(days=1)

    def scan(slot):
        cache_path = cache_dir / (slot.strftime("%Y%m%d%H%M") + "-wire-v1.json")
        if cache_path.exists():
            return json.loads(cache_path.read_text())
        for attempt in range(2):
            try:
                docs = list(archive_titles(slot, WIRE_HOSTS))
                save_cache(cache_path, docs)
                return docs
            except OSError:
                if attempt:
                    raise
                time.sleep(1)

    matched, total = {}, 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for records in pool.map(scan, clocks):
            total += len(records)
            for doc in records:
                title = doc["title"]
                words = normalized(title).split()
                if not words:
                    continue
                observed = max(doc["uploaded_at"], doc["archived_at"])
                row = dict(id=doc["record"], title=title, published_at=doc["archived_at"],
                           first_seen_at=observed, page_url=doc["url"], original_url=doc["url"],
                           publisher=doc["domain"], company=None)
                hits = []
                for symbol in sorted(subjects[words[0]]):
                    hits.extend(evidence({**row, "tickers": [symbol]}, issuers))
                if len({event["symbol"] for event in hits}) != 1:
                    continue
                for event in hits:
                    event["event_id"] = "gdelt:" + doc["record"] + ":" + event["category"]
                    key = event["symbol"], event["category"], normalized(title)
                    if key not in matched or observed < matched[key][1]["available_at"]:
                        matched[key] = event, {**doc, "available_at": observed, "ticker": event["symbol"],
                                               "discovery": "fixed_wire_windows"}
    return {"events": [pair[0] for pair in matched.values()],
            "proofs": [pair[1] for pair in matched.values()],
            "coverage": {"wire_windows": len(clocks), "wire_records": total, "wire_hosts": sorted(WIRE_HOSTS),
                         "eligible_events": len(matched),
                         "hours_et": ["08:00–08:45", "16:00–16:45"], "frequency": "15 minutes"}}


def combine(news, wires=None):
    events = news["events"] + (wires["events"] if wires else [])
    unique = {}
    for event in sorted(events, key=lambda row: (row["available_at"], row["event_id"])):
        key = event["symbol"], event["category"], normalized(event["title"])
        unique.setdefault(key, event)
    news = {**news, "events": list(unique.values()), "proofs": list(news["proofs"]),
            "coverage": dict(news["coverage"])}
    news["scope"] = ("Issuer news uses current Press Release Feed metadata for discovery and requires an "
                     "independent dated GDELT copy of the same headline. It enters on archive observation or "
                     "upload, whichever comes later. Historical news coverage is partial.")
    news["sources"] = [{"label": "GDELT public news archives", "url": DATA_DOC},
                       {"label": "Press Release Feed metadata", "url": "https://pressreleasefeed.org/docs"}]
    if wires:
        news["proofs"] += wires["proofs"]
        news["coverage"]["fixed_wire_sample"] = wires["coverage"]
        news["scope"] += (" Additional original-wire headlines come from fixed 15-minute GDELT observations "
                          "from 08:00 through 08:45 and 16:00 through 16:45 Eastern each trading day. "
                          "The production headline rules must match exactly one historical issuer.")
    return news


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stocks", type=Path, required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end-exclusive", required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--hours", type=int, default=4)
    parser.add_argument("--wire-sample", action="store_true")
    args = parser.parse_args()
    directory = json.loads(args.stocks.read_text())["stocks"]
    start, end = (datetime.fromisoformat(day).replace(tzinfo=UTC) for day in (args.start, args.end_exclusive))
    catalog = find_candidates(directory, start, end)
    payload = verify(catalog, directory, args.cache_dir, args.hours)
    payload["coverage"].update(start=stamp(start), end_exclusive=stamp(end))
    wires = sample_wire_windows(directory, start, end, args.cache_dir) if args.wire_sample else None
    payload = combine(payload, wires)
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
