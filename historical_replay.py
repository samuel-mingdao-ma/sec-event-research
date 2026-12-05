"""Reconstruct the October 2026 source-limited study from dated public records."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from backtest_engine import cutoff_at, is_session
from extractor import _lines, extract
from historical_listing_status import eligible_directory
import rank_news
from rank_sec import issuer_release, text_events
from rank_rules import RULES
from secsource import EASTERN, parse_daily_index, parse_filing_index, SecClient
from stock_directory import build_directory
from stock_rankings import instant, rank_events, stamp
from store import DEFAULT_DB

FIRST = date(2026, 10, 1)
LAST = date(2026, 10, 30)
START = FIRST - timedelta(days=7)
END = LAST - timedelta(days=1)
REPO = "supermodo/us-markets-timemachine"
REV = "d95d3e7c11c090f02ea6738f3c0d97b3afe61d84"
UNIVERSE_URL = f"https://github.com/{REPO}/commit/{REV}"
UNIVERSE_KNOWN = "2026-09-30T03:17:20Z"
ARCHIVE = f"https://raw.githubusercontent.com/{REPO}/{REV}/data/"
SEC_ROOT = "https://www.sec.gov/Archives/edgar"
FILING_FORMS = {"8-K", "6-K"}
OUTPUT = Path(__file__).resolve().parent / "docs/data/v1/backtest-replay-inputs.json"
REPLAY_URL = "https://samuel-mingdao-ma.github.io/sec-event-research/data/v1/backtest-replay-inputs.json"


def sampled(cik):
    """One in sixteen CIKs, computed before using any disclosures or outcomes."""
    return bool(cik) and sha256(str(cik).zfill(10).encode()).digest()[0] % 16 == 0


def days(first, last):
    for n in range((last - first).days + 1):
        yield first + timedelta(days=n)


def nightly_bound(filed):
    return datetime.combine(date.fromisoformat(filed) + timedelta(days=1), time(7), EASTERN)


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
        tmp = Path(handle.name)
    tmp.replace(path)


class Cache:
    def __init__(self, root):
        self.root = root
        self.client = SecClient()

    def get(self, url):
        path = self.root / "sec-cache" / (sha256(url.encode()).hexdigest() + ".gz")
        if not path.exists():
            raw = self.client.get(url)
            write_bytes(path, gzip.compress(raw, compresslevel=1, mtime=0))
        return gzip.decompress(path.read_bytes())

    def vintage(self, url, expected):
        """Check bytes and the SEC's HTTP modification clock for scoring sources."""
        key = sha256(url.encode()).hexdigest()
        digest = sha256(expected).hexdigest()
        path = self.root / "versions" / (key + ".json")
        if path.exists():
            recorded = json.loads(path.read_bytes())
            if recorded["sha256"] == digest:
                return recorded
        # Use the same SEC request spacing for this distinct response-header check.
        # Every verification follows the normal throttled document fetch.
        import time as elapsed
        elapsed.sleep(0.55)
        req = Request(url, headers={"User-Agent": self.client.user_agent})
        with urlopen(req, context=self.client.context, timeout=self.client.timeout) as response:
            checked = response.read(len(expected) + 1)
            last_modified = response.headers.get("Last-Modified")
        if checked != expected or not last_modified:
            raise ValueError(f"Cannot verify the dated version of {url}")
        result = {"url": url, "sha256": digest, "last_modified_at": stamp(parsedate_to_datetime(last_modified))}
        write_bytes(path, json.dumps(result).encode())
        return result


def universe(cache):
    payloads = []
    for name, rel in [("listings", "nasdaq/nasdaqtraded/2026/2026-09-29.txt.gz"),
                      ("sec", "edgar/company_tickers_exchange/2026/2026-09-29.gz")]:
        path = cache.root / name
        if not path.exists():
            with urlopen(ARCHIVE + rel, context=cache.client.context, timeout=30) as response:
                write_bytes(path, gzip.decompress(response.read()))
        payloads.append(path.read_bytes())
    return build_directory(*payloads)


