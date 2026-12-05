from datetime import date, datetime, timezone
import unittest

from backtest_engine import close_at, evaluate, first_cutoff_on_or_after, instant, is_session, select_cohorts


def snapshot(public, scored=None, symbols=None):
    if symbols is None:
        symbols = [f"T{i}" for i in range(1, 11)]
    return {
        "model_version": "event-score-v1", "as_of": scored or public, "published_at": public,
        "source_url": "https://example.org/archived-ranking",
        "rows": [{"rank": i, "symbol": symbol} for i, symbol in enumerate(symbols, 1)],
    }


def daily_bars(symbols, prices):
    return {symbol: {day: {"open": op, "close": cl} for day, op, cl in prices} for symbol in symbols}


class DailyTopTenTest(unittest.TestCase):
    def test_saturday_release_is_provisional_and_unmatured_with_future_bars_present(self):
        sat = "2026-12-05T19:55:00Z"
        report = evaluate([snapshot(sat)], {}, sat)
        self.assertEqual(report["snapshots_used"], 1)
        cohort, = report["cohorts"]
        self.assertEqual(cohort["entry_date"], "2026-12-07")
        self.assertEqual(cohort["status"], "provisional")
        self.assertEqual([r["exit_date"] for r in cohort["outcomes"].values()],
                         ["2026-12-07", "2026-12-11", "2027-01-05"])
        self.assertTrue(all(row["mean_excess"] is None and row["pending"] == 1 for row in report["horizons"]))
        bars = daily_bars([h["symbol"] for h in cohort["holdings"]] + ["SPY"], [("2026-12-07", 1, 10)])
        before_close = evaluate([snapshot(sat)], bars, "2026-12-07T20:59:59Z")
        self.assertEqual(before_close["cohorts"][0]["status"], "formed")
        self.assertEqual(before_close["horizons"][0]["completed"], 0)

    def test_rank_and_publication_cutoffs_revised_scores_cannot_leak_backward(self):
        sat = snapshot("2026-12-05T19:55:00Z")
        at_cut = snapshot("2026-12-07T14:15:00Z")
        after_cut = snapshot("2026-12-07T14:15:00.000001Z", symbols=["NEW" + str(i) for i in range(10)])
        stale_republication = snapshot("2026-12-07T18:00:00Z", scored="2026-12-07T14:00:00Z")
        cohorts = select_cohorts([after_cut, stale_republication, at_cut, sat], "2026-12-08T16:00:00Z")
        self.assertEqual([c["published_at"] for c in cohorts], [at_cut["published_at"], after_cut["published_at"]])
        self.assertEqual(cohorts[0]["holdings"][0]["symbol"], "T1")
        self.assertEqual(cohorts[1]["holdings"][0]["symbol"], "NEW0")
        no_future = select_cohorts([sat, after_cut], "2026-12-06T10:00:00Z")
        self.assertEqual([c["published_at"] for c in no_future], [sat["published_at"]])

    def test_matching_dates_costs_equal_initial_weights_and_beats_gross_spy(self):
        snap = snapshot("2026-12-04T16:30:00Z")
        symbols = [row["symbol"] for row in snap["rows"]]
        bars = daily_bars(symbols, [("2026-12-07", 100, 110), ("2026-12-11", 40, 120)])
        bars["T1"]["2026-12-07"] = {"open": 50, "close": 100}
        bars["T1"]["2026-12-11"]["close"] = 60
        bars["SPY"] = {"2026-12-07": {"open": 100, "close": 105}, "2026-12-11": {"close": 112}}
        report = evaluate([snap], bars, "2026-12-11T21:00:00Z")
        first, fifth, twentieth = report["horizons"]
        factor = 0.999 / 1.001
        self.assertEqual((first["completed"], first["ineligible"], first["win_rate"]), (1, 4, 1))
        self.assertAlmostEqual(first["mean_net_return"], 1.19 * factor - 1)
        self.assertAlmostEqual(first["mean_spy_return"], 0.05)
        self.assertAlmostEqual(first["mean_spy_net_return"], 1.05 * factor - 1)
        self.assertAlmostEqual(fifth["mean_excess"], 1.2 * factor - 1.12)
        self.assertEqual(twentieth["pending"], 1)
        self.assertIsNone(twentieth["mean_excess"])
        self.assertEqual(sum(c["status"] == "no_snapshot" for c in report["cohorts"]), 4)

    def test_missing_delisted_prices_and_short_basket_cannot_promote_other_stocks(self):
        symbols = [f"T{i}" for i in range(12)]
        snap = snapshot("2026-12-07T12:00:00Z", symbols=symbols)
        bars = daily_bars(symbols + ["SPY"], [("2026-12-07", 100, 110)])
        del bars["T2"]
        bars["T4"]["2026-12-07"]["close"] = float("nan")
        report = evaluate([snap], bars, "2026-12-07T22:00:00Z")
        cohort, = report["cohorts"]
        self.assertEqual([h["symbol"] for h in cohort["holdings"]], symbols[:10])
        self.assertEqual(cohort["outcomes"]["1"]["missing_symbols"], ["T2", "T4"])
        self.assertEqual(report["horizons"][0]["missing_prices"], 1)
        self.assertIsNone(report["horizons"][0]["mean_excess"])
        later_short = snapshot("2026-12-07T14:10:00Z", symbols=["ONLY"])
        report = evaluate([snap, later_short], bars, "2026-12-07T22:00:00Z")
        self.assertEqual(report["cohorts"][0]["status"], "insufficient_names")
        self.assertEqual(report["horizons"][0]["ineligible"], 1)

    def test_scheduled_exceptional_closures_dst_and_short_session_close(self):
        self.assertFalse(is_session(date(2025, 1, 9)))
        self.assertFalse(is_session(date(2026, 7, 3)))
        self.assertTrue(is_session(date(2027, 12, 31)))
        self.assertEqual(first_cutoff_on_or_after(instant("2025-01-08T19:00:00Z")), date(2025, 1, 10))
        self.assertEqual(first_cutoff_on_or_after(instant("2026-03-09T13:15:00Z")), date(2026, 3, 9))
        self.assertEqual(first_cutoff_on_or_after(instant("2026-03-09T13:15:01Z")), date(2026, 3, 10))
        self.assertEqual(close_at(date(2026, 11, 27)).astimezone(timezone.utc).hour, 18)
        snap = snapshot("2026-11-25T20:00:00Z")
        report = evaluate([snap], {}, "2026-11-27T18:00:00Z")
        self.assertEqual(report["horizons"][0]["missing_prices"], 1)
        self.assertEqual(report["cohorts"][0]["entry_date"], "2026-11-27")
        with self.assertRaisesRegex(ValueError, "calendar does not cover"):
            is_session(date(2041, 10, 3))

    def test_unknown_future_calendar_leaves_unconfirmed_exit_dates_open(self):
        snap = snapshot("2028-12-28T20:00:00Z")
        actual = evaluate([snap], {}, "2028-12-29T22:00:00Z")
        self.assertEqual(actual["cohorts"][0]["outcomes"]["1"]["exit_date"], "2028-12-29")
        for horizon in ("5", "20"):
            future = actual["cohorts"][0]["outcomes"][horizon]
            self.assertIsNone(future["exit_date"])
            self.assertEqual(future["status"], "pending")

    def test_invalid_evidence_and_malformed_archives_rejected(self):
        snap = snapshot("2026-12-05T18:00:00Z")
        snap["rows"][0]["events"] = [{"available_at": "2026-12-05T19:00:00Z",
                                     "published_at": "2026-12-05T11:00:00Z"}]
        with self.assertRaisesRegex(ValueError, "contributing source"):
            evaluate([snap], {}, "2026-12-05T19:00:00Z")
        snap = snapshot("2026-12-05T18:00:00Z", symbols=["DUP", "DUP"])
        with self.assertRaisesRegex(ValueError, "repeated ticker"):
            evaluate([snap], {}, "2026-12-05T19:00:00Z")
        with self.assertRaisesRegex(ValueError, "later than"):
            select_cohorts([snapshot("2026-12-05T18:00:00Z", scored="2026-12-05T19:00:00Z")],
                           "2026-12-05T19:00:00Z")
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            evaluate([], {}, datetime(2026, 1, 1))

    def test_entry_window_includes_missing_sessions_and_allows_later_exits(self):
        snap = snapshot("2026-12-07T12:00:00Z")
        symbols = [h["symbol"] for h in snap["rows"]] + ["SPY"]
        bars = daily_bars(symbols, [("2026-12-07", 100, 100), ("2026-12-11", 100, 105)])
        report = evaluate([snap, snapshot("2026-12-08T12:00:00Z")], bars, "2026-12-11T22:00:00Z",
                          first_session=date(2026, 12, 4), last_session="2026-12-07")
        self.assertEqual([c["entry_date"] for c in report["cohorts"]], ["2026-12-04", "2026-12-07"])
        self.assertEqual((report["horizons"][1]["completed"], report["horizons"][1]["ineligible"]), (1, 1))
        self.assertEqual(report["cohorts"][1]["outcomes"]["5"]["exit_date"], "2026-12-11")
        empty = select_cohorts([], "2026-12-07T13:00:00Z", first_session="2026-12-04", last_session="2026-12-11")
        self.assertEqual([c["status"] for c in empty], ["no_snapshot"])
        with self.assertRaisesRegex(ValueError, "First entry"):
            select_cohorts([], "2026-12-07T13:00:00Z", first_session="2026-12-11", last_session="2026-12-04")


if __name__ == "__main__":
    unittest.main()
