import unittest

from secsource import SecClient, parse_atom, parse_daily_index, parse_filing_index


class SourceParsingTests(unittest.TestCase):
    def test_amendment_preserves_atom_update_and_local_receipt(self):
        body = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <title>8-K/A - Example Holdings (0000001234) (Filer)</title>
          <link rel="alternate" href="/Archives/edgar/data/1234/000000123425000040/0000001234-25-000040-index.htm"/>
          <category term="8-K/A"/><summary>&lt;b&gt;Filed:&lt;/b&gt; 2025-07-01</summary>
          <updated>2025-07-01T14:30:00-04:00</updated></entry></feed>"""
        records, count = parse_atom(body, "2025-07-01T18:32:17.001000Z", "8-K")
        self.assertEqual(count, 1)
        self.assertEqual(records[0]["company"], "Example Holdings")
        self.assertEqual(records[0]["filed_date"], "2025-07-01")
        self.assertEqual(records[0]["source_updated_at"], "2025-07-01T18:30:00.000000Z")
        self.assertEqual(records[0]["observed_at"], "2025-07-01T18:32:17.001000Z")

    def test_daily_index_provides_no_fictitious_intraday_time(self):
        body = b"""CIK|Company Name|Form Type|Date Filed|File Name
1234|Example|6-K|20250102|edgar/data/1234/0000001234-25-000040.txt
1234|Example|4|20250102|edgar/data/1234/0000001234-25-000041.txt"""
        records = parse_daily_index(body, "2025-01-03T10:00:00Z")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["filed_date"], "2025-01-02")
        self.assertIsNone(records[0]["source_updated_at"])
        self.assertTrue(records[0]["index_url"].endswith("/000000123425000040/0000001234-25-000040-index.htm"))

    def test_index_uses_real_file_link_and_sec_eastern_time(self):
        root = "/Archives/edgar/data/1234/000000123425000040/"
        table = '<table summary="Document Format Files">'
        for i, doc_type, href in [(1, "8-K", "/ix?doc=" + root + "filing.htm"),
                                  (2, "EX-99.1", root + "release.html"),
                                  (3, "EX-10.1", root + "contract.htm")]:
            table += f'<tr><td>{i}</td><td>description</td><td><a href="{href}">file</a></td><td>{doc_type}</td></tr>'
        base = "https://www.sec.gov" + root + "0000001234-25-000040-index.htm"
        accepted, docs = parse_filing_index(('<div>Accepted</div><div class="info">2025-01-02 16:31:10</div>' +
                                             table + '</table>').encode(), base, "8-K")
        self.assertEqual(accepted, "2025-01-02T21:31:10.000000Z")
        self.assertEqual([d["type"] for d in docs], ["8-K", "EX-99.1"])
        self.assertEqual(docs[0]["url"], "https://www.sec.gov" + root + "filing.htm")
        self.assertIsNone(parse_filing_index((table + '</table>').encode(), base, "8-K")[0])

    def test_block_page_cannot_be_mistaken_for_empty_data(self):
        with self.assertRaises(ValueError):
            parse_filing_index(b"<html>access denied</html>", "https://www.sec.gov/", "8-K")
        with self.assertRaises(ValueError):
            parse_daily_index(b"<html>access denied</html>", "2025-01-02")
        with self.assertRaises(ValueError):
            SecClient().get("http://www.sec.gov/Archives/example")