def daily_filings(cache):
    records, clocks, indexes = [], {}, []
    for quarter in (3, 4):
        base = f"{SEC_ROOT}/daily-index/2026/QTR{quarter}/"
        directory = json.loads(cache.get(base + "index.json"))["directory"]["item"]
        for item in sorted(directory, key=lambda r: r["name"]):
            name = item["name"]
            if not re.fullmatch(r"master\.\d{8}\.idx", name):
                continue
            day = datetime.strptime(name[7:15], "%Y%m%d").date()
            if not START <= day <= END:
                continue
            url = base + name
            raw = cache.get(url)
            proof = cache.vintage(url, raw)
            indexes.append({**proof, "day": day.isoformat()})
            clocks[day.isoformat()] = instant(proof["last_modified_at"])
            records.extend(r for r in parse_daily_index(raw, proof["last_modified_at"]) if r["form"] in FILING_FORMS)
    expected = {day.isoformat() for day in days(START, END) if day.weekday() < 5 and day != date(2026, 10, 12)}
    if set(clocks) != expected:
        raise ValueError("October replay lacks a complete set of the expected SEC business-day indexes.")
    return records, clocks, indexes


def guidance(raw, company, primary):
    observations = extract(raw)
    if not primary and observations and not issuer_release(raw, company):
        return
    for g in observations:
        lo, hi, old_lo, old_hi = (g[k] for k in ("low", "high", "prior_low", "prior_high"))
        if not (old_lo and old_hi and 0 < old_lo <= old_hi and 0 < lo <= hi) or lo + hi == old_lo + old_hi:
            continue
        up = lo + hi > old_lo + old_hi
        change = (lo + hi) / (old_lo + old_hi) - 1
        reason = (f"The filing compares its FY{g['year']} revenue outlook of ${lo:,.0f}–${hi:,.0f} with "
                  f"${old_lo:,.0f}–${old_hi:,.0f} previously. The midpoint changed {change:+.2%}.")
        yield ("guidance_up" if up else "guidance_down",
               f"FY{g['year']} revenue guidance midpoint " + ("increased" if up else "decreased"), reason)


def candidate_map(candidates, symbols):
    grouped = defaultdict(list)
    for c in candidates:
        if len(c["tickers"]) != 1 or c["tickers"][0] not in symbols:
            continue
        cik = symbols[c["tickers"][0]]["cik"]
        day = instant(c["published_at"]).astimezone(EASTERN).date()
        end = day
        for _ in range(2):
            end += timedelta(days=1)
            while not is_session(end):
                end += timedelta(days=1)
        for valid in days(day, end):
            grouped[cik, valid.isoformat()].append(c)
    return grouped


RELEASE_DATE = re.compile(r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
                          r"Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.? "
                          r"(\d{1,2}),? (20\d{2})\b", re.I)


def recent_release(lines, accepted):
    # Form 8-K exhibits may reproduce older press releases. An original dateline
    # near the front of the exhibit must support treating its headline as fresh.
    for m in RELEASE_DATE.finditer(" ".join(lines[:18])[:2400]):
        try:
            issued = datetime.strptime(f"{m[1][:3]} {m[2]} {m[3]}", "%b %d %Y").date()
        except ValueError:
            continue
        if timedelta(0) <= accepted.astimezone(EASTERN).date() - issued <= timedelta(days=7):
            return True
    return False


