"""Build the public backtest from successful Pages releases and dated price observations."""
import argparse
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3

from backtest_engine import evaluate, instant, snapshot_holdings, summarize, utc_text
from publish_snapshot import RANKINGS_FILE, SUPPORT, asset_bytes, gh_api

CACHE = SUPPORT / "data/backtest"
OUTPUT = Path(__file__).resolve().parent / "docs/data/v1/backtest.json"


def encode(report):
    return (json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def compact_ranking(payload):
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported ranking snapshot schema")
    # Validate every row and every underlying evidence clock before discarding the long article records.
    snapshot_holdings(payload, instant(payload["as_of"]))
    clocks = (instant(r[key]) for row in payload["rows"] for event in row["events"]
              for r in (event, *event.get("corroboration", [])) for key in ("published_at", "available_at"))
    latest = max(clocks, default=None)
    return {**{k: payload[k] for k in ("as_of", "model_version", "listings_as_of")},
            "latest_evidence_at": utc_text(latest) if latest else None,
            "rows": [{k: row[k] for k in ("rank", "symbol", "score")} for row in payload["rows"][:10]]}


def public_versions(repo, gh, archive):
    """Cache deployment receipts and content by hash. Identical redeployments do not refresh a score."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Expected a GitHub owner/repository")
    archive.parent.mkdir(parents=True, exist_ok=True)
    base = f"repos/{repo}"
    with closing(sqlite3.connect(archive, timeout=30)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS releases (id INTEGER PRIMARY KEY, sha TEXT NOT NULL,"
                   " state TEXT NOT NULL, available TEXT, proof TEXT, blob TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS rankings (blob TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        previous = db.execute("SELECT max(id) FROM releases").fetchone()[0]
        page = 1
        while True:
            entries = gh_api(gh, f"{base}/deployments?environment=github-pages&per_page=100&page={page}",
                             jq="map({id,sha})")
            for item in entries:
                if not re.fullmatch(r"[0-9a-f]{40}", item["sha"]):
                    raise ValueError("Invalid Pages deployment commit")
                db.execute("INSERT OR IGNORE INTO releases(id,sha,state) VALUES (?,?,'pending')",
                           (item["id"], item["sha"]))
            if len(entries) < 100 or (previous and any(item["id"] <= previous for item in entries)):
                break
            page += 1

        for rid, sha in db.execute("SELECT id,sha FROM releases WHERE state='pending' ORDER BY id").fetchall():
            statuses = gh_api(gh, f"{base}/deployments/{rid}/statuses?per_page=100",
                              jq="map({state,created_at,target_url,environment_url})")
            successful = [s for s in statuses if s["state"] == "success" and s["environment_url"]]
            if not successful:
                if statuses and statuses[0]["state"] in ("error", "failure", "inactive"):
                    db.execute("UPDATE releases SET state='failed' WHERE id=?", (rid,))
                continue
            receipt = min(successful, key=lambda s: instant(s["created_at"]))
            tree = gh_api(gh, f"{base}/git/trees/{sha}?recursive=1",
                          jq='{truncated, files:[.tree[]|select(.path=="' + RANKINGS_FILE + '")|.sha]}')
            if tree["truncated"]:
                raise ValueError("Git tree incomplete, ranking availability unknown")
            blob = next(iter(tree["files"]), None)
            if blob and not db.execute("SELECT 1 FROM rankings WHERE blob=?", (blob,)).fetchone():
                compact = compact_ranking(json.loads(asset_bytes(repo, gh, {"sha": blob})))
                if instant(compact["as_of"]) > instant(receipt["created_at"]):
                    raise ValueError("Ranking timestamp follows its deployment")
                db.execute("INSERT INTO rankings VALUES (?,?)", (blob, encode(compact).decode()))
            db.execute("UPDATE releases SET state='done',available=?,proof=?,blob=? WHERE id=?",
                       (receipt["created_at"], receipt["target_url"], blob, rid))

        snapshots = []
        prior_blob = None
        for sha, released, proof, blob, payload in db.execute(
                "SELECT r.sha,r.available,r.proof,r.blob,k.payload FROM releases r "
                "LEFT JOIN rankings k ON k.blob=r.blob WHERE state='done' ORDER BY available,id"):
            if blob and blob != prior_blob:
                snapshots.append(dict(json.loads(payload), published_at=released, proof_url=proof,
                                      source_url=f"https://github.com/{repo}/blob/{sha}/{RANKINGS_FILE}"))
            prior_blob = blob
        return snapshots


def study(snapshots, now, cache_dir, *, first_session=None, last_session=None, previous=None, prior_prices=None):
    bounds = dict(first_session=first_session, last_session=last_session)
    # Discover required instruments from the frozen rankings, before consulting the price vendor.
    pending = evaluate(snapshots, {}, now, **bounds)
    old = {c["entry_date"]: c for c in (previous or {}).get("cohorts", [])}
    carried = {}
    for cohort in pending["cohorts"]:
        previous_cohort = old.get(cohort["entry_date"])
        if previous_cohort and previous.get("method") == pending["method"] and all(
                cohort[k] == previous_cohort[k] for k in ("status", "source_url", "ranking_as_of", "holdings")):
            for h, outcome in previous_cohort["outcomes"].items():
                if outcome["status"] == "complete" and cohort["outcomes"][h]["status"] == "missing_prices":
                    carried[cohort["entry_date"], h] = outcome
                    cohort["outcomes"][h] = outcome
    eligible = [c for c in pending["cohorts"] if any(o["status"] == "missing_prices" for o in c["outcomes"].values())]
    source, measured = prior_prices, pending
    if eligible:
        symbols = sorted({"SPY"} | {h["symbol"] for c in eligible for h in c["holdings"]})
        start = min(c["entry_date"] for c in eligible)
        end = max(o["exit_date"] for c in eligible for o in c["outcomes"].values() if o["status"] == "missing_prices")
        from backtest_prices import load_bars
        bars, source = load_bars(symbols, start, end, cache_dir / "prices.sqlite3")
        measured = evaluate(snapshots, bars, now, **bounds)
        for cohort in measured["cohorts"]:
            for h, outcome in cohort["outcomes"].items():
                if (cohort["entry_date"], h) in carried:
                    cohort["outcomes"][h] = carried[cohort["entry_date"], h]
                elif outcome["status"] == "complete":
                    outcome["price_revision"] = source["revision"]
                elif outcome["status"] == "missing_prices" and outcome["exit_date"] > source["source_through"]:
                    # The vendor may release end-of-day data after the exchange closes.
                    outcome.update(status="pending", missing_symbols=[])
    measured["horizons"] = [summarize(measured["cohorts"], h) for h in measured["method"]["horizons"]]
    return measured, source


def build_report(repo, gh, cache_dir, *, historical_inputs=None, previous=None, now=None):
    now = instant(now or datetime.now(timezone.utc))
    key = hashlib.sha256(repo.lower().encode()).hexdigest()[:16]
    versions = public_versions(repo, gh, cache_dir / f"pages-{key}.sqlite3")
    if not versions:
        raise ValueError("No public deployment of the ranking was found")
    live, prices = study(versions, now, cache_dir, previous=(previous or {}).get("live"),
                         prior_prices=(previous or {}).get("price_source"))
    receipts = {s["source_url"]: s["proof_url"] for s in versions}
    for cohort in live["cohorts"]:
        cohort["proof_url"] = receipts.get(cohort["source_url"])
    historical = previous.get("historical") if previous else None
    if historical_inputs is not None:
        raw_inputs = Path(historical_inputs).read_bytes()
        inputs = json.loads(raw_inputs)
        historical, historical_prices = study(inputs["snapshots"], now, cache_dir,
                                             first_session=date.fromisoformat(inputs["first_session"]),
                                             last_session=date.fromisoformat(inputs["last_session"]))
        # These decisions were calculated retrospectively. Never label their cutoffs as a public release.
        historical.update(first_public_at=None, study_type="historical_reconstruction")
        rows_at = {instant(s["as_of"]): {r["symbol"]: r for r in s["rows"]} for s in inputs["snapshots"]}
        for cohort in historical["cohorts"]:
            cohort["published_at"] = None
            if cohort["ranking_as_of"]:
                rows = rows_at[instant(cohort["ranking_as_of"])]
                for holding in cohort["holdings"]:
                    holding["evidence"] = [{k: event[k] for k in ("title", "url", "available_at")}
                                           for event in rows[holding["symbol"]].get("events", [])]
        audit = inputs["audit"]
        filing_count = sum(audit["coverage"][k] for k in (
            "fixed_panel_filings", "additional_headline_matched_filings", "additional_text_screened_filings"))
        historical["coverage_summary"] = (
            f"The reconstruction reviewed {filing_count:,} original SEC filings and used "
            f"{len(audit['external_news']['events'])} archived issuer news signals. "
            "Historical news coverage is partial. Every selection uses a listing and issuer match available before the open.")
        historical.update(scope=inputs["scope"], universe=inputs["universe"], sources=inputs["sources"],
                          input_sha256=hashlib.sha256(raw_inputs).hexdigest(),
                          price_source=historical_prices, first_session=inputs["first_session"],
                          last_session=inputs["last_session"])
    return {"schema_version": 1, "as_of": utc_text(now), "live": live, "historical": historical,
            "price_source": prices}


def changed(old, new):
    # A new run clock alone does not change the decisions or the measured outcomes.
    def comparable(report):
        return {**report, "as_of": None, "live": {**report["live"], "as_of": None},
                "price_source": None}
    return comparable(old) != comparable(new)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="samuel-mingdao-ma/sec-event-research")
    parser.add_argument("--cache-dir", type=Path, default=CACHE)
    parser.add_argument("--historical-inputs", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    previous = json.loads(args.output.read_bytes()) if args.output.exists() else None
    report = build_report(args.repo, shutil.which("gh"), args.cache_dir, previous=previous,
                          historical_inputs=args.historical_inputs)
    args.output.write_bytes(encode(report))
    print(f"Wrote {args.output} with {len(report['live']['cohorts'])} published-ranking cohorts.")


if __name__ == "__main__":
    main()
