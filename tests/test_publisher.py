import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import publish_snapshot as pub


def fixture():
    return {
        "schema_version": 1, "latest_poll_at": "2026-12-03T12:00:00Z",
        "generated_at": "2026-12-03T12:01:00Z",
        "filings": [{"accession": "a", "accepted_at": "2026-12-03T10:00:00Z"}],
        "guidance": [], "examples": [], "validation": {},
    }


class PublicSnapshotTests(unittest.TestCase):
    def test_poll_and_export_clocks_do_not_generate_commits(self):
        remote = fixture()
        local = dict(remote, latest_poll_at="2026-12-05T12:00:00Z", generated_at="2026-12-05T12:01:00Z")
        self.assertFalse(pub.should_publish(remote, local))

    def test_old_database_or_incompatible_schema_cannot_replace_new_data(self):
        remote = fixture()
        local = deepcopy(remote)
        local["filings"][0]["accepted_at"] = "2026-12-02T10:00:00Z"
        with self.assertRaises(pub.PublishError):
            pub.should_publish(remote, local)
        local = dict(remote, schema_version=2)
        with self.assertRaises(pub.PublishError):
            pub.should_publish(remote, local)

    def test_only_public_snapshot_is_written_with_expected_sha(self):
        repo = "sample/research"
        remote = fixture()
        candidate = deepcopy(remote)
        candidate["filings"].append({"accession": "b", "accepted_at": "2026-12-03T11:00:00Z"})
        writes = []
        def api(gh, endpoint, body=None, jq=None):
            if endpoint == "repos/"+repo:
                return dict(full_name=repo, archived=False, private=False, default_branch="main")
            if endpoint == "user":
                return {"login": "sample", "id": 11}
            if body is None:
                self.assertEqual(endpoint, f"repos/{repo}/contents/{pub.PUBLIC_FILE}?ref=main")
                encoded = base64.b64encode(json.dumps(remote).encode()).decode()
                return dict(type="file", path=pub.PUBLIC_FILE, encoding="base64", sha="existing-sha", content=encoded)
            self.assertEqual(endpoint, f"repos/{repo}/contents/{pub.PUBLIC_FILE}")
            writes.append(body)
            return {"commit": {"sha": "a"*40}}
        def export(args, **kwargs):
            reference = Path(args[args.index("--reference-snapshot")+1])
            self.assertEqual(json.loads(reference.read_bytes()), remote)
            Path(args[args.index("--output")+1]).write_text(json.dumps(candidate))
        with patch.object(pub, "gh_api", side_effect=api), patch.object(pub.subprocess, "run", side_effect=export):
            pub.publish(repo, "main", "/fake/gh", "/fake/db", True)
            self.assertEqual(writes, [])
            pub.publish(repo, "main", "/fake/gh", "/fake/db", False)
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0]["sha"], "existing-sha")
        self.assertEqual(writes[0]["branch"], "main")
        self.assertEqual(json.loads(base64.b64decode(writes[0]["content"])), candidate)


