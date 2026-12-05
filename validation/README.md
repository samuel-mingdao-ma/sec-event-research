# Reproduce the filing validation

After cloning the project, run `python3 validation/fetch_originals.py` to download and verify the SEC originals listed in the source manifests. Once downloaded, the evaluations run offline.

```bash
python3 validation/evaluate.py validation
python3 validation/evaluate.py validation --parser validation/baseline/extractor.py --out /tmp/sec-guidance-baseline
```

The development set contains 26 distinct SEC accessions from 11 issuers. Seventeen contain eligible full-year USD consolidated revenue ranges, and nine should be skipped. The set includes revisions and reaffirmations in successive quarters. It also covers quarterly guidance, withdrawals, product-specific revenue, euro-denominated forecasts, growth percentages, and changes in consolidation scope following a divestiture. These deliberately selected cases do not establish market-wide event frequencies.

- `raw/` holds the complete downloaded SEC files. `sources.json` records each document URL, SEC index page, SEC acceptance time, UTC download time, and SHA-256 checksum. The download timestamp records when this project obtained the file.
- `gold.json` contains the reviewed fiscal year, range endpoints in US dollars, reference filing, and label rationale. `prior_in_doc` is populated only when the filing gives the old numbers. `prior_doc` points to an earlier original for the same fiscal year. The `initial` label identifies newly issued annual guidance. A `snapshot` is the first value observed in the corpus when the date of initial guidance cannot be established. Both count as starting observations in the numeric evaluation.
- `results.json` records predictions, evidence, reference values, field-level checks, and the SHA-256 hashes of the parser and label file. `report.md` summarizes each result and links the accession to the original filing.
- `baseline/` preserves the first parser and its results. We froze the labels before the initial evaluation. We then used these 26 files to improve handling of annual-section headings, prior ranges that wrap onto another line, and divestitures. The current `report.md` therefore reports development-set regression results. Evaluate each additional cohort separately and use its recorded parser hash to identify the version.

## How the scores work

A current range counts as correct only when its fiscal year and both endpoints match. A single-document revision also requires the previous endpoints to match the figures explicitly cited in that document. In chronological evaluation, the parser can use an earlier range it successfully extracted for the same issuer and fiscal year.

Amounts are compared to the nearest US dollar. Direction follows the movement in the range midpoint. A range that changes width but keeps the same midpoint is labeled `unchanged`. All endpoints must still match.

The chronological evaluation covers the labeled filings in each cohort. It tests extraction and linking and cannot establish that the corpus includes every intermediate update. Trading returns and executable prices at the time of the original announcement are outside this evaluation.
