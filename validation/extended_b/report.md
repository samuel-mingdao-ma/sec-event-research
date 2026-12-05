# SEC Revenue Guidance Extraction Results

This sample covers 61 filings from 3 issuers. All amounts are in US dollars.

| Metric | Correct / total |
|---|---:|
| Filings with all expected ranges or a correct skip | 52/61 |
| Filings correctly skipped | 22/23 |
| Expected ranges captured exactly (recall) | 31/38 |
| Reported ranges that match exactly (precision) | 31/35 |
| Primary range with the correct fiscal year | 33/38 |
| Primary range with the correct year and lower bound | 31/38 |
| Primary range with the correct year and upper bound | 31/38 |
| Initial and snapshot observations identified correctly | 9/12 |
| Prior and current ranges across paired filings | 18/26 |
| Exact prior range, current range and direction | 18/26 |
| Fully matched decreases | 1/3 |
| Changes with the correct direction | 18/26 |
| Fully matched unchanged midpoints | 6/6 |
| Fully matched increases | 11/17 |
| Prior and current ranges within one filing | 0/1 |

An exact range matches the fiscal year and both bounds. Recall uses every expected range as its denominator. Precision uses every range the extractor reported.

The single-filing and paired-filing checks can cover the same event. End-to-end scoring processes filings in chronological order and uses an explicit prior range or the last successfully extracted range for the same issuer and fiscal year. A match requires all four bounds and the direction of the midpoint change. Initial and snapshot cases are scored as starting observations.

✓ = pass, ✗ = miss, — = not applicable

