# Filing Desk

[Open the research desk](https://samuel-mingdao-ma.github.io/sec-event-research/) · [Search US stocks](https://samuel-mingdao-ma.github.io/sec-event-research/stocks.html) · [Top-ten backtest](https://samuel-mingdao-ma.github.io/sec-event-research/backtest.html) · [View the public JSON snapshot](https://samuel-mingdao-ma.github.io/sec-event-research/data/v1/snapshot.json)

Filing Desk ranks US-listed stocks using recent SEC filings and company press releases. Open a ranking to see its score, the events behind it, the time each source was available and links to the original disclosures. The filing monitor also tracks changes in full-year revenue guidance.

The public site runs on GitHub Pages and works on desktop and mobile browsers without a login. The collector runs on the publisher's Mac. Every 15 minutes, the publisher checks for changes and updates the public JSON snapshot when the data changes. The site displays the snapshot time. A future mobile app can read the same versioned data.

The collector archives original EDGAR documents and extracts evidence for comparable full-year consolidated revenue ranges in US dollars. The event ranking uses fixed research weights. The backtest follows equally weighted daily top-ten baskets against SPY after modeled trading costs.

## Run the collector

Run these commands from the project directory using the Python 3.12 interpreter used to install the service. The project uses only the Python standard library.

```sh
python3 service.py status
python3 collector.py status
python3 collector.py latest --limit 5
python3 collector.py guidance --limit 5
```

Run `python3 service.py install` to install or update the macOS LaunchAgent for the current user. The collector keeps running after the terminal closes and starts at the next login. When the Mac wakes, restarts, or regains its network connection, the collector uses the SEC daily indexes to fill gaps. It records the actual time it discovered each backfilled filing. Run `python3 service.py stop` to stop collection and disable startup at login. Historical data stays on the Mac.

- The database is at `~/Library/Application Support/SECEventResearch/data/filings.sqlite3`. To copy it during collection, use the SQLite backup command or API so that the copy includes writes in the write-ahead log.
- The service stores its deployed code in `~/Library/Application Support/SECEventResearch/runtime/` and logs in `~/Library/Application Support/SECEventResearch/logs/`. After editing the source, run `python3 service.py install`. After changing extraction rules, run `python3 collector.py reprocess` to replay archived documents. Earlier results retain their parser versions.
- The collector declares a project User-Agent and shares one rate limiter across its requests, allowing at most one request every 0.55 seconds. To supply an institutional contact, set `SEC_USER_AGENT` and rerun the install command.

## Public site and data

GitHub Pages serves `docs/` from the `main` branch. Browsers and mobile clients can fetch `data/v1/snapshot.json`. Timestamps use UTC. The snapshot contains four collections:

| Field | Contents |
|---|---|
| `filings` | Up to 100 recent 8-K and 6-K filings, including amendments. |
| `guidance` | Candidate revenue guidance observations from the running collector. |
| `examples` | Verified historical cases with links to the underlying disclosures. |
| `validation` | Results on the held-out earnings releases. |

While the publisher's Mac is asleep, the public site continues to serve the last successful snapshot. To preview that version from a local clone, run `python3 -m http.server 8000 --directory docs`.

To publish data from your own collector, run `python3 public_snapshot.py` to export a snapshot. The exporter opens the local database in read-only mode. Maintainers with write access to their own repository can configure the publishing service with:

```sh
python3 publish_snapshot.py check --repo OWNER/REPOSITORY
python3 publish_snapshot.py install --repo OWNER/REPOSITORY
python3 publish_snapshot.py status
```

The publisher checks every 15 minutes and updates the JSON file only when its public data changes. Run `python3 publish_snapshot.py stop` to stop these updates independently. The published site remains accessible.

## Stock rankings

The homepage ranks issuers with qualifying events published in the last seven calendar days. EDGAR filings are matched to the listing directory by CIK. For a press release, the feed must tag a single listed issuer and its headline must identify that issuer as the actor. Issuers without a qualifying event do not receive a rank. Share classes share one company score. The row links to the other listed classes. [Live stock rankings](https://samuel-mingdao-ma.github.io/sec-event-research/#rankings) · [Public ranking snapshot](https://samuel-mingdao-ma.github.io/sec-event-research/data/v1/rankings.json)

| Recognized event | Base points |
|---|---:|
| Raised or lowered full-year revenue guidance | +8 or −8 |
| Increased or reduced dividend (including a suspension in a release headline) | +4 or −4 |
| New or expanded share repurchase authorization | +4 |
| Customer contract award | +3 |
| FDA product approval or complete response letter | +5 or −5 |
| Issuer bankruptcy filing | −10 |
| Exchange delisting determination | −6 |

Each event contributes `base points × 2^(−age in days / 3)`, aged from the source publication time. Within a topic, the latest direction wins. Repeated coverage in that direction counts once and ages from the earliest report in the current run. An opposing pair at the same latest publication time suppresses that topic. Independent topics add. Contributions are rounded to two decimals before summing. A positive score indicates favorable events under these rules. Points have no calibrated relationship to expected returns.

The SEC rules read the collector’s single-issuer 8-K and 6-K filings and their text exhibits. A numeric guidance change requires a comparable previous and current fiscal-year revenue range in the same document. News rules read English-language company press release headlines from Press Release Feed’s exchange-tagged universe of roughly 3,000 issuers. SEC acceptance and publisher publication are the two source clocks. The calculation also requires that Filing Desk had obtained the evidence by its decision time. For parsed guidance, the parser must have finished too. The stock profile’s embedded editorial headlines are display-only. [EDGAR filing access](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) · [Press Release Feed coverage](https://pressreleasefeed.org/docs)

The publisher checks every 15 minutes while running. New contributing evidence, coverage-status changes and expiring events can trigger immediate publication on that check. With unchanged evidence, decay is republished hourly. The JSON records the cutoff, source status, original dates, first availability, component points, related reports and coverage. A failed press feed can use the prior local observations and marks the source as cached. Every public snapshot is dated so a visitor can see when updates paused.

Run `python3 stock_rankings.py` to build the ranking against your local collector and stock directory. The default news cache lives alongside the local filing database. Each run records source observations at their actual discovery time. Historical filings downloaded during startup become eligible when collected. A forward evaluation must also allow for score publication and trading delays.

## Top-ten backtest

The published-ranking study freezes the most recent ranking successfully deployed to GitHub Pages by 9:15 a.m. New York time on each NYSE session. The score and its deployment must both fall after the previous session’s decision cutoff. A missing update or fewer than ten issuers leaves that session ineligible. Each entry links to its exact ranking and deployment receipt. Re-publishing the same file does not restart its clock. [Public backtest and cohort history](https://samuel-mingdao-ma.github.io/sec-event-research/backtest.html)

Ten equal-dollar positions enter at the regular-session open. Exit at the close of session 1, 5 or 20, counting entry day as session 1. Each basket pays 10 basis points on purchase and sale. The primary comparison is gross SPY from the same open to the same close. The report also provides SPY after the same costs. Returns include the vendor's recorded splits and cash distributions reinvested at the ex-date close. Unavailable required prices leave the entire observation unresolved. A daily basket with a missing delisting payment can affect the measured average, so the report lists incomplete observations. Means and win rates are calculated across completed entry dates, with all dates equally weighted. Longer holding periods overlap and do not represent independent bets or a compounded trading account. [NYSE hours and calendar](https://www.nyse.com/trade/hours-calendars)

The deployment archive and market-data cache live under `~/Library/Application Support/SECEventResearch/data/backtest/`. To rebuild the published-ranking study in a checkout, run `python3 backtest_report.py` with an authenticated GitHub CLI. The publisher rechecks matured windows on its regular 15-minute cycle. Market bars and corporate actions come from **post-no-preference/stocks** under CC BY-SA 4.0. The report records the source revision and publishes the adjusted, aggregated performance under the same license. Use the stored revision with `FILINGDESK_PRICE_REVISION` to reproduce a study. [Price database](https://www.dolthub.com/repositories/post-no-preference/stocks) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

### Reproduce the historical reconstruction

The historical study applies the December 2026 rules to an October 2026 source sample. It starts with the September 30 Nasdaq/SEC listing directory. Every morning it keeps only ticker and issuer pairs still present in the archived listings available by the cutoff. It uses original SEC filings and dated GDELT news records. The source sample and the live feed have different coverage. Each historical cutoff is simulated, and each included disclosure must already have been public. The downloadable inputs include the scored names, their evidence clocks, SEC document hashes and independently archived news references. [October decision inputs](https://samuel-mingdao-ma.github.io/sec-event-research/data/v1/backtest-replay-inputs.json)

Run the following commands from a checkout to recalculate the historical basket and benchmark returns using the published decisions and the original price vintage.

```sh
revision=$(python3 -c 'import json; print(json.load(open("docs/data/v1/backtest.json"))["historical"]["price_source"]["revision"])')
FILINGDESK_PRICE_REVISION="$revision" python3 backtest_report.py --historical-inputs docs/data/v1/backtest-replay-inputs.json
```

`historical_listing_status.py` reconstructs the daily listing filters. `historical_replay.py` builds the decisions from archived source documents, including originals located with the optional [8-K text screen](validation/screen_historical_8k.py). `historical_news.py` checks candidate headlines against dated GDELT records. To rebuild the evidence and ranked names from the frozen source manifest, run `python3 historical_replay.py --from-study docs/data/v1/backtest-replay-inputs.json`. The source investigation and price measurements are separate steps, so changing a price cannot change the ranked names. [Historical news evidence](validation/historical_news_2026_10.json)

## Stock search

Search by ticker or company name and select a listing to see its price, absolute and percentage change, a volume chart, and dated news and press releases. Expand the end-of-day trading summary for the closing session’s open, trading range, and reported volume. Each listing has a shareable URL. SEC filing details link back to the issuer’s listings through its CIK. [Example stock profile](https://samuel-mingdao-ma.github.io/sec-event-research/stocks.html?symbol=AAPL)

The public directory at `docs/data/v1/stocks.json` combines Nasdaq Trader listings with SEC issuer identifiers. It covers common equity, share classes, and depositary receipts on Nasdaq, NYSE, NYSE American, NYSE Arca, Cboe BZX and the Texas Stock Exchange. For Texas-listed stocks, verified secondary TradingView symbols are matched by issuer and share class. The listing shown above the chart comes from Nasdaq Trader. External market-data cards may still display a former venue. ETF, debt, preferred stock and test issue filters use the source’s flags and security descriptions. The directory’s `as_of` is the Nasdaq Trader file creation time in UTC. The publisher checks it daily while the host is running. To rebuild it locally, run `python3 stock_directory.py`. [Nasdaq Trader symbol directory](https://www.nasdaqtrader.com/Trader.aspx?id=SymbolDirDefs) · [SEC ticker and exchange mappings](https://www.sec.gov/files/company_tickers_exchange.json)

Press Release Feed supplies dated English-language releases mentioning the selected ticker and links each headline to its source page. Its ticker index covers about 3,000 US-listed companies. TradingView supplies the market display and symbol-specific Top Stories directly to visitors’ browsers. A D next to a price indicates delayed data. Trading venue and delay vary by instrument. Quotelinks supplies a separate end-of-day summary with its trading date where available. Curated headlines can be sparse or older, and each profile links to the full company news page. Embedded quotes and headlines are for viewing. The local historical research database collects SEC filings. [Widget market coverage](https://www.tradingview.com/widget-docs/markets/north-america/) · [TradingView widget integrations](https://www.tradingview.com/widget-docs/tutorials/iframe/build-page/widget-integration/) · [Press Release Feed coverage](https://pressreleasefeed.org/docs) · [Quotelinks end-of-day data](https://www.quotelinks.com/widgets/stockcard.html)

## Coverage and timestamps

Every 60 seconds, the collector polls the SEC Latest Filings feeds for Forms 8-K, 6-K, 10-K, 10-Q, and 20-F, including their /A amendments. It archives the text of 8-K and 6-K filings and their EX-99 exhibits by URL and SHA-256 hash. It parses HTML and plain text and archives binary exhibits. For periodic reports, it saves the original index and document links for future research on company relationships.

Each hour, the collector reconciles completed filing days against the official master index. The first run starts at the latest completed index. Subsequent runs resume from the last completed date. Network failures enter a retry queue. The collector backs off after an SEC rate limit or denial and records the reason for a delayed retry of any resource that returns HTTP 403. [SEC feeds](https://www.sec.gov/files/about/secrss.shtml) · [SEC daily indexes and access policy](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

| Table or field | What it records |
|---|---|
| `filings.source_updated_at` | Update time reported by the SEC feed, when available. Daily indexes omit this field. |
| `filings.accepted_at` | SEC acceptance time from the filing index, converted from US Eastern time to UTC. Publication, local discovery, and completed extraction are separate events. |
| `filings.first_seen_at`, `acquisition` | UTC time when the first local discovery response contained this accession. The acquisition field distinguishes startup, a later poll, and a daily-index backfill. |
| `documents.received_at`, `sha256`, `raw_gzip` | UTC time when this version finished downloading, its checksum, and its losslessly compressed original bytes. |
| `documents.parsed_at`, `guidance.ready_at` | Local completion time for parsing the document and the time a specific result became available. Parsing status is recorded even when no range qualifies. |
| `parse_runs` | First completion time and observation count for each recorded document and parser version, including runs that returned zero observations. |
| `polls`, `targets` | Success or failure, returned and added counts for each poll, and document-level work status and retry reasons. |

`filings` deduplicates by SEC accession number, `filing_issuers` preserves the issuers on a joint filing, and `documents` preserves observed versions. An amendment with a new accession is a new filing. A later feed update for a known accession triggers another fetch. Silent replacements may go undetected. A local backfill or historical download timestamp measures when this collector saw a document and cannot establish when a trader could originally have acted on it.

## Interpret guidance results

Comparable guidance covers consolidated full-year revenue for the same fiscal year and reporting scope. Endpoints are stored in US dollars. The percentage change is calculated from the previous and current midpoints. Each result includes its source evidence and parser code hash.

- `explicit_in_document` means the filing gives both the old and new ranges.
- `versus_last_observed_filing` links to an earlier filing for the same issuer CIK and fiscal year that the collector had already parsed when the current result became available. If the most recent earlier filing has conflicting ranges, only the current observation is retained. Other public updates may have occurred between the two observed filings.
- `range_only` means the collector found a current range without a sufficiently clear previous value. A skipped document, a missed extraction, and unchanged guidance are distinct outcomes.

[Frozen parser and held-out results](validation/summary.md) · [Labels and reproduction guide](validation/README.md)

```sh
python3 -m unittest discover -s tests
python3 validation/fetch_originals.py
python3 validation/evaluate.py validation/extended_a
python3 validation/evaluate.py validation/extended_b
python3 validation/evaluate.py validation/stream_controls
```
