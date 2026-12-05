from datetime import date
import unittest

from backtest_engine import cutoff_at
from historical_listing_status import eligible_directory, identity_changes, latest_assets


class HistoricalListingStatusTest(unittest.TestCase):
    def test_departure_ticker_reuse_cik_loss_and_new_listings(self):
        base = {"stocks": [{"symbol": s, "cik": i} for s, i in
                           [("A", "1"), ("B", "2"), ("C", "3"), ("D", "4"), ("E", None)]]}
        vintage = {"stocks": [{"symbol": s, "cik": i} for s, i in
                              [("A", "1"), ("B", "6"), ("C", None), ("E", "5"), ("F", "7")]]}
        excluded = identity_changes(base, vintage)
        self.assertEqual(excluded, {"B": "different CIK 6", "C": "no CIK match", "D": "not listed"})
        control = {"days": {"2026-10-01": {"available_at": "2026-10-01T10:00:00Z", "excluded": excluded}}}
        eligible = eligible_directory(base, control, date(2026, 10, 1))
        self.assertEqual(eligible["stocks"], [{"symbol": "A", "cik": "1"}])
        self.assertEqual(eligible["as_of"], "2026-10-01T10:00:00Z")

    def test_only_use_archives_pushed_by_cutoff_including_partial_source_updates(self):
        before = {"available_at": "2026-10-01T10:00:00Z"}
        at = {"available_at": "2026-10-01T13:15:00Z"}
        future = {"available_at": "2026-10-01T13:15:01Z"}
        catalog = [{"nasdaq": at}, {"nasdaq": before, "edgar": before}, {"edgar": future}]
        self.assertEqual(latest_assets(catalog, cutoff_at(date(2026, 10, 1))), {"nasdaq": at, "edgar": before})
        with self.assertRaisesRegex(ValueError, "Missing dated listing"):
            latest_assets(catalog, cutoff_at(date(2026, 9, 30)))