def exhibit_headlines(raw, stock, issuers, candidates, panel, accepted=None):
    # Titles and subtitles, before a dateline or narrative paragraph. Lines may
    # wrap across HTML elements. Attribution still requires the production rule.
    lines = _lines(raw)
    if accepted is not None and not recent_release(lines, accepted):
        return
    header = []
    for line in lines[:14]:
        if len(line) > 400:
            break
        header.append(line)
    normalized_header = " " + rank_news.normalized(" ".join(header)) + " "
    proposed = {c["title"]: c for c in candidates if
                " " + rank_news.normalized(c["title"]) + " " in normalized_header}
    if panel:
        for line in header:
            proposed.setdefault(line, None)
    for title, candidate in proposed.items():
        if not 8 <= len(title) <= 400:
            continue
        row = dict(title=title, id="exhibit", page_url="", publisher="SEC EDGAR", tickers=[stock["symbol"]],
                   published_at="", first_seen_at="")
        for event in rank_news.evidence(row, issuers):
            yield event["category"], title, event["reason"], candidate


def filing_events(cache, record, stocks, issuers, candidates, daily_time, panel, evidence, *, screened=False):
    scan_body = panel or screened
    form, acc, cik = record["form"], record["accession"], record["cik"].zfill(10)
    idx = record["index_url"]
    index_bytes = cache.get(idx)
    acceptance, docs = parse_filing_index(index_bytes, idx, form)
    if not acceptance:
        raise ValueError(f"No SEC acceptance time for {idx}")
    published = instant(acceptance)
    bound = max(published, nightly_bound(record["filed_date"]), daily_time)
    stock = min(stocks, key=lambda s: s["symbol"])
    events = {}
    for doc in docs:
        primary = doc["type"] == form
        if not (primary or doc["type"].startswith("EX-99")) or not re.search(r"\.(?:html?|txt)$", doc["url"], re.I):
            continue
        if primary and not scan_body:
            continue
        raw = cache.get(doc["url"])
        matched = []
        if scan_body:
            matched.extend((*event, None) for event in text_events(raw, record["company"], primary, published))
            matched.extend((*event, None) for event in guidance(raw, record["company"], primary))
        if not primary:
            matched.extend(exhibit_headlines(raw, stock, issuers, candidates, scan_body, published))
        if not matched:
            continue
        doc_proof = cache.vintage(doc["url"], raw)
        idx_proof = cache.vintage(idx, index_bytes)
        available = max(bound, instant(doc_proof["last_modified_at"]), instant(idx_proof["last_modified_at"]))
        evidence[doc["url"]] = {"accession": acc, "cik": cik, "filing_index": idx,
                                "form": form, "document_type": doc["type"], "filed_date": record["filed_date"],
                                "accepted_at": acceptance, "index_last_modified_at": idx_proof["last_modified_at"],
                                "index_sha256": idx_proof["sha256"], "panel_member": panel, "text_screen": screened, **doc_proof}
        for category, title, reason, candidate in matched:
            if candidate is not None and instant(candidate["published_at"]) > published:
                # Candidate discovery cannot make any evidence eligible before the supposed release.
                continue
            if not scan_body and candidate is None:
                continue
            fiscal_year = re.match(r"FY(20\d{2}) revenue guidance midpoint", title)
            event_id = f"sec:{acc}:{category}" + (f":{fiscal_year[1]}" if fiscal_year else "")
            event = dict(kind="sec", cik=cik, symbol=None, category=category, title=title, reason=reason,
                         url=doc["url"], published_at=stamp(published), available_at=stamp(available),
                         publisher="SEC EDGAR", event_id=event_id, base_points=RULES[category][1])
            order = available, not primary, doc["url"]
            if event_id not in events or order < events[event_id][0]:
                events[event_id] = order, event
    return [item[1] for item in events.values()]


