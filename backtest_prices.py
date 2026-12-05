"""Daily outcome prices from post-no-preference/stocks on DoltHub (CC BY-SA 4.0).

Bars and corporate actions are read at the same immutable commit. The adjusted
open and close are on a common basis within the requested window, ending at
its last session. Do not concatenate independently adjusted windows. Only
portfolio research results are intended for the public site.
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import ssl
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SOURCE = "post-no-preference/stocks on DoltHub"
SOURCE_URL = "https://www.dolthub.com/repositories/post-no-preference/stocks"
API = "https://www.dolthub.com/api/v1alpha1/post-no-preference/stocks/master"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
REVISION = re.compile(r"[0-9a-v]{32}")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.\-/^+$]{0,30}")
MAX_ROWS = 500


def _iso(value):
    return date.fromisoformat(str(value)).isoformat()


def _query(sql):
    request = Request(API + "?" + urlencode({"q": sql}),
                      headers={"User-Agent": "FilingDesk/1.0 (historical portfolio research)"})
    context = ssl.create_default_context()
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    for attempt in range(3):
        try:
            with urlopen(request, context=context, timeout=55) as response:
                payload = json.load(response)
            break
        except HTTPError as exc:
            if attempt == 2 or exc.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(max(2 ** attempt, int(exc.headers.get("Retry-After", "0"))))
        except (TimeoutError, URLError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    if payload.get("query_execution_status") != "Success" or not isinstance(payload.get("rows"), list):
        raise RuntimeError("DoltHub query failed: " + str(payload.get("query_execution_message")))
    return payload["rows"]


def _cached_query(db, sql):
    cached = db.execute("SELECT payload FROM price_queries WHERE sql = ?", (sql,)).fetchone()
    if cached:
        return json.loads(cached[0])
    rows = _query(sql)
    if len(rows) > MAX_ROWS:
        raise ValueError("Price query returned more rows than its key range permits")
    with db:
        db.execute("INSERT OR IGNORE INTO price_queries VALUES (?, ?)", (sql, json.dumps(rows)))
    return rows


def _positive(value):
    try:
        number = float(value)
    except (ValueError, TypeError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _adjust(rows, dividends, splits):
    """Backward-scale earlier shares. The ex-date open buyer gets no distribution."""
    by_day = {}
    for row in rows:
        day = row["date"]
        if day in by_day:
            raise ValueError("Duplicate price date")
        open_price, close = _positive(row["open"]), _positive(row["close"])
        if open_price and close and _positive(row["volume"]):
            by_day[day] = (open_price, close)

    # A split scales earlier shares even if its ex-date is a non-trading day.
    # A dividend requires an ex-date close at which it can be reinvested.
    factor, adjusted = 1.0, {}
    for day in sorted(by_day.keys() | dividends.keys() | splits.keys(), reverse=True):
        if day in by_day:
            open_price, close = by_day[day]
            adjusted[day] = {"open": open_price * factor, "close": close * factor}
        if day in dividends:
            try:
                amount = float(dividends[day])
            except (ValueError, TypeError):
                raise ValueError("Missing dividend amount") from None
            if not math.isfinite(amount) or amount < 0:
                raise ValueError("Invalid cash distribution")
            if amount:
                if day not in by_day:
                    raise ValueError("Missing close on cash distribution ex-date")
                close = by_day[day][1]
                factor /= 1 + amount / close
        if day in splits:
            split_to, split_for = map(_positive, splits[day])
            if not split_to or not split_for:
                raise ValueError("Invalid split ratio")
            factor *= split_for / split_to
        if not math.isfinite(factor) or factor <= 0:
            raise ValueError("Invalid corporate-action adjustment")
    return dict(sorted(adjusted.items()))


def _blocks(items, size):
    for index in range(0, len(items), size):
        yield items[index:index + size]


def _panel_rows(db, revision, table, fields, date_key, group, days):
    # Exact leading-key probes keep the public SQL engine out of a market-wide
    # date-range scan. Dolt's primary keys are (date, symbol) for OHLCV and
    # (symbol, ex_date) for actions. Each date/symbol pair can yield one row.
    tickers = ",".join("'" + sym + "'" for sym in group)
    dates = ",".join("'" + day.isoformat() + "'" for day in days)
    date_filter, ticker_filter = f"{date_key} IN ({dates})", f"act_symbol IN ({tickers})"
    filters = (date_filter, ticker_filter) if table == "ohlcv" else (ticker_filter, date_filter)
    sql = (f"SELECT {date_key},act_symbol,{fields} FROM {table} AS OF '{revision}' "
           f"WHERE {filters[0]} AND {filters[1]} LIMIT {len(group) * len(days) + 1}")
    try:
        rows = _cached_query(db, sql)
    except RuntimeError as exc:
        if "context deadline exceeded" not in str(exc).lower():
            raise
        if len(days) > 1:
            middle = len(days) // 2
            parts = [(group, days[:middle]), (group, days[middle:])]
        elif len(group) > 1:
            middle = len(group) // 2
            parts = [(group[:middle], days), (group[middle:], days)]
        else:
            raise
        rows = [row for tickers_part, days_part in parts
                for row in _panel_rows(db, revision, table, fields, date_key, tickers_part, days_part)]
        # Persist the successfully recovered full request for offline replay.
        with db:
            db.execute("INSERT OR IGNORE INTO price_queries VALUES (?, ?)", (sql, json.dumps(rows)))
    if len(rows) > len(group) * len(days):
        raise ValueError("Price response exceeded its requested key set")
    return rows


def _read_panel(db, revision, symbols, start, end):
    bars, dividends, splits = defaultdict(list), defaultdict(dict), defaultdict(dict)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    for group in _blocks(symbols, 20):
        for block in _blocks(days, 12):
            lower, upper = block[0].isoformat(), block[-1].isoformat()
            for row in _panel_rows(db, revision, "ohlcv", "open,close,volume", "date", group, block):
                if row["act_symbol"] not in group or not lower <= row["date"] <= upper:
                    raise ValueError("Unexpected symbol or date in price response")
                bars[row["act_symbol"]].append(row)
            for table, fields, values in (("dividend", "amount", dividends),
                                          ("split", "to_factor,for_factor", splits)):
                for row in _panel_rows(db, revision, table, fields, "ex_date", group, block):
                    ticker, day = row["act_symbol"], row["ex_date"]
                    if ticker not in group or not lower <= day <= upper or day in values[ticker]:
                        raise ValueError("Unexpected symbol or date in corporate-action response")
                    values[ticker][day] = (row["amount"] if table == "dividend" else
                                            (row["to_factor"], row["for_factor"]))
    return bars, dividends, splits


def load_bars(symbols, start_date, end_date, cache_path, *, revision=None):
    """Return exact-session adjusted open/close bars and the source manifest.

    cache_path is a private SQLite file. Pass revision (or set
    FILINGDESK_PRICE_REVISION) to replay the same version entirely from cache
    after one successful run. Without it the latest version is resolved. A
    network failure is explicit; unknown or delisted symbols never get proxies.
    """
    start, end = date.fromisoformat(_iso(start_date)), date.fromisoformat(_iso(end_date))
    if end < start:
        raise ValueError("end_date precedes start_date")
    tickers = sorted({str(s).strip().upper() for s in symbols})
    valid = [s for s in tickers if SYMBOL.fullmatch(s)]
    requested_revision = revision or os.environ.get("FILINGDESK_PRICE_REVISION")
    if requested_revision is None:
        head = _query("SELECT hash FROM dolt_branches WHERE name='master'")
        requested_revision = head[0]["hash"] if len(head) == 1 else ""
    if not REVISION.fullmatch(requested_revision):
        raise ValueError("Expected an immutable 32-character Dolt revision")

    path = Path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    try:
        db.execute("CREATE TABLE IF NOT EXISTS price_queries (sql TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        latest = _cached_query(db, f"SELECT date FROM ohlcv AS OF '{requested_revision}' "
                               "ORDER BY date DESC LIMIT 1")
        through = _iso(latest[0]["date"])
        bars, dividends, splits = _read_panel(db, requested_revision, valid, start,
                                              min(end, date.fromisoformat(through)))
    finally:
        db.close()

    result = {ticker: {} for ticker in tickers}
    excluded = {}
    for ticker in valid:
        try:
            result[ticker] = _adjust(bars[ticker], dividends[ticker], splits[ticker])
        except ValueError as exc:
            excluded[ticker] = str(exc)
    return result, {
        "source": SOURCE, "source_url": SOURCE_URL, "license": "CC BY-SA 4.0",
        "license_url": LICENSE_URL, "revision": requested_revision, "source_through": through,
        "adjustments": "Recorded splits and cash distributions reinvested at the ex-date close.",
        "missing_symbols": [ticker for ticker in tickers if not result[ticker]],
        "invalid_actions_or_bars": excluded,
    }
