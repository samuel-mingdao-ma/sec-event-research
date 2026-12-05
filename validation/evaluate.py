"""Score full, unmodified filings with pre-labelled cases. No network access needed."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from extractor import extract


def bounds(row):
    return (int(row["year"]), round(float(row["low"])), round(float(row["high"])))


def direction(old, new):
    change = sum(new) - sum(old)
    return "up" if change > 0 else "down" if change < 0 else "unchanged"


def dump_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def ratio(count):
    return f"{count['correct']}/{count['total']}"


def evaluate(folder, parser_path=None, out=None):
    out = out or folder
    out.mkdir(parents=True, exist_ok=True)
    parse = extract
    parser_path = Path(parser_path or PROJECT / "extractor.py").resolve()
    if parser_path != PROJECT / "extractor.py":
        spec = importlib.util.spec_from_file_location("archived_extractor", parser_path)
        if spec is None or spec.loader is None:
            raise ValueError(f"Cannot import parser {parser_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        parse = module.extract
    labels = json.loads((folder / "gold.json").read_bytes())
    sources = json.loads((folder / "sources.json").read_bytes())
    by_id = {g["id"]: g for g in labels}
    if len(by_id) != len(labels):
        raise ValueError("Repeated labelled document ID")
    rows, metrics = [], {}

    def grade(metric, good):
        counts = metrics.setdefault(metric, {"correct": 0, "total": 0})
        counts["total"] += 1
        counts["correct"] += bool(good)
        return bool(good)

    states, guesses = {}, {}
    for g in labels:
        sid = g["id"]
        src = sources[sid]
        raw = (folder / src["file"]).read_bytes()
        if sha256(raw).hexdigest() != src["sha256"]:
            raise ValueError(f"File checksum mismatch: {sid}")
        guesses[sid] = parse(raw)
    timefield = lambda s: s.get("accepted_utc") or s.get("filed_date") or ""
    for g in sorted(labels, key=lambda r: (timefield(sources[r["id"]]), r["id"])):
        sid = g["id"]
        issuer = g["issuer"]
        src = sources[sid]
        pred = guesses[sid]
        expected = [] if g["status"] == "skip" else [g] + g.get("additional_ranges", [])
        gold_bounds = Counter(bounds(x) for x in expected)
        predicted_bounds = Counter(bounds(x) for x in pred)
        exact = gold_bounds == predicted_bounds
        overlap = (gold_bounds & predicted_bounds).total()
        grade("exact_documents", exact)
        for i in range(gold_bounds.total()):
            grade("range_recall", i < overlap)
        for i in range(predicted_bounds.total()):
            grade("range_precision", i < overlap)
        checks = {"current": exact}
        if not expected:
            grade("skip_specificity", not pred)
        else:
            # Field endpoints are scored strictly, using the best single row of the correct year.
            year_matches = [r for r in pred if r["year"] == g["year"]]
            grade("main_year", bool(year_matches))
            for field in ("low", "high"):
                grade("main_" + field, any(round(r[field]) == g[field] for r in year_matches))
        actual_events = {}
        for r in pred:
            year, lo, hi = bounds(r)
            current = (lo, hi)
            old = None
            if r.get("prior_low") is not None and r.get("prior_high") is not None:
                old = (round(r["prior_low"]), round(r["prior_high"]))
            if old is None:
                old = states.get((issuer, year))
            actual_events[year] = (old, current, direction(old, current) if old else "observation")
            states[(issuer, year)] = current
        route = None
        if expected:
            want = (g["low"], g["high"])
            prev = g.get("prior_in_doc")
            prior_id = g.get("prior_doc")
            if prev is not None:
                checks["in_doc"] = grade("in_doc_old_and_new", any(
                    bounds(r) == bounds(g)
                    and r.get("prior_low") is not None and r.get("prior_high") is not None
                    and [round(r["prior_low"]), round(r["prior_high"])] == prev
                    for r in pred))
            if prior_id:
                earlier = by_id[prior_id]
                matching_earlier = [x for x in [earlier] + earlier.get("additional_ranges", [])
                                    if x.get("year") == g["year"]]
                if earlier["issuer"] != issuer or len(matching_earlier) != 1:
                    raise ValueError(f"Non-comparable predecessor for {sid}")
                earlier = matching_earlier[0]
                if timefield(sources[prior_id]) >= timefield(src):
                    raise ValueError(f"Missing or non-chronological source dates for pair {sid}")
                checks["paired"] = grade("two_document_old_and_new",
                    bounds(g) in predicted_bounds and any(bounds(r) == bounds(earlier) for r in guesses[prior_id]))
                if prev is None:
                    prev = [earlier["low"], earlier["high"]]
            route = actual_events.get(g["year"])
            observed_status = route[2] if route else "miss"
            if prev is not None:
                if g["status"] != direction(prev, want):
                    raise ValueError(f"Contradictory labelled direction in {sid}")
                success = (exact and route is not None and route[0] == tuple(prev)
                           and route[2] == g["status"])
                checks["change"] = grade("end_to_end_old_new_direction", success)
                grade("end_to_end_" + g["status"], success)
                grade("direction_only", observed_status == g["status"])
            elif g["status"] in ("initial", "snapshot"):
                grade("baseline_observations", exact and observed_status == "observation")
            else:
                # A source may explicitly say 'reaffirmed' although no earlier numeric record was provided.
                grade("worded_direction_without_numeric_anchor", exact and observed_status == g["status"])
        else:
            observed_status = "skip" if not pred else "extra"
        rows.append({"id": sid, "issuer": issuer, "expected": g, "checks": checks,
                     "observed_status": observed_status, "estimated_prior": route[0] if route else None,
                     "predictions": pred, "sec_url": src["sec_url"]})
    result = {"documents": len(rows), "issuers": sorted({r["issuer"] for r in rows}),
              "extractor_sha256": sha256(parser_path.read_bytes()).hexdigest(),
              "gold_sha256": sha256((folder / "gold.json").read_bytes()).hexdigest(),
              "metrics": metrics, "rows": rows}
    dump_json(out / "results.json", result)
    metric_labels = {
        "exact_documents": "Filings with all expected ranges or a correct skip",
        "range_recall": "Expected ranges captured exactly (recall)",
        "range_precision": "Reported ranges that match exactly (precision)",
        "skip_specificity": "Filings correctly skipped",
        "main_year": "Primary range with the correct fiscal year",
        "main_low": "Primary range with the correct year and lower bound",
        "main_high": "Primary range with the correct year and upper bound",
        "baseline_observations": "Initial and snapshot observations identified correctly",
        "in_doc_old_and_new": "Prior and current ranges within one filing",
        "two_document_old_and_new": "Prior and current ranges across paired filings",
        "end_to_end_old_new_direction": "Exact prior range, current range and direction",
        "end_to_end_up": "Fully matched increases",
        "end_to_end_down": "Fully matched decreases",
        "end_to_end_unchanged": "Fully matched unchanged midpoints",
        "direction_only": "Changes with the correct direction",
        "worded_direction_without_numeric_anchor": "Stated direction without a numeric baseline",
    }
    report = [
        "# SEC Revenue Guidance Extraction Results", "",
        f"This sample covers {len(rows)} filings from {len(result['issuers'])} issuers. All amounts are in US dollars.", "",
        "| Metric | Correct / total |", "|---|---:|",
    ]
    for key, count in metrics.items():
        report.append(f"| {metric_labels[key]} | {ratio(count)} |")
    report += [
        "",
        "An exact range matches the fiscal year and both bounds. Recall uses every expected range "
        "as its denominator. Precision uses every range the extractor reported.",
        "",
        "The single-filing and paired-filing checks can cover the same event. End-to-end scoring "
        "processes filings in chronological order and uses an explicit prior range or the last "
        "successfully extracted range for the same issuer and fiscal year. A match requires all four "
        "bounds and the direction of the midpoint change. Initial and snapshot cases are scored as "
        "starting observations.", "",
        "✓ = pass, ✗ = miss, — = not applicable", "",
        "| SEC filing | Reference label | Current range or skip | Both ranges in one filing | "
        "Both ranges across filings | End-to-end change |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        marks = [("✓" if r["checks"][k] else "✗") if k in r["checks"] else "—" for k in ("current","in_doc","paired","change")]
        report.append(f"| [{r['id']}]({r['sec_url']}) | {r['expected']['status']} | " + " | ".join(marks) + " |")
    report += [
        "",
        "Review the reference labels and their rationale in `gold.json`, extracted evidence and errors "
        "in `results.json`, and source URLs, local filenames and checksums in `sources.json`.",
    ]
    (out / "report.md").write_text("\n".join(report) + "\n")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("corpus", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    p.add_argument("--parser", type=Path, help="Evaluate a saved parser file.")
    p.add_argument("--out", type=Path, help="Write reports here instead of the corpus directory.")
    args = p.parse_args()
    result = evaluate(args.corpus, args.parser, args.out)
    print(json.dumps({"documents": result["documents"], "issuers": len(result["issuers"]),
                      "metrics": result["metrics"]}, ensure_ascii=False, indent=2))