def vetted_news(verified):
    proofs = {proof["record"]: proof for proof in verified.get("proofs", [])}
    vetted = []
    for event in verified.get("events", []):
        prefix, record, category = event["event_id"].split(":")
        proof = proofs[record]
        source = urlsplit(proof["url"])
        archive = urlsplit(proof["archive"])
        if (prefix != "gdelt" or category != event["category"] or event["kind"] != "news"
                or source.scheme not in {"http", "https"} or not source.hostname or source.username or source.password
                or archive.netloc != "data.gdeltproject.org" or archive.scheme != "https"
                or not re.fullmatch(r"/gdeltv2/\d{14}\.gkg\.csv\.zip", archive.path)
                or not re.fullmatch(r"[0-9a-f]{64}", proof["archive_sha256"])
                or event["url"] != proof["url"] or event["title"] != proof["title"]
                or event["symbol"] != proof["ticker"] or instant(event["published_at"]) != instant(proof["archived_at"])
                or instant(event["available_at"]) <
                max(instant(proof[k]) for k in ("uploaded_at", "archived_at", "available_at"))):
            raise ValueError("Historical news lacks a matching dated archive witness.")
        # Use HTTPS for display while retaining the archive's literal URL in the proof.
        # The scoring payload uses only the captured source and its contemporary title.
        canonical = {**event, "url": source._replace(scheme="https").geturl()}
        canonical.pop("original_url", None)
        vetted.append(canonical)
    return vetted


