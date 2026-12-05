from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from rank_sec import issuer_release, sec_events, text_events
import store


class EvidenceRulesTest(unittest.TestCase):
    def match(self, text, primary=True):
        return list(text_events(text.encode(), "Example Corp.", primary,
                                datetime(2026, 12, 4, tzinfo=timezone.utc)))

    def test_actions_have_attributable_evidence(self):
        text = ("On December 4, 2026, the Company’s board of directors approved an increase to its existing "
                "stock repurchase program, from $150 million to $175 million.")
        events = self.match(text)
        self.assertEqual(events[0][0], "buyback")
        self.assertIn("to $175 million", events[0][2])
        self.assertEqual(self.match("Example Corp. cuts its quarterly cash dividend to 10 cents per share", False)[0][0],
                         "dividend_down")
        self.assertEqual(self.match("Example Corp. raises its quarterly dividend by 10 percent", False)[0][0],
                         "dividend_up")
        self.assertEqual(self.match("The company filed a voluntary petition for relief under Chapter 11.")[0][0],
                         "bankruptcy")
        self.assertEqual(self.match("Nasdaq has determined to delist the Company’s securities.")[0][0], "delisting")

    def test_delisting_must_be_an_issued_outstanding_determination(self):
        decision = "The Staff determined to delist the Company's securities"
        for suffix in [" if the Company fails to regain compliance.",
                       ", contingent upon another failure to regain compliance.",
                       ". However, the delisting determination has since been withdrawn.",
                       ".\nNasdaq subsequently reversed its decision."]:
            with self.subTest(suffix=suffix):
                self.assertEqual(self.match(decision + suffix), [])
        for suffix in [". The Company may appeal if it requests a hearing.",
                       ", but the Company can appeal the notice.",
                       " unless the Company appeals within seven days."]:
            with self.subTest(suffix=suffix):
                self.assertEqual(self.match(decision + suffix)[0][0], "delisting")

    def test_exhibit_must_identify_issuer_as_announcer_of_results(self):
        self.assertTrue(issuer_release(b"Example Corp. (NYSE: EX) today announces financial results.", "Example Corp."))
        self.assertFalse(issuer_release(b"NewCo reports record annual sales. Example Corp. acquired NewCo.", "Example Corp."))

    def test_routine_historical_conditional_and_other_companies_do_not_score(self):
        for text in [
            "The Company declared a quarterly cash dividend payable in 2027.",
            "The company may increase its quarterly dividend by 20 percent.",
            "The Company's board would approve a new share repurchase program.",
            "The Company's board approved a proposed share repurchase program.",
            "As previously disclosed, the Company filed a voluntary petition under Chapter 11.",
            "On October 5, 2025, the Company's board approved a new share repurchase program.",
            "The Company announced that its supplier filed a voluntary petition under Chapter 11.",
            "If the Company remains non-compliant, Nasdaq will notify the Company of its determination to delist.",
            "Our commercial partner Other Corp. increases its dividend by 7 percent.",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.match(text), [])
        self.assertEqual(self.match("The Company's board approved a new share repurchase program.", False), [])
        self.assertEqual(self.match("Nasdaq has determined to delist the Company’s securities.", False), [])


class SecJournalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.db"
        self.db = store.connect(self.path)
        self.addCleanup(self.db.close)
        store.initialize(self.db)
        self.acc = "0000000001-26-000001"
        self.base = "https://www.sec.gov/Archives/edgar/data/1/000000000126000001/"
        self.db.execute("""INSERT INTO filings(accession,cik,form,company,index_url,accepted_at,
                           first_seen_at,discovery_source,acquisition) VALUES (?,?,?,?,?,?,?,?,?)""",
                        (self.acc, "1", "8-K", "Example Corp.", self.base + "index.htm", self.stamp(8),
                         self.stamp(9), "latest", "poll"))
        self.db.commit()

    def stamp(self, hour, day=4):
        return f"2026-12-{day:02d}T{hour:02d}:00:00+00:00"

    def add_doc(self, filename, text, hour, form="8-K"):
        with self.db:
            return store.archive(self.db, self.acc, self.base + filename, form, text.encode(), self.stamp(hour))

    def ranked(self, at):
        return sec_events(self.path, datetime.fromisoformat(self.stamp(at)), datetime.fromisoformat(self.stamp(12, 3)))

    def test_availability_latest_revision_and_duplicate_exhibit(self):
        text = "Example Corp. increases its quarterly dividend to 12 cents per share."
        self.add_doc("release.htm", text, 10, "EX-99.1")
        self.add_doc("report.htm", text, 11)
        self.assertEqual(self.ranked(9), [])
        before = self.ranked(11)
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0]["base_points"], 4)
        self.assertTrue(before[0]["url"].endswith("release.htm"))
        self.assertTrue(before[0]["available_at"].startswith("2026-12-04T10"))
        self.add_doc("release.htm", "Corrected filing.", 12, "EX-99.1")
        self.assertTrue(self.ranked(12)[0]["url"].endswith("report.htm"))
        self.assertTrue(self.ranked(11)[0]["url"].endswith("release.htm"))
        self.db.execute("INSERT INTO filing_issuers VALUES(?,?,?)", (self.acc, "2", "Joint issuer"))
        self.db.commit()
        self.assertEqual(self.ranked(12), [])

    def test_explicit_guidance_requires_ready_parser_run_and_numeric_change(self):
        doc = self.add_doc("earnings.htm", "Example Corp. reports results and issues guidance", 10, "EX-99.1")
        self.db.execute("INSERT INTO parse_runs VALUES (?,?,?,?)", (doc, "v1", self.stamp(11), 1))
        self.db.execute("""INSERT INTO guidance(document_id,fiscal_year,low_usd,high_usd,prior_low_usd,
                           prior_high_usd,classification,evidence,ready_at,parser_version)
                           VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (doc, 2027, 110e6, 120e6, 100e6, 110e6, "increase", "New guidance", self.stamp(11), "v1"))
        self.db.commit()
        self.assertEqual(self.ranked(10), [])
        event, = self.ranked(11)
        self.assertEqual((event["category"], event["base_points"], event["url"]),
                         ("guidance_up", 8, event["prior_url"]))
        self.assertIn("$110,000,000", event["reason"])
        self.assertIn("+9.52%", event["reason"])
        self.db.execute("INSERT INTO parse_runs VALUES (?,?,?,?)", (doc, "v2", self.stamp(13), 0))
        self.db.commit()
        self.assertEqual(self.ranked(13), [])
        self.assertEqual(self.ranked(12), [event])
