import gzip
from pathlib import Path
import tempfile
import unittest

import collector
import store


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/"monitor.sqlite3"
        self.db = store.connect(self.path)
        store.initialize(self.db)
        self.record = {"accession":"0000000001-25-000027","cik":"1","company":"A",
                       "form":"8-K","filed_date":"2025-03-31","index_url":"https://www.sec.gov/example-index.htm",
                       "observed_at":"2026-12-05T16:00:00Z"}

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_repeat_poll_survives_restart_and_preserves_first_receipt(self):
        store.record_discovery(self.db,[self.record],"8-K",store.now(),"bootstrap")
        self.db.close()
        self.db = store.connect(self.path)
        seen_again = dict(self.record,observed_at=store.now(),source_updated_at="2025-03-31T12:00:00Z",cik="2")
        self.assertEqual(0,store.record_discovery(self.db,[seen_again],"daily",store.now(),"reconciliation"))
        f=self.db.execute("select * from filings").fetchone()
        self.assertEqual(f["first_seen_at"],self.record["observed_at"])
        self.assertEqual(f["source_updated_at"],seen_again["source_updated_at"])
        self.assertIsNone(f["accepted_at"])
        self.assertEqual(self.db.execute("select count(*) from filing_issuers").fetchone()[0],2)

    def test_crash_after_raw_is_durable_and_needs_no_second_fetch(self):
        store.record_discovery(self.db,[self.record],"8-K",store.now(),"bootstrap")
        acc = self.record["accession"]
        f=self.db.execute("select * from filings").fetchone()
        url="https://www.sec.gov/example.htm"
        store.index_received(self.db,f,{"accepted_at":"2025-03-31T12:00:00Z","index_bytes":b"index",
            "documents":[{"type":"EX-99.1","url":url}]})
        raw=b"Full-year 2025 revenue guidance is now $110 million to $120 million, previously $100 million to $110 million."
        with self.db:
            doc=store.archive(self.db,acc,url,"EX-99.1",raw,store.now())
        class NoNetwork:
            def get(self,url):
                raise AssertionError("archived raw must be reused")
        task=self.db.execute("select * from targets").fetchone()
        collector.parse_target(self.db,task,NoNetwork())
        collector.parse_target(self.db,task,NoNetwork())
        self.assertEqual(self.db.execute("select count(*) from guidance").fetchone()[0],1)
        row=self.db.execute("select * from guidance").fetchone()
        self.assertEqual(row["classification"],"increase")
        self.assertAlmostEqual(row["change_pct"],(115/105-1)*100)
        self.assertEqual(gzip.decompress(self.db.execute("select raw_gzip from documents where id=?",(doc,)).fetchone()[0]),raw)

    def test_timestamped_sec_update_triggers_index_refresh_without_rewriting_first_seen(self):
        record=dict(self.record,source_updated_at="2025-03-31T12:00:00Z")
        store.record_discovery(self.db,[record],"8-K",store.now(),"bootstrap")
        with self.db:
            self.db.execute("UPDATE filings SET index_state='done'")
        record["source_updated_at"]="2025-03-31T13:00:00Z"
        store.record_discovery(self.db,[record],"8-K",store.now(),"poll")
        row=self.db.execute("SELECT * FROM filings").fetchone()
        self.assertEqual((row["index_state"],row["refresh_pending"]),("queued",1))
        self.assertEqual(row["first_seen_at"],self.record["observed_at"])

    def test_prior_filing_must_be_available_before_signal(self):
        rec=self.record
        dates=["2025-03-01","2025-03-02"]
        for n,day in enumerate(dates):
            acc=rec["accession"]+str(n)
            store.record_discovery(self.db,[dict(rec,accession=acc)],"8-K",store.now(),"poll")
            with self.db:
                self.db.execute("UPDATE filings SET accepted_at=? WHERE accession=?",(day,acc))
                did=store.archive(self.db,acc,day,"8-K",b"doc",store.now())
            store.parsed(self.db,did,[dict(year=2025,low=100+10*n,high=130+10*n,evidence="USD")],"v")
            with self.db:
                self.db.execute("UPDATE guidance SET ready_at=? WHERE document_id=?",(day,did))
        last=store.recent_guidance(self.db)[0]
        self.assertEqual(last["comparison_basis"],"versus_last_observed_filing")
        self.assertEqual(last["prior_url"],dates[0])
        with self.db:
            self.db.execute("UPDATE guidance SET ready_at='2025-03-03' WHERE ready_at='2025-03-01'")
        self.assertTrue(all(r["prior_url"] is None for r in store.recent_guidance(self.db)))
