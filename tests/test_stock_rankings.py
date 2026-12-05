from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest

from publish_snapshot import PublishError, should_publish_rankings
from stock_rankings import rank_events, RULES, stamp


AS_OF = datetime(2026, 12, 5, 16, tzinfo=timezone.utc)
STOCKS = [
    {"cik":"0000000001", "symbol":"ABC.A", "name":"ABC Class A", "exchange":"NYSE"},
    {"cik":"0000000001", "symbol":"ABC.B", "name":"ABC Class B", "exchange":"NYSE"},
    {"cik":"0000000002", "symbol":"XYZ", "name":"XYZ Corp.", "exchange":"Nasdaq"},
]


def evidence(category, days=0, kind="news", tag="1", cik="1", symbol=None, known=0):
    prefix = "https://www.sec.gov/Archives/edgar/data/1/000000000000000001/" if kind == "sec" else "https://pressreleasefeed.org/releases/"
    return {"symbol":symbol, "cik":cik, "event_id":tag, "kind":kind, "category":category,
            "base_points":RULES[category][1], "title":category, "reason":"Direct evidence",
            "publisher":kind, "url":prefix + tag + ".htm", "published_at":stamp(AS_OF-timedelta(days=days)),
            "available_at":stamp(AS_OF+timedelta(seconds=known))}


class RankingTests(unittest.TestCase):
    def test_duplicate_filing_and_news_cannot_refresh_or_multiply_a_signal(self):
        first = evidence("dividend_up", days=3, symbol="ABC.B")
        later = evidence("dividend_up", days=1, kind="sec", tag="2")
        buyback = evidence("buyback", days=0, kind="sec", tag="3")
        rows, coverage = rank_events(STOCKS, [later, buyback, first, first], AS_OF)
        self.assertEqual(coverage["news_scored"], 1)
        self.assertEqual(coverage["sec_scored"], 2)
        self.assertEqual([(r["symbol"], r["score"]) for r in rows], [("ABC.B", 6)])
        self.assertEqual(rows[0]["other_symbols"], ["ABC.A"])
        contributions = rows[0]["events"]
        self.assertEqual(sum(e["points"] for e in contributions), rows[0]["score"])
        self.assertEqual(contributions[1]["url"], first["url"])
        self.assertEqual([c["url"] for c in contributions[1]["corroboration"]], [later["url"]])
        self.assertEqual(rank_events(STOCKS, [first, later, buyback], AS_OF)[0], rows)

    def test_direction_reversal_and_conflicting_reports(self):
        old = evidence("guidance_up", days=4)
        cut = evidence("guidance_down", days=3, tag="2")
        repeat = evidence("guidance_down", days=2, tag="3")
        rows, _ = rank_events(STOCKS, [old, cut, repeat], AS_OF)
        self.assertEqual(rows[0]["score"], -4)
        self.assertEqual(rows[0]["events"][0]["corroboration"][0]["url"], repeat["url"])
        rows, _ = rank_events(STOCKS, [old, cut, evidence("guidance_up", days=3, tag="X")], AS_OF)
        self.assertEqual(rows, [])

    def test_future_stale_and_unmatched_evidence_never_enters_ranking(self):
        skip = [evidence("buyback", known=1), evidence("buyback", days=7.01),
                evidence("buyback", days=-0.1), evidence("buyback", cik="9"), evidence("buyback", cik="1", symbol="XYZ")]
        rows, _ = rank_events(STOCKS, skip + [evidence("delisting", cik="2")], AS_OF)
        self.assertEqual([r["symbol"] for r in rows], ["XYZ"])
        self.assertEqual(rows[0]["score"], -6)
        with self.assertRaises(ValueError):
            rank_events(STOCKS, [dict(evidence("buyback"), url="https://example.com/foo")], AS_OF)

    def test_publisher_checks_new_evidence_immediately_and_decay_hourly(self):
        rows, cover = rank_events(STOCKS, [evidence("buyback", days=1)], AS_OF)
        cover["latest_sec_poll_at"] = stamp(AS_OF)
        public = {"schema_version":1, "model_version":"event-score-v1", "as_of":stamp(AS_OF), "listings_as_of":stamp(AS_OF),
                  "coverage":cover, "news":{"last_success_at":stamp(AS_OF), "status":"ok", "truncated":False}, "rows":rows}
        candidate = deepcopy(public)
        candidate["rows"][0]["score"] -= 0.01
        candidate["rows"][0]["events"][0]["points"] -= 0.01
        self.assertFalse(should_publish_rankings(public, candidate))
        candidate["as_of"] = stamp(AS_OF+timedelta(hours=1))
        self.assertTrue(should_publish_rankings(public, candidate))
        candidate["as_of"] = stamp(AS_OF+timedelta(minutes=10))
        candidate["rows"][0]["events"][0]["reason"] = "Updated source"
        self.assertTrue(should_publish_rankings(public, candidate))
        candidate["news"]["last_success_at"] = None
        with self.assertRaises(PublishError):
            should_publish_rankings(public, candidate)
