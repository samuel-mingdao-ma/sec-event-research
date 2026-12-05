# Full-year revenue guidance validation

Frozen extractor SHA-256: `f634ea7ca0351ecc1a16c704545130bcddd4939a93293b4efab1017f08c36bfc`.

The validation covers 215 distinct SEC accessions. We used 26 challenging filings for development, evaluated the frozen parser on 125 held-out earnings releases, and checked it for false positives on 64 routine filings. The project assigned each reference label and recorded its rationale from the original SEC document. The labels have not undergone independent human audit.

| Cohort | Filings | Exact current ranges or correct skip | Correct / reported ranges | Correct / eligible ranges | Both ranges and direction correct |
|---|---:|---:|---:|---:|---:|
| [Development](report.md) | 26 | 26/26 | 17/17 | 17/17 | 13/13 |
| [Software and IT services](extended_a/report.md) | 64 | 37/64 | 28/28 | 28/55 | 18/34 |
| [Pharmaceuticals and healthcare](extended_b/report.md) | 61 | 52/61 | 31/35 | 31/38 | 18/26 |
| **Combined held-out earnings releases** | **125** | **89/125** | **59/63 (93.7%)** | **59/93 (63.4%)** | **36/60 (60.0%)** |
| [Collector-stream negative controls](stream_controls/report.md) | 64 | 64/64 | — | — | — |

A filing can give guidance for two fiscal years, so filing and range counts can differ. We compare amounts to the nearest dollar and assign direction by midpoint. The parser can use a previous range stated in the current document or the last available observation for the same issuer and fiscal year. A change counts as fully correct only when all four endpoints and the direction match. Of five downward revisions in the holdout, the parser fully recovered one. The sample clusters around a small number of issuers, sectors, and reporting templates. The original development parser and its errors are preserved in the [baseline report](baseline/report.md).

In Okta's FY2025 disclosures, the parser linked a previous range of $2.460–$2.470 billion to a new range of $2.495–$2.505 billion. A Merck filing illustrates a failure case: it presented forecasts both including Organon and on a continuing-operations basis, and the parser returned a single range. An analyst can use the Okta observation as a research candidate and should review the Merck case before treating the figures as comparable. [Okta filing](https://www.sec.gov/Archives/edgar/data/1660134/000166013424000019/okta-01312024_ex991.htm) · [Merck filing](https://www.sec.gov/Archives/edgar/data/310158/000110465921056877/tm2114316d1_ex99-1.htm)

In each cohort, `sources.json` records document URLs and SHA-256 checksums, `gold.json` stores the reference values and supporting evidence, and `results.json` records each parser prediction. The scores can be reproduced offline from the archived files. Strategy returns require a separate backtest.

We also replayed all 125 held-out earnings filings in SEC acceptance order through the collector's parsing, SQLite storage, and prior-range comparison logic. It stored 63 ranges. Both ranges, direction, and percentage change in midpoint were correct for 36 of 60 comparable events, agreeing case by case with the offline evaluation. All 36 used a previously observed filing. The replay recorded its actual local receipt times and preserved historical acceptance times separately. [SQLite replay results](store_replay.json)
