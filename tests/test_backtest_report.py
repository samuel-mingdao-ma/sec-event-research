import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import backtest_report as report


def ranking():
    clock = "2026-12-04T19:20:00Z"
    return {"schema_version": 1, "model_version": "event-score-v1", "as_of": clock, "listings_as_of": clock,
            "rows": [{"rank": i + 1, "symbol": f"EQ{i}", "score": 1, "events": [
                {"published_at": clock, "available_at": clock}]} for i in range(10)]}


class ReportTests(unittest.TestCase):
    def test_uses_first_successful_deployment_and_rechecks_pending(self):
        body = json.dumps(ranking()).encode()
        blob = hashlib.sha1(b"blob " + str(len(body)).encode() + b"\0" + body).hexdigest()
        items = [{"id": i, "sha": str(i)*40} for i in (4, 3, 2, 1)]
        finish = False
        def api(gh, url, jq=None):
            if "/deployments?" in url:
                return items
            if "/statuses?" in url:
                i = int(url.split("/deployments/")[1][0])
                if i == 4 and not finish:
                    return [{"state":"in_progress"}]
                if i == 2:
                    return [{"state":"failure"}]
                return [{"state":"success", "created_at": f"2026-12-04T19:2{i}:00Z",
                         "environment_url":"https://example.org", "target_url": f"https://github.com/proof/{i}"}]
            return {"truncated": False, "files": [] if url.split("/trees/")[1][0] == "1" else [blob]}

        with TemporaryDirectory() as temp, patch.object(report, "gh_api", side_effect=api), \
                patch.object(report, "asset_bytes", return_value=body) as read:
            archive = Path(temp)/"archive.sqlite"
            versions = report.public_versions("u/r", "gh", archive)
            self.assertEqual([s["published_at"] for s in versions], ["2026-12-04T19:23:00Z"])
            finish = True
            self.assertEqual(report.public_versions("u/r", "gh", archive), versions)
            self.assertEqual(versions[0]["proof_url"], "https://github.com/proof/3")
            read.assert_called_once()

    def test_future_corroboration_cannot_enter_a_compact_rank(self):
        payload = ranking()
        payload["rows"][-1]["events"][0]["corroboration"] = [
            {"published_at":payload["as_of"], "available_at":"2026-12-05T00:00:00Z"}]
        with self.assertRaisesRegex(ValueError, "after"):
            report.compact_ranking(payload)

    def test_closed_session_waits_for_vendor_and_passes_unpruned_tickers(self):
        snapshot = dict(ranking(), published_at="2026-12-04T20:00:00Z", source_url="https://example.org/")
        with TemporaryDirectory() as temp, patch("backtest_prices.load_bars", return_value=(
                {}, {"source_through":"2026-12-04"})) as fetch:
            live, _ = report.study([snapshot], "2026-12-07T23:00:00Z", Path(temp))
        self.assertEqual(set(fetch.call_args.args[0]), {"SPY", *(r["symbol"] for r in snapshot["rows"])})
        self.assertEqual(live["horizons"][0]["pending"], 1)
        self.assertEqual(live["horizons"][0]["missing_prices"], 0)

    def test_completed_windows_keep_the_price_revision_and_avoid_repeat_requests(self):
        snapshot = dict(ranking(), published_at="2026-12-04T20:00:00Z", source_url="https://example.org/r1")
        symbols = ["SPY", *(r["symbol"] for r in snapshot["rows"])]
        bars = {symbol: {"2026-12-07": {"open": 10, "close": 11}} for symbol in symbols}
        meta = {"source_through": "2026-12-07", "revision": "v1"}
        with TemporaryDirectory() as temp, patch("backtest_prices.load_bars", return_value=(bars, meta)) as fetch:
            live, source = report.study([snapshot], "2026-12-07T23:00:00Z", Path(temp))
            frozen, _ = report.study([snapshot], "2026-12-08T12:00:00Z", Path(temp), previous=live, prior_prices=source)
            fetch.assert_called_once()
        self.assertEqual(frozen["horizons"], live["horizons"])
        self.assertEqual(frozen["cohorts"][0]["outcomes"]["1"]["price_revision"], "v1")

    def test_published_historical_report_matches_its_dated_inputs(self):
        public = Path(__file__).resolve().parents[1] / "docs/data/v1"
        inputs = (public / "backtest-replay-inputs.json").read_bytes()
        historical = json.loads((public / "backtest.json").read_bytes())["historical"]
        self.assertEqual(historical["input_sha256"], hashlib.sha256(inputs).hexdigest())
        snapshots = json.loads(inputs)["snapshots"]
        self.assertEqual(len(historical["cohorts"]), len(snapshots))
        for cohort, snap in zip(historical["cohorts"], snapshots, strict=True):
            self.assertEqual(cohort["cutoff_at"], report.utc_text(snap["as_of"]))
            self.assertIsNone(cohort["published_at"])
            selected = report.snapshot_holdings(snap, report.instant(snap["as_of"]))
            self.assertEqual([r["symbol"] for r in selected], [r["symbol"] for r in cohort["holdings"]])
            for result in cohort["outcomes"].values():
                if result["status"] == "complete":
                    self.assertEqual(len(selected), 10)
                    self.assertAlmostEqual(result["net_return"] - result["spy_return"], result["excess"])
                    self.assertEqual(result["price_revision"], historical["price_source"]["revision"])
                else:
                    self.assertIsNone(result["excess"])
        for horizon in historical["horizons"]:
            self.assertEqual(horizon, report.summarize(historical["cohorts"], horizon["sessions"]))
