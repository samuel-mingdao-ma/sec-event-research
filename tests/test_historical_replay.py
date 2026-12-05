from copy import deepcopy
from datetime import datetime, timezone
import unittest

from historical_replay import candidate_map, exhibit_headlines, nightly_bound, recent_release, sampled, vetted_news
from rank_news import identities
from stock_rankings import rank_events


STOCK = {"name": "Example Research Inc.", "symbol": "EXR", "exchange": "NYSE", "cik": "0000000123"}
TITLE = "Example Research Raises Its Quarterly Dividend"


class HistoricalReplayTest(unittest.TestCase):
    def test_fixed_panel_and_issuer_exhibit(self):
        self.assertEqual(sampled("123"), sampled("0000000123"))
        self.assertFalse(sampled(None))
        candidates = [{"title": TITLE, "published_at": "2026-10-02T20:01:00Z", "tickers": ["EXR"]}]
        grouped = candidate_map(candidates, {"EXR": STOCK})
        self.assertIn((STOCK["cik"], "2026-10-06"), grouped)
        self.assertNotIn((STOCK["cik"], "2026-10-07"), grouped)
        source = ("<p>Exhibit 99.1</p><h1>" + TITLE + "</h1>").encode()
        found = list(exhibit_headlines(source, STOCK, identities([STOCK]), candidates, False))
        self.assertEqual([(e[0], e[1], e[3]) for e in found], [("dividend_up", TITLE, candidates[0])])
        self.assertFalse(list(exhibit_headlines(b"<p>Old unrelated release</p>", STOCK,
                                                 identities([STOCK]), candidates, False)))
        self.assertEqual(nightly_bound("2026-10-02").astimezone(timezone.utc).hour, 11)
        accepted = datetime.fromisoformat("2026-10-02T20:00:00Z")
        self.assertTrue(recent_release(["Boston, Oct. 1, 2026"], accepted))
        self.assertFalse(recent_release(["Boston, September 2, 2026"], accepted))
        self.assertFalse(recent_release(["Boston, October 3, 2026"], accepted))
        self.assertFalse(list(exhibit_headlines(source, STOCK, identities([STOCK]), candidates, False, accepted)))

    def test_news_version_and_cutoff(self):
        when = "2026-10-01T14:00:00Z"
        url = "http://www.prnewswire.com/news-releases/test"
        event = {"kind": "news", "symbol": "EXR", "cik": STOCK["cik"], "category": "dividend_up",
                 "title": TITLE, "reason": "The issuer raised its dividend.", "publisher": "PR Newswire",
                 "event_id": "gdelt:20261001140000-12:dividend_up", "url": url, "base_points": 4,
                 "published_at": when, "available_at": when, "original_url": "https://other.example/"}
        proof = {"record": "20261001140000-12", "url": url, "title": TITLE, "ticker": "EXR",
                 "archive": "https://data.gdeltproject.org/gdeltv2/20261001140000.gkg.csv.zip",
                 "archived_at": when, "available_at": when, "uploaded_at": when, "archive_sha256": "1" * 64}
        verified = {"events": [event], "proofs": [proof]}
        checked, = vetted_news(verified)
        self.assertEqual(checked["url"], url.replace("http:", "https:"))
        self.assertNotIn("original_url", checked)
        before = datetime.fromisoformat("2026-10-01T13:15:00+00:00")
        after = datetime.fromisoformat("2026-10-02T13:15:00+00:00")
        self.assertFalse(rank_events([STOCK], [checked], before, verified_news_urls={checked["url"]})[0])
        self.assertEqual(rank_events([STOCK], [checked], after, verified_news_urls={checked["url"]})[0][0]["symbol"], "EXR")
        with self.assertRaises(ValueError):
            rank_events([STOCK], [checked], after)
        amended = deepcopy(verified)
        amended["proofs"][0]["uploaded_at"] = "2026-12-01T01:00:00Z"
        with self.assertRaises(ValueError):
            vetted_news(amended)
        amended = deepcopy(verified)
        amended["events"][0]["title"] = "Revised headline"
        with self.assertRaises(ValueError):
            vetted_news(amended)
