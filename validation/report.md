# SEC Revenue Guidance Extraction Results

This sample covers 26 filings from 11 issuers. All amounts are in US dollars.

| Metric | Correct / total |
|---|---:|
| Filings with all expected ranges or a correct skip | 26/26 |
| Filings correctly skipped | 9/9 |
| Expected ranges captured exactly (recall) | 17/17 |
| Reported ranges that match exactly (precision) | 17/17 |
| Primary range with the correct fiscal year | 17/17 |
| Primary range with the correct year and lower bound | 17/17 |
| Primary range with the correct year and upper bound | 17/17 |
| Initial and snapshot observations identified correctly | 4/4 |
| Prior and current ranges across paired filings | 12/12 |
| Exact prior range, current range and direction | 13/13 |
| Fully matched unchanged midpoints | 5/5 |
| Changes with the correct direction | 13/13 |
| Prior and current ranges within one filing | 4/4 |
| Fully matched decreases | 4/4 |
| Fully matched increases | 4/4 |

An exact range matches the fiscal year and both bounds. Recall uses every expected range as its denominator. Precision uses every range the extractor reported.

The single-filing and paired-filing checks can cover the same event. End-to-end scoring processes filings in chronological order and uses an explicit prior range or the last successfully extracted range for the same issuer and fiscal year. A match requires all four bounds and the direction of the midpoint change. Initial and snapshot cases are scored as starting observations.

✓ = pass, ✗ = miss, — = not applicable

| SEC filing | Reference label | Current range or skip | Both ranges in one filing | Both ranges across filings | End-to-end change |
|---|---|---|---|---|---|
| [pen20withdraw](https://www.sec.gov/Archives/edgar/data/1321732/000132173220000057/ex9914062020.htm) | skip | ✓ | — | — | — |
| [acor20seg](https://www.sec.gov/Archives/edgar/data/1008848/000156459020021240/acor-ex991_26.htm) | skip | ✓ | — | — | — |
| [pfe23init](https://www.sec.gov/Archives/edgar/data/78003/000007800323000004/pfe-12312022xex99.htm) | initial | ✓ | — | — | — |
| [pfe23q1](https://www.sec.gov/Archives/edgar/data/78003/000162828023014759/pfe-04022023xex99.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [pfe23q2](https://www.sec.gov/Archives/edgar/data/78003/000007800323000085/pfe-07022023xex99.htm) | down | ✓ | ✓ | ✓ | ✓ |
| [pfe23cut](https://www.sec.gov/Archives/edgar/data/78003/000007800323000099/ex99_pressrelease1013.htm) | down | ✓ | ✓ | ✓ | ✓ |
| [pfe23q3](https://www.sec.gov/Archives/edgar/data/78003/000007800323000111/pfe-10012023xex99.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [dhr24pct](https://www.sec.gov/Archives/edgar/data/313616/000031361624000006/dhr-20240130xex991.htm) | skip | ✓ | — | — | — |
| [smwb24init](https://www.sec.gov/Archives/edgar/data/1842731/000184273124000006/a6-kxex992xq42023smwbsha.htm) | initial | ✓ | — | — | — |
| [infa24init](https://www.sec.gov/Archives/edgar/data/1868778/000186877824000003/infa-2023q4x8k_ex991final.htm) | initial | ✓ | — | — | — |
| [lulu24init](https://www.sec.gov/Archives/edgar/data/1397187/000139718724000009/lulu-20240128xex991.htm) | initial | ✓ | — | — | — |
| [infa24q1](https://www.sec.gov/Archives/edgar/data/1868778/000186877824000018/infa-2024q1x8k_ex991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [tost24q1](https://www.sec.gov/Archives/edgar/data/1650164/000165016424000175/tost-20240331xexhibit991.htm) | skip | ✓ | — | — | — |
| [smwb24q1](https://www.sec.gov/Archives/edgar/data/1842731/000184273124000031/a6-kxex992xq12024smwbsha.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [lulu24q1](https://www.sec.gov/Archives/edgar/data/1397187/000139718724000023/lulu-20240428xex991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [infa24q2](https://www.sec.gov/Archives/edgar/data/1868778/000186877824000025/infa-2024q2x8k_ex991.htm) | down | ✓ | ✓ | ✓ | ✓ |
| [smwb24q2](https://www.sec.gov/Archives/edgar/data/1842731/000184273124000054/q22024smwbshareholderlet.htm) | up | ✓ | — | ✓ | ✓ |
| [nvda25q2](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000262/q2fy25pr.htm) | skip | ✓ | — | — | — |
| [lulu24q2](https://www.sec.gov/Archives/edgar/data/1397187/000139718724000033/lulu-20240728xex991.htm) | down | ✓ | — | ✓ | ✓ |
| [smwb24q3](https://www.sec.gov/Archives/edgar/data/1842731/000184273124000082/q32024smwbshareholderlet.htm) | up | ✓ | — | ✓ | ✓ |
| [lulu24q3](https://www.sec.gov/Archives/edgar/data/1397187/000139718724000040/lulu-20241027xex991.htm) | up | ✓ | — | ✓ | ✓ |
| [lulu25pre](https://www.sec.gov/Archives/edgar/data/1397187/000139718725000004/lulu-20250113xex991.htm) | skip | ✓ | — | — | — |
| [nvda25h20](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000082/nvda-20250409.htm) | skip | ✓ | — | — | — |
| [asml25eur](https://www.sec.gov/Archives/edgar/data/937966/000093796625000014/pressreleasequarterlyresul.htm) | skip | ✓ | — | — | — |
| [pfe26q2](https://www.sec.gov/Archives/edgar/data/78003/000007800326000094/pfe-6282026xex99.htm) | up | ✓ | ✓ | — | ✓ |
| [note26sale](https://www.sec.gov/Archives/edgar/data/1823466/000119312526380190/d111500dex991.htm) | skip | ✓ | — | — | — |

Review the reference labels and their rationale in `gold.json`, extracted evidence and errors in `results.json`, and source URLs, local filenames and checksums in `sources.json`.
