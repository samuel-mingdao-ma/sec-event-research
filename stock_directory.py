"""Build the public stock search directory from the Nasdaq Trader and SEC masters."""

import argparse
import csv
from datetime import datetime, timezone
from io import StringIO
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from secsource import SecClient


LISTINGS = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers_exchange.json"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "docs/data/v1/stocks.json"
# Nasdaq Trader listing code -> display name, TradingView venue, SEC venue.
VENUES = {
    "Q": ("Nasdaq", "NASDAQ", "Nasdaq"),
    "N": ("NYSE", "NYSE", "NYSE"),
    "A": ("NYSE American", "AMEX", "NYSE"),
    "P": ("NYSE Arca", "AMEX", "NYSE"),
    "Z": ("Cboe BZX", "CBOE", "CBOE"),
    "F": ("Texas Stock Exchange", None, "TXSE"),
}
# TradingView currently publishes these TXSE issuers under its Arca (AMEX)
# quote symbols. Require the verified ticker and CIK to protect against reuse.
TXSE_ARCA_ISSUERS = {
    ("CECO", "0000003197"), ("CFR", "0000039263"), ("DDS", "0000028917"),
    ("ET", "0001276187"), ("IBOC", "0000315709"), ("OBK", "0001516912"),
    ("SUN", "0001552275"), ("SUNC", "0002089661"), ("TXCP", "0001077428"),
    ("USAC", "0001522727"),
}
SYMBOL = re.compile(r"[A-Z0-9]+(?:\.[A-Z0-9]+)?")
CREATED = re.compile(r"File Creation Time:\s*(\d{10}:\d{2})")
NON_STOCK = re.compile(
    r"\b(?:warrants?|rights?|debentures?|bonds?|notes?|ETFs?|ETNs?|funds?|"
    r"NextShares|pfd|preferred (?:class|shares?|stocks?|units?|securities)|preference shares?|"
    r"synthetic fixed[- ]income securities|corporate backed trust securities|backed tr certs|capital trust [IVX]+$|"
    r"when[- ]issued|exchange[- ]traded)\b", re.I
)
ADR = re.compile(r"\b(?:ADR|American Deposi(?:ta|to)ry (?:Shares?|Receipts?))\b", re.I)
UNIT = re.compile(r"\bunits?\b", re.I)
PARTNERSHIP_UNIT = re.compile(r"\b(?:common|partnership|beneficial interest) units?\b", re.I)
# Keep share classes visible even where the company issues multiple common tickers.
TRAILING_TYPE = re.compile(
    r"\s+(?:(?:new\s+)?(?:common stock|ordinary shares?|common shares?)"
    r"(?:\s*\([A-Z]{2,6}\))?|American Deposi(?:ta|to)ry (?:Shares?|Receipts?)\b.*)$", re.I
)


def sec_identifiers(payload):
    data = json.loads(payload)
    fields = data["fields"]
    if not {"ticker", "cik", "exchange"} <= set(fields):
        raise ValueError("Unknown SEC ticker directory fields")
    matches = {}
    for values in data["data"]:
        row = dict(zip(fields, values, strict=True))
        cik = str(row["cik"])
        if not row["ticker"] or not row["exchange"] or not re.fullmatch(r"[0-9]{1,10}", cik):
            continue
        key = (row["exchange"].upper(), row["ticker"].upper().replace("-", "."))
        matches.setdefault(key, set()).add(cik.zfill(10))
    if not matches:
        raise ValueError("Empty SEC ticker directory")
    return {key: next(iter(ciks)) for key, ciks in matches.items() if len(ciks) == 1}


def build_directory(listing_payload, sec_payload):
    text = listing_payload.decode("utf-8-sig")
    lines = text.rstrip().splitlines()
    if not lines or not (created := CREATED.fullmatch(lines[-1].partition("|")[0].strip())):
        raise ValueError("Missing Nasdaq Trader file creation trailer")
    created_et = datetime.strptime(created[1], "%m%d%Y%H:%M").replace(tzinfo=ZoneInfo("America/New_York"))
    as_of = created_et.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    reader = csv.DictReader(StringIO("\n".join(lines[:-1])), delimiter="|")
    required = {"Symbol", "Security Name", "Listing Exchange", "ETF", "Test Issue", "NextShares"}
    if not required <= set(reader.fieldnames or []):
        raise ValueError("Unknown Nasdaq Trader listing fields")

    identifiers = sec_identifiers(sec_payload)
    stocks = {}
    for row in reader:
        symbol = row["Symbol"]
        venue = VENUES.get(row["Listing Exchange"])
        if not venue or not SYMBOL.fullmatch(symbol):
            continue
        # The listing venue identifies the current listing. A different trading
        # venue can decline to trade it, as Nasdaq does for NYSE-listed BRK.A.
        if (row["Test Issue"], row["ETF"], row["NextShares"]) != ("N", "N", "N"):
            continue
        name = " ".join(row["Security Name"].split())
        issuer, sep, description = name.rpartition(" - ")
        instrument = description if sep else name
        # An ADR can represent preferred equity (e.g. ITUB). Classify the receipt
        # itself, not the description of the underlying shares.
        receipt = ADR.search(instrument)
        instrument = instrument[:receipt.end()] if receipt else instrument
        if NON_STOCK.search(instrument) or (UNIT.search(instrument) and not PARTNERSHIP_UNIT.search(instrument)):
            continue
        if sep:
            # Preserve the distinction between Alphabet, Fox, and other share classes.
            share_class = re.search(r"\bClass [A-Z0-9]+\b", description)
            name = (issuer + (" " + share_class[0] if share_class else "")).strip()
        else:
            name = TRAILING_TYPE.sub("", name).strip() or name
        if not name or symbol in stocks:
            raise ValueError(f"Missing name or duplicate Nasdaq Trader listing for {symbol}")
        exchange, tv_venue, sec_venue = venue
        cik = identifiers.get((sec_venue.upper(), symbol))
        if sec_venue == "TXSE" and (symbol, cik) in TXSE_ARCA_ISSUERS:
            tv_venue = "AMEX"
        stocks[symbol] = dict(symbol=symbol, name=name, exchange=exchange,
                              tv_symbol=f"{tv_venue}:{symbol}" if tv_venue else None, cik=cik)
    if not stocks:
        raise ValueError("Empty stock directory")
    return {"as_of": as_of, "source": LISTINGS, "stocks": [stocks[key] for key in sorted(stocks)]}


def refresh(output):
    client = SecClient()
    request = Request(LISTINGS, headers={"User-Agent": client.user_agent})
    with urlopen(request, context=client.context, timeout=client.timeout) as response:
        listing = response.read(8_000_001)
    if len(listing) > 8_000_000:
        raise ValueError("Nasdaq Trader directory exceeds size limit")
    result = build_directory(listing, client.get(SEC_TICKERS))
    encoded = (json.dumps(result, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    if not output.exists() or output.read_bytes() != encoded:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
                temporary = Path(tmp.name)
                tmp.write(encoded)
            temporary.chmod(0o644)
            os.replace(temporary, output)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    result = refresh(parser.parse_args().output)
    print(f"{len(result['stocks']):,} listings as of {result['as_of']}")