| SEC filing | Reference label | Current range or skip | Both ranges in one filing | Both ranges across filings | End-to-end change |
|---|---|---|---|---|---|
| [abt_2020-01-22](https://www.sec.gov/Archives/edgar/data/1800/000110465920005717/tm205456d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [amgn_2020-01-30](https://www.sec.gov/Archives/edgar/data/318154/000031815420000012/amgn-20191231xq4ex991.htm) | snapshot | ✓ | — | — | — |
| [mrk_2020-02-05](https://www.sec.gov/Archives/edgar/data/310158/000110465920010958/tm206551d1_ex99-1.htm) | snapshot | ✓ | — | — | — |
| [abt_2020-04-16](https://www.sec.gov/Archives/edgar/data/1800/000110465920047187/tm2015945d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [mrk_2020-04-28](https://www.sec.gov/Archives/edgar/data/310158/000110465920051922/tm2016917d1_ex99-1.htm) | down | ✗ | — | ✗ | ✗ |
| [amgn_2020-04-30](https://www.sec.gov/Archives/edgar/data/318154/000031815420000027/amgn-2020331xq1ex991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [abt_2020-07-16](https://www.sec.gov/Archives/edgar/data/1800/000110465920083929/tm2024852d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [amgn_2020-07-28](https://www.sec.gov/Archives/edgar/data/318154/000031815420000046/amgn-2020630xq1ex991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [mrk_2020-07-31](https://www.sec.gov/Archives/edgar/data/310158/000110465920088675/tm2026006d1_ex99-1.htm) | up | ✓ | — | ✗ | ✗ |
| [abt_2020-10-21](https://www.sec.gov/Archives/edgar/data/1800/000110465920116611/tm2033805d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [mrk_2020-10-27](https://www.sec.gov/Archives/edgar/data/310158/000110465920118364/tm2032785d1_ex99-1.htm) | up | ✓ | — | ✓ | ✓ |
| [amgn_2020-10-28](https://www.sec.gov/Archives/edgar/data/318154/000031815420000058/amgn-2020930xq3ex991.htm) | unchanged | ✓ | ✗ | ✓ | ✓ |
| [abt_2021-01-27](https://www.sec.gov/Archives/edgar/data/1800/000110465921007942/tm214153d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [amgn_2021-02-02](https://www.sec.gov/Archives/edgar/data/318154/000031815421000005/amgn-20201231xq4ex991.htm) | snapshot | ✓ | — | — | — |
| [mrk_2021-02-04](https://www.sec.gov/Archives/edgar/data/310158/000110465921011912/tm213179d2_ex99-1.htm) | snapshot | ✓ | — | — | — |
| [abt_2021-04-20](https://www.sec.gov/Archives/edgar/data/1800/000110465921052205/tm2113390d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [amgn_2021-04-27](https://www.sec.gov/Archives/edgar/data/318154/000031815421000017/amgn-2021331xq1ex991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [mrk_2021-04-29](https://www.sec.gov/Archives/edgar/data/310158/000110465921056877/tm2114316d1_ex99-1.htm) | skip | ✗ | — | — | — |
| [abt_2021-07-22](https://www.sec.gov/Archives/edgar/data/1800/000110465921094680/tm2122884d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [mrk_2021-07-29](https://www.sec.gov/Archives/edgar/data/310158/000110465921097239/tm2123400d1_ex99-1.htm) | snapshot | ✓ | — | — | — |
| [amgn_2021-08-03](https://www.sec.gov/Archives/edgar/data/318154/000031815421000031/amgn-2021630xq2ex991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [abt_2021-10-20](https://www.sec.gov/Archives/edgar/data/1800/000110465921127874/tm2130546d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [mrk_2021-10-28](https://www.sec.gov/Archives/edgar/data/310158/000110465921130675/tm2131077d1_ex99-1.htm) | up | ✓ | — | ✓ | ✓ |
| [amgn_2021-11-02](https://www.sec.gov/Archives/edgar/data/318154/000031815421000042/amgn-2021930xq3ex991.htm) | down | ✓ | — | ✓ | ✓ |
| [abt_2022-01-26](https://www.sec.gov/Archives/edgar/data/1800/000110465922007648/tm224433d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [mrk_2022-02-03](https://www.sec.gov/Archives/edgar/data/310158/000110465922011130/tm222755d1_ex99-1.htm) | snapshot | ✗ | — | — | — |
| [amgn_2022-02-07](https://www.sec.gov/Archives/edgar/data/318154/000031815422000005/amgenq42021earningsrelease.htm) | skip | ✓ | — | — | — |
| [abt_2022-04-20](https://www.sec.gov/Archives/edgar/data/1800/000110465922047560/tm2213006d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [mrk_2022-04-21](https://www.sec.gov/Archives/edgar/data/310158/000110465922047977/tm2212593d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [amgn_2022-04-27](https://www.sec.gov/Archives/edgar/data/318154/000031815422000019/amgenq12022earningsrelease.htm) | snapshot | ✓ | — | — | — |
| [mrk_2022-04-28](https://www.sec.gov/Archives/edgar/data/310158/000110465922051588/tm2213615d1_ex99-1.htm) | up | ✗ | — | ✗ | ✗ |
| [abt_2022-07-20](https://www.sec.gov/Archives/edgar/data/1800/000110465922081006/tm2221376d1_ex99-1.htm) | skip | ✓ | — | — | — |
| [mrk_2022-07-28](https://www.sec.gov/Archives/edgar/data/310158/000110465922083410/tm2221828d1_ex99-1.htm) | up | ✗ | — | ✗ | ✗ |
| [amgn_2022-08-04](https://www.sec.gov/Archives/edgar/data/318154/000031815422000039/amgn-2022630earningsrelease.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [abt_2022-10-19](https://www.sec.gov/Archives/edgar/data/1800/000162828022026588/abt-20221019xexhibitx991.htm) | skip | ✓ | — | — | — |
| [mrk_2022-10-27](https://www.sec.gov/Archives/edgar/data/310158/000110465922111729/tm2227726d1_ex99-1.htm) | up | ✗ | — | ✗ | ✗ |
| [amgn_2022-11-03](https://www.sec.gov/Archives/edgar/data/318154/000031815422000053/amgn-2022930earningsrelease.htm) | up | ✓ | — | ✓ | ✓ |
| [abt_2023-01-25](https://www.sec.gov/Archives/edgar/data/1800/000162828023001516/abt-202212523xexhibitx99111.htm) | skip | ✓ | — | — | — |
| [amgn_2023-01-31](https://www.sec.gov/Archives/edgar/data/318154/000031815423000011/amgn-20221231earningsrelea.htm) | snapshot | ✓ | — | — | — |
| [mrk_2023-02-02](https://www.sec.gov/Archives/edgar/data/310158/000110465923009552/tm235007d1_ex99-1.htm) | snapshot | ✓ | — | — | — |
| [abt_2023-04-19](https://www.sec.gov/Archives/edgar/data/1800/000162828023012020/abt-2023q1xexhibitx991.htm) | skip | ✓ | — | — | — |
| [mrk_2023-04-27](https://www.sec.gov/Archives/edgar/data/310158/000110465923050654/tm2313695d1_ex99-1.htm) | up | ✓ | — | ✓ | ✓ |
| [amgn_2023-04-27](https://www.sec.gov/Archives/edgar/data/318154/000031815423000026/amgn-2023331earningsrelease.htm) | up | ✓ | — | ✓ | ✓ |
| [abt_2023-07-20](https://www.sec.gov/Archives/edgar/data/1800/000162828023025156/abt-2023q2xexhibitx991.htm) | skip | ✓ | — | — | — |
| [mrk_2023-08-01](https://www.sec.gov/Archives/edgar/data/310158/000110465923086030/tm2322190d1_ex99-1.htm) | up | ✓ | — | ✓ | ✓ |
| [amgn_2023-08-03](https://www.sec.gov/Archives/edgar/data/318154/000031815423000049/amgn-2023630earningsrelease.htm) | up | ✓ | — | ✓ | ✓ |
| [abt_2023-10-18](https://www.sec.gov/Archives/edgar/data/1800/000162828023034544/abt-2023q3xexhibitx991.htm) | skip | ✓ | — | — | — |
| [mrk_2023-10-26](https://www.sec.gov/Archives/edgar/data/310158/000110465923111585/tm2328962d1_ex99-1.htm) | up | ✗ | — | ✗ | ✗ |
| [amgn_2023-10-31](https://www.sec.gov/Archives/edgar/data/318154/000031815423000061/amgn-2023930earningsrelease.htm) | snapshot | ✓ | — | — | — |
| [abt_2024-01-24](https://www.sec.gov/Archives/edgar/data/1800/000162828024002009/abt-2023q4xexhibitx991.htm) | skip | ✓ | — | — | — |
| [mrk_2024-02-01](https://www.sec.gov/Archives/edgar/data/310158/000110465924009109/tm244517d1_ex99-1.htm) | snapshot | ✓ | — | — | — |
| [amgn_2024-02-06](https://www.sec.gov/Archives/edgar/data/318154/000031815424000004/amgn-20231231earningsrelea.htm) | snapshot | ✓ | — | — | — |
| [abt_2024-04-17](https://www.sec.gov/Archives/edgar/data/1800/000162828024016497/abt-2024q1xexhibitx991.htm) | skip | ✓ | — | — | — |
| [mrk_2024-04-25](https://www.sec.gov/Archives/edgar/data/310158/000110465924051517/tm2412490d1_ex99-1.htm) | up | ✓ | — | ✓ | ✓ |
| [amgn_2024-05-02](https://www.sec.gov/Archives/edgar/data/318154/000031815424000018/amgn-20240331earningsrelea.htm) | up | ✓ | — | ✓ | ✓ |
| [abt_2024-07-18](https://www.sec.gov/Archives/edgar/data/1800/000162828024032182/abt-2024q2xexhibitx991.htm) | skip | ✓ | — | — | — |
| [mrk_2024-07-30](https://www.sec.gov/Archives/edgar/data/310158/000110465924083722/tm2420272d1_ex99-1.htm) | up | ✗ | — | ✗ | ✗ |
| [amgn_2024-08-06](https://www.sec.gov/Archives/edgar/data/318154/000031815424000033/amgn-20240630earningsrelea.htm) | up | ✓ | — | ✓ | ✓ |
| [abt_2024-10-16](https://www.sec.gov/Archives/edgar/data/1800/000162828024042893/abt-2024q3xexhibitx991.htm) | skip | ✓ | — | — | — |
| [amgn_2024-10-30](https://www.sec.gov/Archives/edgar/data/318154/000031815424000042/amgn-20240930earningsrelea.htm) | up | ✓ | — | ✓ | ✓ |
| [mrk_2024-10-31](https://www.sec.gov/Archives/edgar/data/310158/000110465924112841/tm2426878d1_ex99-1.htm) | down | ✗ | — | ✗ | ✗ |

Review the reference labels and their rationale in `gold.json`, extracted evidence and errors in `results.json`, and source URLs, local filenames and checksums in `sources.json`.
