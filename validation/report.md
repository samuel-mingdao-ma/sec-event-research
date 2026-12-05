# SEC 营收指引提取核验

本组包括 26 份文档，覆盖 11 家公司。金额统一为美元。

| Metric | Correct / total |
|---|---:|
| exact_documents | 26/26 |
| skip_specificity | 9/9 |
| range_recall | 17/17 |
| range_precision | 17/17 |
| main_year | 17/17 |
| main_low | 17/17 |
| main_high | 17/17 |
| baseline_observations | 4/4 |
| two_document_old_and_new | 12/12 |
| end_to_end_old_new_direction | 13/13 |
| end_to_end_unchanged | 5/5 |
| direction_only | 13/13 |
| in_doc_old_and_new | 4/4 |
| end_to_end_down | 4/4 |
| end_to_end_up | 4/4 |

区间精确命中要求财年、低值和高值全部一致。漏提和多提的行分别进入召回率和精确率的分母。单篇新旧区间核验和前后两篇公告核验可涵盖同一事件，因此不能把两个分母相加。端到端指标按时间顺序比较本篇明确旧值或此前成功提取的同公司同财年记录，同时要求新旧两对端点与方向全部正确。initial/snapshot 只评估有无起始观察。

| 公告 | 人工分类 | 当前区间/跳过 | 单篇新旧 | 前后两篇 | 端到端变动 |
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

逐条标注理由见 gold.json，实际提取的原文证据及错误见 results.json。来源、原件路径与摘要校验值见 sources.json。
