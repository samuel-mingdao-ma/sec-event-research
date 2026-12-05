import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import public_snapshot
import store


class PublicSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.database = root / "private.sqlite"
        self.output = root / "v1" / "snapshot.json"
        self.reference = root / "reference.json"
        self.source = "https://www.sec.gov/Archives/edgar/data/1/000000000126000002/example.htm"
        self.example = {
            "id": "reviewed", "company": "Example Corp.", "fiscal_year": 2026,
            "accepted_at": "2026-01-02T11:00:00-05:00", "sec_url": self.source,
            "old_low": 110, "old_high": 120, "low": 112, "high": 124,
            "basis": "explicit", "prior_sec_url": self.source, "evidence": "Expected revenue of $112–124.",
            "private_notes": "private information",
        }
        self.reference.write_text(json.dumps({
            "schema_version": 1, "examples": [self.example],
            "validation": dict.fromkeys(public_snapshot.VALIDATION_KEYS, 1),
            "private_notes": "private information",
        }))
        with store.connect(self.database) as db:
            store.initialize(db)
            accession = "0000000001-26-000002"
            db.execute("""INSERT INTO filings(accession,cik,company,form,index_url,first_seen_at,
                accepted_at,discovery_source,acquisition,last_error) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (accession, "1", "Example Corp.", "8-K", self.source,
                 "2026-01-02T16:01:00+00:00", "2026-01-02T11:00:00-05:00",
                 "test", "poll", "private information"))
            doc = store.archive(db, accession, self.source, "8-K", b"private information",store.now())
            store.parsed(db, doc, [{"year": 2026, "low": 110, "high": 120, "evidence": "Public evidence."}], "v1")
            db.execute("""INSERT INTO polls(source,started_at,finished_at,ok,returned,inserted)
                          VALUES('8-K',?,?,1,1,1)""",("2026-01-02T16:00:01Z","2026-01-02T16:01:01Z"))

    def test_real_sql_projection_and_unchanged_heartbeat(self):
        self.assertTrue(public_snapshot.export(self.database, self.output, self.reference))
        first = self.output.read_bytes()
        self.assertNotIn(b"private information",first)
        snapshot = json.loads(first)
        self.assertEqual(snapshot["examples"][0]["direction"], "up")
        self.assertEqual(snapshot["guidance"][0]["direction"], "range_only")
        self.assertIsNone(snapshot["guidance"][0]["prior_sec_url"])
        self.assertEqual(snapshot["filings"][0]["accepted_at"], "2026-01-02T16:00:00.000Z")
        with sqlite3.connect(self.database) as db:
            db.execute("UPDATE polls SET finished_at='2026-01-02T17:00:00Z'")
        self.assertFalse(public_snapshot.export(self.database, self.output, self.output))
        self.assertEqual(first, self.output.read_bytes())
        with sqlite3.connect(self.database) as db:
            db.execute("UPDATE filings SET company='Updated Inc.'")
        self.assertTrue(public_snapshot.export(self.database, self.output, self.reference))
        self.assertEqual(json.loads(self.output.read_bytes())["latest_poll_at"], "2026-01-02T17:00:00.000Z")

    def test_invalid_links_cannot_replace_an_existing_public_snapshot(self):
        public_snapshot.export(self.database,self.output,self.reference)
        original = self.output.read_bytes()
        with sqlite3.connect(self.database) as db:
            db.execute("UPDATE filings SET index_url='https://untrusted.example/x'")
        with self.assertRaises(ValueError):
            public_snapshot.export(self.database,self.output,self.reference)
        self.assertEqual(self.output.read_bytes(),original)

    def test_invalid_reference_and_missing_database(self):
        for bad in ("https://www.sec.gov.evil.example/Archives/a","file:///private/data",
                    "https://www.sec.gov/Archives/edgar/data/1/000000000126000002/a.htm?secret=yes"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                public_snapshot.public_event(dict(self.example, sec_url=bad))
        missing = self.database.parent / "missing.sqlite"
        with self.assertRaises(sqlite3.OperationalError):
            public_snapshot.export(missing,self.output,self.reference)
        self.assertFalse(missing.exists())

    def test_public_checkout_uses_its_packaged_snapshot_reference(self):
        root = self.database.parent
        with patch.object(public_snapshot, "ROOT", root), patch.object(public_snapshot, "DEFAULT_OUTPUT", self.reference):
            self.assertTrue(public_snapshot.export(self.database, self.output))
        self.assertEqual(json.loads(self.output.read_bytes())["examples"][0]["id"],"reviewed")

    def test_frozen_reference_contains_verified_both_directions(self):
        inputs = public_snapshot.ROOT / "validation/extended_a/results.json"
        if not inputs.exists():
            self.skipTest("Private full benchmark results unavailable")
        examples, metrics = public_snapshot.release_reference()
        self.assertEqual(len(examples),20)
        self.assertEqual({e["direction"] for e in examples},{"up","down","unchanged"})
        self.assertEqual(metrics["correct_changes"],36)
        self.assertEqual(metrics["holdout_filings"],125)
        self.assertTrue(all(e["old_low"] and e["prior_sec_url"] for e in examples))
