"""Export a small, public, read-only projection of the SEC research journal."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from store import DEFAULT_DB, recent_guidance


ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "docs/data/v1/snapshot.json"
# Only EDGAR document/index paths may become clickable links on the public site.
SEC_DOCUMENT = re.compile(r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[A-Za-z0-9_.-]+")
ACCESSION = re.compile(r"\d{10}-\d{2}-\d{6}")
VALIDATION_KEYS = ("correct_ranges", "reported_ranges", "total_ranges", "correct_changes",
                   "total_changes", "holdout_filings")
AMOUNT_KEYS = ("old_low", "old_high", "low", "high")


def utc(value):
    if value is None:
        return None
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Public timestamps must have a timezone")
    return stamp.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sec_link(value):
    if not isinstance(value, str) or not SEC_DOCUMENT.fullmatch(value):
        raise ValueError("Expected an official SEC filing or exhibit URL")
    return value


def public_event(source):
    """Use the same field, range and link rules for live events and exhibits."""
    amounts = {key: source[key] for key in AMOUNT_KEYS}
    basis = source["basis"]
    if basis not in {"explicit", "observed", "range_only"}:
        raise ValueError("Unknown comparison basis")
    for low_key, high_key in (("low", "high"), ("old_low", "old_high")):
        lo, hi = amounts[low_key], amounts[high_key]
        if lo is None and hi is None and low_key == "old_low" and basis == "range_only":
            continue
        if not all(isinstance(n, (int, float)) and math.isfinite(n) for n in (lo, hi)) or not 0 < lo <= hi:
            raise ValueError("Expected numeric comparable positive USD bounds")

    sec_url = sec_link(source["sec_url"])
    if basis == "range_only":
        if amounts["old_low"] is not None or source["prior_sec_url"] is not None:
            raise ValueError("An observation without a predecessor cannot cite a previous range")
        direction, prior_url = "range_only", None
    else:
        prior_url = sec_link(source["prior_sec_url"])
        if basis == "explicit" and prior_url != sec_url:
            raise ValueError("An explicit prior must cite the same document")
        diff = (amounts["low"] + amounts["high"]) - (amounts["old_low"] + amounts["old_high"])
        direction = "up" if diff > 0 else "down" if diff < 0 else "unchanged"

    return {
        "id": str(source["id"]),
        "company": str(source["company"]),
        "fiscal_year": int(source["fiscal_year"]),
        "accepted_at": utc(source["accepted_at"]),
        "sec_url": sec_url,
        **amounts,
        "direction": direction,
        "basis": basis,
        "prior_sec_url": prior_url,
        "evidence": " ".join(str(source["evidence"]).split())[:420],
    }


def live_data(db_path):
    # mode=ro prevents creating an empty replacement database after a path typo.
    address = Path(db_path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(address, uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        rows = db.execute("""SELECT company,form,accession,accepted_at,first_seen_at,index_url
                             FROM filings WHERE form IN ('8-K','8-K/A','6-K','6-K/A')
                             ORDER BY COALESCE(accepted_at,source_updated_at,first_seen_at) DESC,
                                      accession DESC LIMIT 100""").fetchall()
        filings = []
        for row in rows:
            if not ACCESSION.fullmatch(row["accession"]):
                raise ValueError("Malformed filing accession")
            filings.append({
                "company": row["company"], "form": row["form"], "accession": row["accession"],
                "accepted_at": utc(row["accepted_at"]), "first_seen_at": utc(row["first_seen_at"]),
                "sec_url": sec_link(row["index_url"]),
            })
        guidance = []
        for row in recent_guidance(db, limit=100):
            basis = {"explicit_in_document": "explicit", "versus_last_observed_filing": "observed",
                     None: "range_only"}[row["comparison_basis"]]
            guidance.append(public_event({
                "id": f'{row["accession"]}-{row["id"]}', "company": row["company"],
                "fiscal_year": row["fiscal_year"], "accepted_at": row["accepted_at"],
                "sec_url": row["url"], "low": row["low_usd"], "high": row["high_usd"],
                "old_low": row["prior_low_usd"], "old_high": row["prior_high_usd"],
                "prior_sec_url": row["prior_url"], "basis": basis, "evidence": row["evidence"],
            }))
        last = db.execute("""SELECT MAX(finished_at) FROM polls
                             WHERE ok=1 AND source IN ('8-K','6-K')""").fetchone()[0]
        return filings, guidance, utc(last)
    finally:
        db.close()


def diverse_examples(candidates, limit=20):
    """Include rare downward revisions and multiple issuers before repeating a group."""
    groups = defaultdict(list)
    for item in sorted(candidates, key=lambda i: i["accepted_at"], reverse=True):
        groups[(item["company"], item["direction"])].append(item)
    selected = []
    while groups and len(selected) < limit:
        for key in list(groups):
            selected.append(groups[key].pop(0))
            if not groups[key]:
                del groups[key]
            if len(selected) == limit:
                break
    return sorted(selected, key=lambda i: (i["accepted_at"], i["id"]), reverse=True)


def release_reference():
    examples = []
    metrics = dict.fromkeys(VALIDATION_KEYS, 0)
    for name in ("extended_a", "extended_b"):
        folder = ROOT / "validation" / name
        result = json.loads((folder / "results.json").read_bytes())
        sources = json.loads((folder / "sources.json").read_bytes())
        scores = result["metrics"]
        metrics["correct_ranges"] += scores["range_precision"]["correct"]
        metrics["reported_ranges"] += scores["range_precision"]["total"]
        metrics["total_ranges"] += scores["range_recall"]["total"]
        metrics["correct_changes"] += scores["end_to_end_old_new_direction"]["correct"]
        metrics["total_changes"] += scores["end_to_end_old_new_direction"]["total"]
        metrics["holdout_filings"] += result["documents"]
        for row in result["rows"]:
            if row["checks"].get("change") is not True:
                continue
            source = sources[row["id"]]
            gold = row["expected"]
            predicted = next(p for p in row["predictions"]
                             if (p["year"], round(p["low"]), round(p["high"])) == (gold["year"], gold["low"], gold["high"]))
            prior = row["estimated_prior"]
            if predicted["prior_low"] is not None:
                prior_url, basis = source["sec_url"], "explicit"
            else:
                prior_url, basis = sources[gold["prior_doc"]]["sec_url"], "observed"
            company = source.get("issuer", row["issuer"])
            if company == row["issuer"]:
                company = {"MRK":"Merck & Co., Inc.", "AMGN":"Amgen Inc."}.get(company,company)
            if company != row["issuer"]:
                company += " (" + row["issuer"] + ")"
            event = public_event({
                "id": row["id"], "company": company, "fiscal_year": predicted["year"],
                "accepted_at": source["accepted_utc"], "sec_url": source["sec_url"],
                "old_low": prior[0], "old_high": prior[1], "low": round(predicted["low"]), "high": round(predicted["high"]),
                "basis": basis, "prior_sec_url": prior_url, "evidence": predicted["evidence"],
            })
            if event["direction"] != row["observed_status"]:
                raise ValueError("Published change must match the verified prediction")
            examples.append(event)
    return diverse_examples(examples), metrics


def reference_from(path):
    if path is None:
        if (ROOT / "validation/extended_a/results.json").is_file():
            return release_reference()
        # Public checkouts ship the allowlisted, frozen reference inside the snapshot.
        path = DEFAULT_OUTPUT
    data = json.loads(Path(path).read_bytes())
    if data.get("schema_version") != 1:
        raise ValueError("Expected version 1 reference snapshot")
    examples = [public_event(row) for row in data["examples"]]
    metrics = {key: data["validation"][key] for key in VALIDATION_KEYS}
    if not all(type(value) is int and value >= 0 for value in metrics.values()):
        raise ValueError("Invalid benchmark counts")
    return examples, metrics


def export(db_path, output, reference_snapshot=None):
    """Replace the public artifact atomically when its public research content changes."""
    output = Path(output)
    examples, validation = reference_from(reference_snapshot)
    filings, guidance, last_poll = live_data(db_path)
    payload = {"schema_version": 1, "filings": filings, "guidance": guidance,
               "examples": examples, "validation": validation}
    if output.exists():
        current = json.loads(output.read_bytes())
        content = {k:v for k,v in current.items() if k not in {"latest_poll_at","generated_at"}}
        if content == payload:
            return False
    payload["generated_at"] = utc(datetime.now(timezone.utc).isoformat())
    payload["latest_poll_at"] = last_poll
    output.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False) + "\n").encode("utf-8")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent,delete=False) as file:
            temp = Path(file.name)
            file.write(raw)
        os.chmod(temp, 0o644)
        temp.replace(output)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=DEFAULT_DB)
    parser.add_argument("--output",type=Path,default=DEFAULT_OUTPUT)
    parser.add_argument("--reference-snapshot",type=Path)
    args = parser.parse_args()
    changed = export(args.db,args.output,args.reference_snapshot)
    print("Snapshot updated" if changed else "Snapshot unchanged")
