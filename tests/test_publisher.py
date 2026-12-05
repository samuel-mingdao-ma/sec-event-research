import base64
from copy import deepcopy
import json
from pathlib import Path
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
