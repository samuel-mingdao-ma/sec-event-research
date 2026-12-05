import json
import unittest

from stock_directory import build_directory


HEADER = "Symbol|Security Name|Listing Exchange|ETF|NextShares|Test Issue|Nasdaq Traded"
SEC = json.dumps({"fields": ["exchange", "ticker", "cik", "name"], "data": [
    ["NYSE", "BRK-A", 1067983, "Berkshire Hathaway Inc."],
    ["NYSE", "BRK-B", 1067983, "Berkshire Hathaway Inc."],
    ["Nasdaq", "GOOGL", 1652044, "Alphabet Inc."],
    ["NYSE", "REUSE", 123, "Former NYSE issuer"],
    ["NYSE", "FORMER", 345, "Former listing, absent from current Nasdaq Trader directory"],
]}).encode()


def listing(symbol, name, venue="N", etf="N", next_shares="N", test="N", traded="Y"):
    return "|".join([symbol, name, venue, etf, next_shares, test, traded])


def feed(*rows, created="1204202621:34"):
    return ("\n".join([HEADER, *rows, f"File Creation Time: {created}||||||"]) + "\n").encode()


class StockDirectoryTest(unittest.TestCase):
    def test_sources_classes_venues_and_adr(self):
        directory = build_directory(feed(
            listing("GOOGL", "Alphabet Inc. - Class A Common Stock", "Q"),
            listing("BRK.B", "Berkshire Hathaway Inc. New Common Stock"),
            listing("BRK.A", "Berkshire Hathaway Inc. Common Stock", traded="N"),
            listing("REUSE", "New Nasdaq Co. - Common Stock", "Q"),
            listing("ITUB", "Itau Unibanco Banco Holding SA American Depositary Shares (Each repstg 500 Preferred shares)"),
            listing("ESBA", "Empire State Realty OP, L.P. Series ES Operating Partnership Units", "P"),
            listing("CBOE", "Cboe Global Markets, Inc. Common Stock", "Z"),
        ), SEC)
        self.assertEqual(directory["as_of"], "2026-12-05T02:34:00Z")
        stocks = {s["symbol"]: s for s in directory["stocks"]}
        self.assertEqual(list(stocks), sorted(stocks))
        self.assertEqual(stocks["BRK.B"], dict(symbol="BRK.B", name="Berkshire Hathaway Inc.", exchange="NYSE",
                                               tv_symbol="NYSE:BRK.B", cik="0001067983"))
        self.assertEqual(stocks["BRK.A"]["tv_symbol"], "NYSE:BRK.A")
        self.assertEqual(stocks["BRK.A"]["cik"], stocks["BRK.B"]["cik"])
        self.assertNotIn("FORMER", stocks)
        self.assertEqual(stocks["GOOGL"]["name"], "Alphabet Inc. Class A")
        self.assertIsNone(stocks["REUSE"]["cik"])
        self.assertEqual(stocks["ESBA"]["tv_symbol"], "AMEX:ESBA")
        self.assertEqual(stocks["CBOE"]["tv_symbol"], "CBOE:CBOE")
        self.assertEqual(stocks["ITUB"]["name"], "Itau Unibanco Banco Holding SA")

    def test_instrument_and_listing_filters(self):
        rows = [
            listing("PFBC", "Preferred Bank - Common Stock", "Q"),
            listing("ASDF", "Test company", test="Y"),
            listing("ETF1", "Test ETF", etf="Y"), listing("NF", "Test NextShares", next_shares="Y"),
            listing("ZZT", "Exchange test stock", test="Y", traded="N"), listing("X", "Unmapped exchange", "X"),
            listing("SGOV", "iShares 0-3 Month Treasury Bond ETF", etf="Y"),
            listing("AAA.U", "Acquisition Corp Units, each representing common stock and warrants"),
            listing("RI", "Test issuer - Rights", "Q"), listing("AW", "Test issuer - Warrant", "Q"),
            listing("PREF", "Example Class A Preferred Stock"), listing("PFD", "Test issuer - Preferred Class B Series 2 Reset Rate", "Q"),
            listing("DEBT", "Example 7% Notes due 2057"), listing("XCEF", "Example High Income Fund"),
            listing("GJO", "Synthetic Fixed-Income Securities, Inc. on behalf of STRATS"),
        ]
        result = build_directory(feed(*rows, created="0707202617:30"), SEC)
        self.assertEqual(result["as_of"], "2026-07-07T21:30:00Z")
        self.assertEqual([s["symbol"] for s in result["stocks"]], ["PFBC"])

    def test_txse_secondary_quotes_require_an_issuer_match(self):
        sec = json.dumps({"fields": ["ticker", "cik", "exchange"], "data": [
            ["CECO", 3197, "TXSE"], ["CFR", 987, "TXSE"], ["DDT", 28917, "TXSE"],
        ]}).encode()
        result = build_directory(feed(
            listing("CECO", "CECO Environmental Corp. Common Stock", "F"),
            listing("CFR", "Hypothetical Reused Symbol Common Stock", "F"),
            listing("NEW", "Unmatched New Issuer Common Stock", "F"),
            listing("DDT", "Dillard's Capital Trust I", "F"),
            listing("CFR$B", "Cullen/Frost Bankers, Inc. Preferred Stock", "F"),
            listing("ZZZTX", "TXSE test stock", "F", test="Y"),
        ), sec)
        stocks = {s["symbol"]: s for s in result["stocks"]}
        self.assertEqual(set(stocks), {"CECO", "CFR", "NEW"})
        self.assertEqual(stocks["CECO"]["exchange"], "Texas Stock Exchange")
        self.assertEqual(stocks["CECO"]["tv_symbol"], "AMEX:CECO")
        self.assertIsNone(stocks["CFR"]["tv_symbol"])
        self.assertIsNone(stocks["NEW"]["tv_symbol"])

    def test_malformed_or_ambiguous_directory(self):
        r = listing("AAPL", "Apple Inc. - Common Stock", "Q")
        for bad in (HEADER.encode(), feed(r).replace(b"Listing Exchange", b"Venue"), feed(), feed(r, r)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build_directory(bad, SEC)


if __name__ == "__main__":
    unittest.main()
