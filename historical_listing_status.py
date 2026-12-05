"""Rebuild October 2026 pre-open listing eligibility for the fixed September universe."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.request import urlopen

from backtest_engine import cutoff_at, instant, is_session
from publish_snapshot import gh_api
from secsource import SecClient
from stock_directory import build_directory

REPO = "supermodo/us-markets-timemachine"
BASE_SHA = "d95d3e7c11c090f02ea6738f3c0d97b3afe61d84"
START, END = date(2026, 10, 1), date(2026, 10, 30)
FILE_MATCH = re.compile(r"data/(nasdaq/nasdaqtraded|edgar/company_tickers_exchange)/2026/2026-\d\d-\d\d(?:\.txt)?\.gz$")


def identity_changes(baseline, vintage):
    """Keep only the original (symbol, CIK) pairs present in today's eligible listings."""
    current = {row["symbol"]: row["cik"] for row in vintage["stocks"]}
    fixed = {r["symbol"]: r["cik"] for r in baseline["stocks"] if r["cik"]}
    excluded = {}
    for symbol, cik in sorted(fixed.items()):
        if symbol not in current:
            excluded[symbol] = "not listed"
        elif current[symbol] is None:
            excluded[symbol] = "no CIK match"
        elif current[symbol] != cik:
            excluded[symbol] = "different CIK " + current[symbol]
    return excluded


def eligible_directory(directory, control, entry_date):
    day = control["days"][str(entry_date)]
    return {**directory, "as_of": day["available_at"],
            "stocks": [r for r in directory["stocks"] if r["cik"] and r["symbol"] not in day["excluded"]]}


def run_catalog(gh, cache):
    """Use GitHub's successful push step as a server-clock upper bound on publication."""
    def api(key, suffix, jq):
        path = cache / (key + ".json")
        if not path.exists():
            data = gh_api(gh, "repos/" + REPO + "/" + suffix, jq=jq)
            path.write_text(json.dumps(data))
        return json.loads(path.read_bytes())

    commits = api("commits", "commits?since=2026-09-29T00:00:00Z&until=2026-10-31T00:00:00Z&per_page=100",
                  "map({sha,parents:[.parents[].sha],t:.commit.committer.date,msg:.commit.message})")
    runs = api("runs", "actions/workflows/daily.yml/runs?created=2026-09-29..2026-10-30&per_page=100",
               "[.workflow_runs[]|{id,head_sha,run_started_at,updated_at}]")
    if len(runs) >= 100 or len(commits) >= 100:
        raise ValueError("Incomplete archive catalog")
    def receipt(commit):
        matches = [r for r in runs if r["head_sha"] in commit["parents"]
                   and r["run_started_at"] <= commit["t"] <= r["updated_at"]]
        if len(matches) != 1:
            raise ValueError("Could not associate archive commit with a unique GitHub run")
        run, = matches
        jobs = api(str(run["id"]), f"actions/runs/{run['id']}/jobs?per_page=100",
                   '[.jobs[]|select(.name=="commit" and .conclusion=="success")|. as $job|.steps[]|'
                   'select(.name=="Commit + push aggregated data" and .conclusion=="success")|'
                   '{available_at:.completed_at,started_at:.started_at,receipt:$job.html_url}]')
        if len(jobs) != 1 or not jobs[0]["started_at"] <= commit["t"] <= jobs[0]["available_at"]:
            raise ValueError("Missing or inconsistent archive push receipt for " + commit["sha"])
        files = api(commit["sha"], "commits/" + commit["sha"],
                    '[.files[]|select(.status=="added" and (.filename|test("nasdaqtraded/|company_tickers_exchange/")))'
                    '|{path:.filename,blob:.sha}]')
        assets = {}
        for f in files:
            if FILE_MATCH.fullmatch(f["path"]):
                source = f["path"].split("/")[1]
                if source in assets:
                    raise ValueError("Ambiguous dated files in " + commit["sha"])
                assets[source] = {**f, "commit": commit["sha"], "available_at": jobs[0]["available_at"],
                                  "receipt": jobs[0]["receipt"]}
        return assets
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(receipt, [c for c in commits if c["msg"].startswith("snapshot: ")]))


def latest_assets(catalog, cutoff):
    result = {}
    for source in ("nasdaq", "edgar"):
        candidates = [batch[source] for batch in catalog if source in batch
                      and instant(batch[source]["available_at"]) <= cutoff]
        if not candidates:
            raise ValueError("Missing dated listing source " + source)
        result[source] = max(candidates, key=lambda f: instant(f["available_at"]))
    return result


def build_control(cache):
    cache.mkdir(exist_ok=True, parents=True)
    catalog = run_catalog(shutil.which("gh"), cache)
    ssl_context = SecClient().context
    def read(asset):
        blob = asset["blob"]
        path = cache / (blob + ".gz")
        if not path.exists():
            url = f"https://raw.githubusercontent.com/{REPO}/{asset['commit']}/{asset['path']}"
            with urlopen(url, context=ssl_context, timeout=40) as res:
                path.write_bytes(res.read())
        payload = path.read_bytes()
        git_object = f"blob {len(payload)}\0".encode() + payload
        if hashlib.sha1(git_object).hexdigest() != blob:
            raise ValueError("Snapshot content does not match its immutable Git object")
        return gzip.decompress(payload)
    baseline_batch, = [b for b in catalog if b.get("nasdaq", {}).get("commit") == BASE_SHA]
    baseline = build_directory(read(baseline_batch["nasdaq"]), read(baseline_batch["edgar"]))
    base_count = sum(bool(r["cik"]) for r in baseline["stocks"])
    sessions = [START + timedelta(days=i) for i in range((END - START).days + 1)
                if is_session(START + timedelta(days=i))]
    per_day = {d: latest_assets(catalog, cutoff_at(d)) for d in sessions}
    assets = {f["blob"]: f for batch in per_day.values() for f in batch.values()}
    with ThreadPoolExecutor(max_workers=4) as pool:
        files = dict(zip(assets, pool.map(read, assets.values())))
    days = {}
    sources = {}
    for day, batch in per_day.items():
        listing, sec = batch["nasdaq"], batch["edgar"]
        vintage = build_directory(files[listing["blob"]], files[sec["blob"]])
        if instant(vintage["as_of"]) > instant(listing["available_at"]):
            raise ValueError("Nasdaq creation time postdates its archive")
        excluded = identity_changes(baseline, vintage)
        refs = {}
        for key, f in batch.items():
            src_id = f["commit"][:12] + "-" + key
            refs[key] = src_id
            sources[src_id] = {**f, "url": f"https://github.com/{REPO}/blob/{f['commit']}/{f['path']}"}
        days[day.isoformat()] = {"available_at": max(listing["available_at"], sec["available_at"]),
                                 "listing_created_at": vintage["as_of"], "sources": refs,
                                 "eligible_count": base_count - len(excluded), "excluded": excluded}
    return {"schema_version": 1, "archive": REPO, "base_commit": BASE_SHA, "base_as_of": baseline["as_of"],
            "base_matched": base_count, "base_unmatched": len(baseline["stocks"]) - base_count,
            "sources": sources, "days": days}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = build_control(args.cache)
    args.output.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n")
    print(f"Wrote listing controls for {len(data['days'])} sessions.")