def build(cache, releases, verified, discovery=None, listing_control=None):
    discovery = discovery or {}
    screened = set(discovery.get("accessions", []))
    directory = universe(cache)
    stocks = directory["stocks"]
    by_symbol = {s["symbol"]: s for s in stocks}
    by_cik = defaultdict(list)
    for s in stocks:
        if s["cik"]:
            by_cik[s["cik"]].append(s)
    issuers = rank_news.identities(stocks)
    candidates = candidate_map(releases, by_symbol)
    filings, clocks, indexes = daily_filings(cache)
    owners = defaultdict(set)
    for r in filings:
        owners[r["accession"]].add(r["cik"])
    evidence, events = {}, []
    count = {"sample_listings": sum(sampled(s["cik"]) for s in stocks), "fixed_panel_filings": 0,
             "additional_headline_matched_filings": 0, "additional_text_screened_filings": 0, "joint_filings_excluded": 0}
    for r in filings:
        cik = r["cik"].zfill(10)
        panel = sampled(cik)
        anchors = candidates[cik, r["filed_date"]]
        from_screen = r["accession"] in screened
        if cik not in by_cik or not (panel or from_screen or anchors):
            continue
        if len(owners[r["accession"]]) > 1:
            count["joint_filings_excluded"] += 1
            continue
        source_group = ("fixed_panel_filings" if panel else "additional_text_screened_filings"
                        if from_screen else "additional_headline_matched_filings")
        count[source_group] += 1
        events.extend(filing_events(cache, r, by_cik[cik], issuers, anchors, clocks[r["filed_date"]],
                                    panel, evidence, screened=from_screen))
    count["sec_events"] = len(events)
    count["sec_scoring_documents"] = len({e["url"] for e in events})
    news_events = vetted_news(verified)
    count["news_events"] = len(news_events)
    news_urls = {e["url"] for e in news_events}
    events.extend(news_events)
    snapshots = []
    for day in days(FIRST, LAST):
        if not is_session(day):
            continue
        cutoff = cutoff_at(day)
        eligible = stocks
        listing_clock = UNIVERSE_KNOWN
        if listing_control:
            active = eligible_directory(directory, listing_control, day)
            eligible, listing_clock = active["stocks"], active["as_of"]
            if instant(listing_clock) > cutoff:
                raise ValueError("Daily listing status is later than the backtest cutoff.")
        rows, coverage = rank_events(eligible, events, cutoff, verified_news_urls=news_urls)
        held = rows[:10]
        available = [source["available_at"] for row in held for e in row["events"]
                     for source in [e, *e["corroboration"]]]
        snapshots.append({"as_of": stamp(cutoff), "published_at": stamp(cutoff), "release_kind": "simulated",
                          "model_version": "event-score-v1", "source_url": REPLAY_URL,
                          "latest_evidence_at": max(available, default=None), "listings_as_of": listing_clock,
                          "rows": held, "coverage": coverage})
    supplemental = count["additional_headline_matched_filings"] + count["additional_text_screened_filings"]
    scope = (f"Reviewed {count['fixed_panel_filings']} fixed-panel and {supplemental} additional original SEC filings. "
             f"{count['sec_scoring_documents']} SEC documents produced qualifying evidence, alongside {len(news_events)} "
             "archived news events. SEC evidence is eligible from 07:00 Eastern "
             "on the day after filing and only after the dated SEC index and document version are public.")
    sources = [{"label": "Archived Nasdaq and SEC listing directories", "url": UNIVERSE_URL},
               {"label": "Archived universe capture receipt",
                "url": f"https://github.com/{REPO}/actions/runs/36663664151"},
               {"label": "SEC daily filing indexes", "url": SEC_ROOT + "/daily-index/2026/"}]
    if listing_control:
        scope += (f" Daily pre-cutoff Nasdaq and SEC archives confirm the same ticker and CIK among "
                  f"{listing_control['base_matched']:,} period-start pairs. New listings cannot enter.")
    if discovery:
        scope += " A supplemental text screen nominates original 8-K filings for the same SEC document checks."
        sources.extend(discovery.get("sources", []))
    if verified.get("events"):
        scope += " " + verified.get("scope", "Newswire evidence uses dated GDELT archive versions.")
        sources.extend(verified.get("sources", [{"label": "GDELT archive", "url": "https://www.gdeltproject.org/data.html"}]))
    return {"schema_version": 1, "study_type": "retrospective_source_limited",
            "first_session": str(FIRST), "last_session": str(LAST), "scope": scope,
            "universe": (f"{len(stocks):,} listings fixed at September 30. The SEC filing panel uses {count['sample_listings']} "
                         "listings with the first SHA-256 byte of their ten-digit CIK divisible by 16. "
                         "Each decision uses the latest dated exchange and CIK records available by its cutoff."),
            "timestamp_note": "Each published_at on a decision is its simulated evaluation clock. This study was reconstructed later.",
            "sources": sources, "audit": {"coverage": count, "daily_indexes": indexes, "sec_documents": list(evidence.values()),
                                         "text_screen": discovery, "daily_listing_control": listing_control,
                                         "candidate_releases": [{k: r[k] for k in ("title", "tickers", "published_at", "page_url")}
                                                                for r in releases],
                                         "external_news": verified},
            "snapshots": snapshots}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=DEFAULT_DB.parent / "historical-replay")
    parser.add_argument("--candidates", type=Path, help="Press Release Feed candidate disclosures for SEC exhibit matching")
    parser.add_argument("--news", type=Path, help="Independently version-verified issuer news, with scope and sources")
    parser.add_argument("--screened", type=Path, help="Accession discovery manifest and pinned data source")
    parser.add_argument("--listing-control", type=Path, help="Archived per-decision listing and CIK exclusions")
    parser.add_argument("--from-study", type=Path, help="Rebuild from the archived source input manifest")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if not any((args.from_study, args.listing_control, args.news, args.screened, args.candidates)) and OUTPUT.exists():
        args.from_study = OUTPUT
    candidates = json.loads(args.candidates.read_bytes())["candidates"] if args.candidates else []
    verified = json.loads(args.news.read_bytes()) if args.news else {}
    discovery = json.loads(args.screened.read_bytes()) if args.screened else {}
    listing_control = json.loads(args.listing_control.read_bytes()) if args.listing_control else None
    if args.from_study:
        if args.candidates or args.news or args.screened or args.listing_control:
            parser.error("--from-study includes all source inputs")
        archived = json.loads(args.from_study.read_bytes())
        audit = archived["audit"]
        candidates, verified, discovery = audit["candidate_releases"], audit["external_news"], audit["text_screen"]
        listing_control = audit["daily_listing_control"]
    result = build(Cache(args.cache), candidates, verified, discovery, listing_control)
    if args.from_study:
        if result["snapshots"] != archived["snapshots"]:
            raise ValueError("Reconstructed decisions differ from the archived study. Review source versions before writing.")
    write_bytes(args.output, (json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n").encode())


if __name__ == "__main__":
    main()
