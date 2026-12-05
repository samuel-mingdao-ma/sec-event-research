"""Build Filing Desk's signed, source-linked company event ranking."""
import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from public_snapshot import sec_link
from rank_rules import RULES
from store import DEFAULT_DB


ROOT = Path(__file__).resolve().parent
NEWS_CACHE = DEFAULT_DB.parent / "ranking-news.json"
LOOKBACK_DAYS = 7
HALF_LIFE_DAYS = 3


def instant(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Event timestamps must include time zones.")
    return parsed.astimezone(timezone.utc)


def stamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def public_event(raw, as_of, since, *, verified_news_urls=frozenset()):
    rule = RULES.get(raw["category"])
    if raw["base_points"] == 0:
        return None
    if not rule or raw["base_points"] != rule[1]:
        raise ValueError("Unknown ranking rule or conflicting base points: " + raw["category"])
    published, observed = instant(raw["published_at"]), instant(raw["available_at"])
    if not since <= published <= as_of or observed > as_of:
        return None
    link = urlsplit(raw["url"])
    if raw["kind"] == "sec":
        sec_link(raw["url"])
    elif (raw["kind"] != "news" or link.scheme != "https" or not link.hostname or link.username or link.password or
          (raw["url"] not in verified_news_urls and
           (link.netloc != "pressreleasefeed.org" or not link.path.startswith("/releases/")))):
        raise ValueError("Unexpected ranking evidence source.")
    fields = ("event_id", "kind", "category", "title", "reason", "url", "publisher", "base_points")
    event = {key: raw[key] for key in fields}
    event.update(published_at=stamp(published), available_at=stamp(max(observed, published)))
    if raw.get("prior_url") and raw["prior_url"] != event["url"]:
        event["prior_url"] = sec_link(raw["prior_url"])
    if raw.get("original_url") and raw["original_url"] != event["url"]:
        original = urlsplit(raw["original_url"])
        if original.scheme == "https" and original.hostname and not original.username and not original.password:
            event["original_url"] = raw["original_url"]
    return event


def topic_contribution(events, as_of):
    """Collapse a directional run, so a syndicated or refiled announcement cannot reset its clock."""
    by_time = defaultdict(list)
    for event in events:
        by_time[event["published_at"]].append(event)
    run = []
    direction = None
    for time_key in sorted(by_time, reverse=True):
        bucket = by_time[time_key]
        signs = {e["base_points"] > 0 for e in bucket}
        if len(signs) != 1 or (direction is not None and direction not in signs):
            break
        direction, = signs
        run.extend(bucket)
    if not run:  # Conflicting reports at the latest timestamp give no directional evidence.
        return None
    run.sort(key=lambda e: (e["published_at"], e["kind"] != "sec", e["url"], e["event_id"]))
    first = dict(run[0])
    age_days = (as_of - instant(first["published_at"])).total_seconds() / 86400
    first["points"] = round(first["base_points"] * 2 ** (-age_days / HALF_LIFE_DAYS), 2)
    same_topic = {}
    for event in run[1:]:
        if event["url"] != first["url"]:
            same_topic.setdefault(event["url"], {key:event[key] for key in
                ("title", "url", "publisher", "kind", "published_at", "available_at")})
    first["corroboration"] = sorted(same_topic.values(), key=lambda e: (e["published_at"], e["url"]), reverse=True)
    return first


def rank_events(stocks, raw_events, as_of, *, verified_news_urls=frozenset()):
    if as_of.utcoffset() is None:
        raise ValueError("Ranking cutoff must be timezone-aware.")
    since = as_of - timedelta(days=LOOKBACK_DAYS)
    by_symbol = {stock["symbol"]: stock for stock in stocks}
    by_issuer = defaultdict(list)
    for stock in stocks:
        by_issuer[stock["cik"] or stock["symbol"]].append(stock)
    topics = defaultdict(lambda: defaultdict(list))
    linked_symbols = defaultdict(set)
    counted = {"sec": set(), "news": set()}
    for raw in raw_events:
        symbol = raw.get("symbol")
        stock = by_symbol.get(symbol)
        cik = str(raw["cik"]).zfill(10) if raw.get("cik") else None
        if symbol and (not stock or (cik and stock["cik"] != cik)):
            continue
        issuer = cik or (stock and (stock["cik"] or symbol))
        if issuer not in by_issuer:
            continue
        event = public_event(raw, as_of, since, verified_news_urls=verified_news_urls)
        if event is None:
            continue
        key = (issuer, event["event_id"], event["category"], event["url"])
        counted[event["kind"]].add(key)
        if symbol:
            linked_symbols[issuer].add(symbol)
        topic, _ = RULES[event["category"]]
        topics[issuer][topic].append(event)

    rows = []
    for issuer, groups in topics.items():
        contributions = [result for group in groups.values() if (result := topic_contribution(group, as_of))]
        if not contributions:
            continue
        listings = sorted(by_issuer[issuer], key=lambda s: (s["symbol"] not in linked_symbols[issuer], s["symbol"]))
        stock = listings[0]
        contributions.sort(key=lambda e: (-abs(e["points"]), e["category"]))
        rows.append({"symbol":stock["symbol"], "name":stock["name"], "exchange":stock["exchange"],
                     "other_symbols":[s["symbol"] for s in listings[1:]], "score":round(sum(e["points"] for e in contributions), 2),
                     "events":contributions})
    rows.sort(key=lambda row: (-row["score"], row["symbol"]))
    for index, row in enumerate(rows, 1):
        row["rank"] = index
    coverage = {"eligible_listings":len(stocks), "matched_issuers":len(rows),
                "sec_scored":len(counted["sec"]), "news_scored":len(counted["news"])}
    return rows, coverage


def sec_coverage(db_path, as_of, since):
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        last_poll, = db.execute("""SELECT max(finished_at) FROM polls WHERE ok=1
            AND source IN ('8-K','6-K') AND julianday(finished_at)<=julianday(?)""", (stamp(as_of),)).fetchone()
        available_filings, earliest = db.execute("""SELECT count(*), min(accepted_at) FROM filings WHERE form IN ('8-K','6-K','8-K/A','6-K/A')
            AND julianday(accepted_at) BETWEEN julianday(?) AND julianday(?)
            AND julianday(first_seen_at)<=julianday(?)""", (stamp(since), stamp(as_of), stamp(as_of))).fetchone()
    return {"latest_sec_poll_at":last_poll, "observed_current_reports":available_filings,
            "earliest_observed_report_at":earliest}


def build_rankings(db_path, directory, cache_path):
    from rank_news import news_events
    from rank_sec import sec_events

    stocks = directory["stocks"]
    if not stocks:
        raise ValueError("Missing listing directory.")
    start = datetime.now(timezone.utc)
    news, metadata = news_events(stocks, start, start-timedelta(days=LOOKBACK_DAYS), cache_path)
    # Fresh stories first seen during the HTTP requests are eligible at this decision time.
    as_of = datetime.now(timezone.utc)
    since = as_of - timedelta(days=LOOKBACK_DAYS)
    filings = sec_events(db_path, as_of, since)
    rows, coverage = rank_events(stocks, [*filings, *news], as_of)
    coverage.update(sec_coverage(db_path, as_of, since))
    return {"schema_version":1, "model_version":"event-score-v1", "as_of":stamp(as_of),
            "lookback_days":LOOKBACK_DAYS, "half_life_days":HALF_LIFE_DAYS,
            "listings_as_of":directory["as_of"], "news":metadata, "coverage":coverage, "rows":rows}


def encode(payload):
    return (json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--stocks", type=Path, default=ROOT / "docs/data/v1/stocks.json")
    parser.add_argument("--news-cache", type=Path, default=NEWS_CACHE)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/data/v1/rankings.json")
    args = parser.parse_args()
    ranking = build_rankings(args.db, json.loads(args.stocks.read_bytes()), args.news_cache)
    content = encode(ranking)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(content)
    try:
        tmp.chmod(0o644)
        tmp.replace(args.output)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"Ranked {len(ranking['rows'])} issuers as of {ranking['as_of']}.")


if __name__ == "__main__":
    main()
