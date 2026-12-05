from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import rank_news as news


NOW = datetime(2026, 12, 5, 15, 2, 0, 123456, tzinfo=timezone.utc)
SINCE = NOW - timedelta(days=7)
STOCKS = [
    {"symbol": "RGTI", "name": "Rigetti Computing, Inc.", "cik": "000001"},
    {"symbol": "WEC", "name": "WEC Energy Group, Inc.", "cik": "000002"},
    {"symbol": "WFC", "name": "Wells Fargo & Company", "cik": "000003"},
    {"symbol": "WFY", "name": "Wells Consulting Corp.", "cik": "000004"},
]
ISSUERS = news.identities(STOCKS)


def release(title, symbol="RGTI", company=None, pk="a", published=None):
    return {"title": title, "company": company, "tickers": [symbol], "publisher": {"name": "Wire"},
            "id": pk, "language": "en", "page_url": "https://pressreleasefeed.org/releases/" + pk,
            "url": "https://wire.example/" + pk, "published_at": news.stamp(published or NOW - timedelta(hours=2))}


def scored(item):
    row = news.headline(item)
    row["first_seen_at"] = news.stamp(NOW)
    return news.evidence(row, ISSUERS)


def page(items, index=1, total=None):
    return {"data": items, "meta": {"page": index, "total": len(items) if total is None else total}}


class NewsEvidenceTests(unittest.TestCase):
    def test_source_issuer_and_headline_subject(self):
        item = release("Rigetti Wins UK Government Contract to Deliver Testbed")
        event, = scored(item)
        self.assertEqual((event["category"], event["base_points"], event["symbol"]), ("contract_award", 3, "RGTI"))
        self.assertEqual((event["url"], event["original_url"]), (item["page_url"], item["url"]))
        for invalid in [
            dict(item, tickers=["RGTI", "WFC"]), dict(item, company="An unrelated issuer"),
            release("Asylon Wins Government Contract to Supply Rigetti"),
            release("Rigetti partner Acme Wins Government Contract"),
            release("Rigetti Proposes New Share Repurchase Program"),
            release("Rigetti Announces Acquisition of Acme Which Wins a Contract and Authorizes New Share Repurchase Program"),
            release("Wells Increases Dividend", "WFC"),
            release("Rigetti Suspends Dividend Reinvestment Plan"),
            release("Rigetti Receives FDA Approval to Begin a Clinical Trial"),
        ]:
            with self.subTest(invalid=invalid):
                self.assertEqual(scored(invalid), [])

    def test_direction_scope_and_uncertainty(self):
        for title, category, points in [
            ("WEC Energy Group Announces 7.1% Dividend Increase", "dividend_up", 4),
            ("WEC Energy Group Suspends its Quarterly Dividend", "dividend_down", -4),
            ("WEC Energy Group Raises Full-Year Revenue Guidance", "guidance_up", 8),
            ("WEC Energy Group Lowers Fiscal 2027 Revenue Outlook", "guidance_down", -8),
            ("WEC Energy Group Files for Chapter 11 Protection", "bankruptcy", -10),
        ]:
            with self.subTest(title=title):
                event, = scored(release(title, "WEC", "WEC Energy Group, Inc."))
                self.assertEqual((event["category"], event["base_points"]), (category, points))
        for desc in ["Raises Full-Year EPS Guidance", "Raises Revenue Guidance for December Quarter",
                     "Expects to Increase Dividend", "Increases Quarterly Dividend Target",
                     "Reports Repurchases Under Existing Share Buyback Program"]:
            self.assertEqual(scored(release("Rigetti " + desc)), [])
        self.assertEqual(len(scored(release("Rigetti Increases Quarterly Dividend and Authorizes a New $1 Billion Share Repurchase Program"))), 2)

    def test_request_bounds_use_supported_whole_seconds(self):
        mock_reply = BytesIO(b'{"data":[],"meta":{"total":0}}')
        with patch.object(news, "urlopen", return_value=mock_reply) as request:
            news.fetch_page(1, SINCE, NOW)
        query = parse_qs(urlsplit(request.call_args.args[0].full_url).query)
        self.assertEqual(query["since"], ["2026-11-28T15:02:00Z"])
        self.assertEqual(query["until"], ["2026-12-05T15:02:01Z"])
        self.assertEqual(query["companies"], ["listed"])

    def test_cache_incremental_failure_first_seen_correction_and_withdrawal(self):
        raw = release("Rigetti Increases Dividend")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "news.json"
            def get(when):
                return news.news_events(STOCKS, when, when - timedelta(days=7), path)
            with patch.object(news, "fetch_page", return_value=page([raw])) as fetch:
                events, first = get(NOW)
                self.assertEqual(fetch.call_args.args[1:], (SINCE, NOW))
                self.assertEqual(first["status"], "ok")
                self.assertNotEqual(events[0]["published_at"], events[0]["available_at"])
                before = events[0]["available_at"]
                again, _ = get(NOW + timedelta(minutes=1))
                self.assertEqual(fetch.call_count, 1)
                self.assertEqual(again, events)
            with patch.object(news, "fetch_page", side_effect=TimeoutError):
                stale, meta = get(NOW + timedelta(minutes=15))
            self.assertEqual(meta["status"], "cached")
            self.assertEqual(meta["last_success_at"], first["last_success_at"])
            self.assertEqual(stale, events)
            with patch.object(news, "fetch_page", return_value=page([raw])) as fetch:
                observed, _ = get(NOW + timedelta(minutes=30))
                self.assertEqual(fetch.call_args.args[1], NOW - news.OVERLAP)
                self.assertEqual(observed[0]["available_at"], before)
            with patch.object(news, "fetch_page", return_value=page([dict(raw, title="Rigetti Cuts Dividend")])):
                corrected, _ = get(NOW + timedelta(hours=1))
                self.assertEqual(corrected[0]["category"], "dividend_down")
                self.assertGreater(corrected[0]["available_at"], before)
            with patch.object(news, "fetch_page", return_value=page([])):
                self.assertEqual(get(NOW + timedelta(hours=2))[0], [])
            with patch.object(news, "fetch_page", side_effect=TimeoutError):
                _, meta = news.news_events(STOCKS, NOW, SINCE, Path(temp) / "empty")
                self.assertEqual(meta["status"], "unavailable")
                self.assertIsNone(meta["last_success_at"])

    def test_bounded_queries_and_atomic_paged_failure(self):
        a, b = release("Rigetti Increases Dividend"), release("Rigetti Wins Government Contract", pk="b")
        initial = {"version": 1, "releases": {}}
        with patch.object(news, "PAGE_SIZE", 1), patch.object(news, "PAGE_CAP", 1), patch.object(news, "fetch_page", return_value=page([a], total=2)) as fetch:
            state = news.refresh(initial, SINCE, NOW)
            self.assertEqual(fetch.call_count, 1)
            self.assertGreater(news.instant(state["covered_from"]), SINCE)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "news.json"
            news.save_cache(path, state)
            with patch.object(news, "PAGE_SIZE", 1), patch.object(news, "fetch_page", side_effect=[page([b], total=2), TimeoutError()]):
                events, meta = news.news_events(STOCKS, NOW+timedelta(hours=1), SINCE, path)
            self.assertEqual(meta["status"], "cached")
            self.assertTrue(meta["truncated"])
            self.assertEqual([e["category"] for e in events], ["dividend_up"])
            self.assertEqual(json.loads(path.read_bytes()), state)