class StockDirectoryPublisherTests(unittest.TestCase):
    def setUp(self):
        self.public = {
            "source": "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt",
            "as_of": "2026-12-04T02:00:00Z",
            "stocks": [dict(symbol=s, name=s, exchange="Nasdaq", tv_symbol="NASDAQ:"+s, cik="0000000001")
                       for s in ("A", "B", "C", "D", "E")],
        }
        self.content = json.dumps(self.public).encode()
        self.sha = hashlib.sha1(f"blob {len(self.content)}\0".encode() + self.content).hexdigest()
        self.endpoint = "repos/sample/research/contents/" + pub.DIRECTORY_FILE
        self.writes = []
        self.blob_reads = []
        self.inline = False
        self.candidate = deepcopy(self.public)

    def api(self, gh, endpoint, body=None, jq=None):
        if endpoint == "repos/sample/research":
            return dict(full_name="sample/research", private=False, archived=False, default_branch="main")
        if endpoint == self.endpoint + "?ref=main":
            return dict(type="file", path=pub.DIRECTORY_FILE, sha=self.sha,
                        encoding="base64" if self.inline else "none",
                        content=base64.b64encode(self.content).decode() if self.inline else "")
        if endpoint == "repos/sample/research/git/blobs/" + self.sha:
            self.blob_reads.append(endpoint)
            return dict(encoding="base64", content=base64.b64encode(self.content).decode())
        if endpoint == "user":
            return {"login": "sample", "id": 22}
        self.assertEqual(endpoint, self.endpoint)
        self.assertIsNotNone(body)
        self.writes.append(body)
        return {"commit": {"sha": "b"*40}}

    def export(self, args, **kwargs):
        self.assertEqual(Path(args[1]).name, "stock_directory.py")
        self.assertIn("timeout", kwargs)
        Path(args[args.index("--output")+1]).write_text(json.dumps(self.candidate))
        return subprocess.CompletedProcess(args, 0)

    def refresh(self, check_only=False):
        with patch.object(pub, "gh_api", side_effect=self.api), patch.object(pub.subprocess, "run", side_effect=self.export):
            return pub.publish_directory("sample/research", "main", "/fake/gh", check_only)

    def test_identical_git_blob_skips_writes_and_reading_previous_bytes(self):
        self.assertIn("is current", self.refresh())
        self.assertEqual(self.writes, [])
        self.assertEqual(self.blob_reads, [])

    def test_changed_candidate_updates_only_directory_using_previous_sha(self):
        self.candidate["as_of"] = "2026-12-05T02:00:00Z"
        self.assertIn("without writing", self.refresh(check_only=True))
        self.assertEqual(self.writes, [])
        self.assertEqual(len(self.blob_reads), 1)
        self.inline = True
        self.assertIn("Published", self.refresh())
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.writes[0]["sha"], self.sha)
        self.assertEqual(self.writes[0]["branch"], "main")
        self.assertEqual(json.loads(base64.b64decode(self.writes[0]["content"])), self.candidate)
        self.assertEqual(len(self.blob_reads), 1)

    def test_valid_listing_without_chart_symbol(self):
        self.candidate["stocks"][0]["tv_symbol"] = None
        self.assertIn("update available", self.refresh(check_only=True))
        self.assertEqual(self.writes, [])

    def test_unusable_stale_partial_or_unmapped_directory_cannot_overwrite(self):
        candidates = [
            {}, dict(self.public, stocks=[]), dict(self.public, stocks=[{"symbol": "A"}]),
            dict(self.public, stocks=self.public["stocks"][:3]),
            dict(self.public, stocks=[dict(row, cik=None) for row in self.public["stocks"]]),
            dict(self.public, as_of="2026-12-03T02:00:00Z"),
        ]
        for self.candidate in candidates:
            with self.subTest(candidate=self.candidate), self.assertRaises(pub.PublishError):
                self.refresh()
        self.assertEqual(self.writes, [])

    def test_schedule_retries_after_conflict_and_then_checks_once_per_cycle(self):
        start = datetime(2026, 12, 5, 15, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as state, patch.object(pub, "publish_directory",
                side_effect=[pub.PublishError("HTTP 409"), "Current.", "Ready.", "Current."]) as publish:
            def check(at, check_only=False):
                return pub.scheduled_directory("sample/research", "main", "gh", check_only,
                                               state_dir=Path(state), now=start+timedelta(hours=at))
            with self.assertRaisesRegex(pub.PublishError, "409"):
                check(0)
            self.assertIsNone(check(0.5))
            self.assertEqual(check(1), "Current.")
            self.assertIsNone(check(18))
            self.assertEqual(check(18, check_only=True), "Ready.")
            self.assertEqual(check(19), "Current.")
            self.assertEqual(publish.call_count, 4)

    def test_snapshot_and_directory_fail_independently(self):
        with patch("sys.stdout", new_callable=StringIO), patch.object(pub, "publish") as snapshot, \
                patch.object(pub, "scheduled_directory") as directory, patch.object(pub, "publish_rankings") as ranks, \
                patch.object(pub, "publish_backtest") as backtest:
            snapshot.side_effect = pub.PublishError("no filings")
            with self.assertRaisesRegex(pub.PublishError, "Filing snapshot"):
                pub.run("r/r", "main", "gh", Path(__file__), False)
            directory.assert_called_once()
            ranks.assert_called_once()
            backtest.assert_called_once()
            snapshot.reset_mock(side_effect=True)
            directory.side_effect = pub.PublishError("source failed")
            with self.assertRaisesRegex(pub.PublishError, "Stock directory"):
                pub.run("r/r", "main", "gh", Path(__file__), False)
            snapshot.assert_called_once()
