import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from backtest_prices import _adjust, load_bars


REV = "qftpjv2qmktqihimmgh92eitu8hilafu"


def raw(day, opening, close, volume=500):
    return {"date": day, "open": opening, "close": close, "volume": volume}


class BacktestPriceTests(unittest.TestCase):
    def test_reinvest_dividend_at_ex_close_and_handle_split_on_same_day(self):
        rows = [raw("2026-10-01", 100, 102), raw("2026-10-02", 50, 52), raw("2026-10-05", 53, 55)]
        result = _adjust(rows, {"2026-10-02": 1}, {"2026-10-02": (2, 1)})
        self.assertAlmostEqual(result["2026-10-02"]["close"] / result["2026-10-01"]["open"], 2 * 53 / 100)
        self.assertAlmostEqual(result["2026-10-05"]["close"] / result["2026-10-01"]["open"],
                               2 * (1 + 1 / 52) * 55 / 100)
        self.assertAlmostEqual(result["2026-10-05"]["close"] / result["2026-10-02"]["open"], 55 / 50)

    def test_ignores_untradable_bars_and_fails_on_unpriceable_action(self):
        rows = [raw("2026-11-25", 10, 11), raw("2026-11-27", 11, 11, 0),
                raw("2026-11-30", None, 12)]
        self.assertEqual(list(_adjust(rows, {}, {})), ["2026-11-25"])
        with self.assertRaisesRegex(ValueError, "Missing close"):
            _adjust(rows, {"2026-11-27": 1}, {})
        with self.assertRaisesRegex(ValueError, "split ratio"):
            _adjust(rows, {}, {"2026-11-27": (None, 1)})

    def test_offline_replay_on_immutable_commit_and_exact_dates(self):
        def feed(sql):
            if "dolt_branches" in sql:
                return [{"hash": REV}]
            self.assertIn("AS OF '" + REV + "'", sql)
            if "ORDER BY date DESC" in sql:
                return [{"date": "2026-11-27"}]
            if "FROM ohlcv " in sql:
                self.assertIn("'2026-11-27'", sql)
                return [dict(raw("2026-11-25", 10, 11), act_symbol="SPY"),
                        dict(raw("2026-11-27", 12, 13), act_symbol="SPY")]
            return []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hidden" / "prices.sqlite3"
            args = (["SPY", "MISSING"], date(2026, 11, 25), "2026-12-03", path)
            with patch("backtest_prices._query", side_effect=feed):
                prices, meta = load_bars(*args)
            self.assertNotIn("2026-11-26", prices["SPY"])
            self.assertEqual(meta["revision"], REV)
            self.assertEqual(meta["missing_symbols"], ["MISSING"])
            self.assertEqual(prices["MISSING"], {})
            with patch("backtest_prices._query", side_effect=AssertionError("unexpected fetch")):
                self.assertEqual(load_bars(*args, revision=REV), (prices, meta))

    def test_unexpected_issuer_fails_instead_of_substitution(self):
        def feed(sql):
            if "ORDER BY date DESC" in sql:
                return [{"date": "2026-11-25"}]
            return [dict(raw("2026-11-25", 10, 11), act_symbol="OTHER")]
        with tempfile.TemporaryDirectory() as tmp, patch("backtest_prices._query", side_effect=feed):
            with self.assertRaisesRegex(ValueError, "Unexpected symbol"):
                load_bars(["SPY"], "2026-11-25", "2026-11-25", Path(tmp) / "p.sqlite3", revision=REV)

    def test_deadline_retries_narrower_exact_keys_at_same_revision(self):
        def feed(sql):
            if "ORDER BY date DESC" in sql:
                return [{"date": "2026-11-27"}]
            self.assertIn(REV, sql)
            self.assertNotIn(" BETWEEN ", sql)
            if "FROM ohlcv" not in sql:
                self.assertIn("ex_date IN", sql)
                return []
            if "date IN ('2026-11-25','" in sql or "date IN ('2026-11-26','" in sql:
                raise RuntimeError("DoltHub query failed: context deadline exceeded")
            day = next(d for d in ("2026-11-25", "2026-11-26", "2026-11-27") if d in sql)
            return [] if day == "2026-11-26" else [dict(raw(day, 10, 11), act_symbol="SPY")]
        with tempfile.TemporaryDirectory() as tmp:
            args = (["SPY"], "2026-11-25", "2026-11-27", Path(tmp) / "p.sqlite3")
            with patch("backtest_prices._query", side_effect=feed):
                bars, _ = load_bars(*args, revision=REV)
            with patch("backtest_prices._query", side_effect=AssertionError("unexpected fetch")):
                replay, _ = load_bars(*args, revision=REV)
        self.assertEqual(bars, replay)
        self.assertEqual(list(bars["SPY"]), ["2026-11-25", "2026-11-27"])

    def test_total_return_namespace_is_bound_to_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.sqlite3"
            def feed(sql):
                return [{"date": "2026-11-27"}] if "ORDER BY date DESC" in sql else []
            with patch("backtest_prices._query", side_effect=feed):
                load_bars(["SPY"], "2026-11-25", "2026-11-27", path, revision=REV)
            # No reuse from another snapshot even when the same date range was cached.
            with patch("backtest_prices._query", side_effect=ConnectionError):
                with self.assertRaises(ConnectionError):
                    load_bars(["SPY"], "2026-11-25", "2026-11-27", path, revision="a" * 32)


if __name__ == "__main__":
    unittest.main()
