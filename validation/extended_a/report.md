# SEC 营收指引提取核验

本组包括 64 份文档，覆盖 8 家公司。金额统一为美元。

| Metric | Correct / total |
|---|---:|
| exact_documents | 37/64 |
| range_recall | 28/55 |
| range_precision | 28/28 |
| main_year | 27/54 |
| main_low | 27/54 |
| main_high | 27/54 |
| baseline_observations | 9/20 |
| skip_specificity | 10/10 |
| two_document_old_and_new | 18/34 |
| end_to_end_old_new_direction | 18/34 |
| end_to_end_up | 15/29 |
| direction_only | 18/34 |
| end_to_end_down | 0/2 |
| end_to_end_unchanged | 3/3 |

区间精确命中要求财年、低值和高值全部一致。漏提和多提的行分别进入召回率和精确率的分母。单篇新旧区间核验和前后两篇公告核验可涵盖同一事件，因此不能把两个分母相加。端到端指标按时间顺序比较本篇明确旧值或此前成功提取的同公司同财年记录，同时要求新旧两对端点与方向全部正确。initial/snapshot 只评估有无起始观察。

| 公告 | 人工分类 | 当前区间/跳过 | 单篇新旧 | 前后两篇 | 端到端变动 |
|---|---|---|---|---|---|
| [ddog20231107](https://www.sec.gov/Archives/edgar/data/1561550/000156155023000053/ex-991x20230930x8k.htm) | snapshot | ✓ | — | — | — |
| [zm20231120](https://www.sec.gov/Archives/edgar/data/1585521/000158552123000246/zm-20231120ex991.htm) | snapshot | ✗ | — | — | — |
| [okta20231129](https://www.sec.gov/Archives/edgar/data/1660134/000166013423000065/okta-10312023_ex991.htm) | snapshot | ✓ | — | — | — |
| [crm20231129](https://www.sec.gov/Archives/edgar/data/1108524/000110852423000046/crm-q3fy24xexhibit991.htm) | snapshot | ✓ | — | — | — |
| [box20231205](https://www.sec.gov/Archives/edgar/data/1372612/000095017023068148/box-ex99_1.htm) | snapshot | ✗ | — | — | — |
| [mdb20231205](https://www.sec.gov/Archives/edgar/data/1441816/000144181623000239/mdb-103123xex991xrelease.htm) | snapshot | ✗ | — | — | — |
| [docu20231207](https://www.sec.gov/Archives/edgar/data/1261333/000126133323000101/q324ex-991er.htm) | snapshot | ✗ | — | — | — |
| [asgn20240207](https://www.sec.gov/Archives/edgar/data/890564/000089056424000005/earningsrelease-q423.htm) | skip | ✓ | — | — | — |
| [ddog20240213](https://www.sec.gov/Archives/edgar/data/1561550/000156155024000004/ex-991x20231231x8k.htm) | snapshot | ✓ | — | — | — |
| [zm20240226](https://www.sec.gov/Archives/edgar/data/1585521/000158552124000025/zm-20240226ex991.htm) | skip | ✓ | — | — | — |
| [okta20240228](https://www.sec.gov/Archives/edgar/data/1660134/000166013424000019/okta-01312024_ex991.htm) | up | ✓ | — | ✓ | ✓ |
| [crm20240228](https://www.sec.gov/Archives/edgar/data/1108524/000110852424000002/crm-q4fy24xexhibit991.htm) | initial | ✓ | — | — | — |
| [box20240305](https://www.sec.gov/Archives/edgar/data/1372612/000095017024025868/box-ex99_1.htm) | snapshot | ✗ | — | — | — |
| [docu20240307](https://www.sec.gov/Archives/edgar/data/1261333/000126133324000027/q424ex-991er.htm) | snapshot | ✗ | — | — | — |
| [mdb20240307](https://www.sec.gov/Archives/edgar/data/1441816/000144181624000045/mdb-13124xex991xrelease.htm) | snapshot | ✗ | — | — | — |
| [asgn20240424](https://www.sec.gov/Archives/edgar/data/890564/000089056424000009/earningsrelease-q124.htm) | skip | ✓ | — | — | — |
| [ddog20240507](https://www.sec.gov/Archives/edgar/data/1561550/000156155024000048/ex-991x20240331x8k.htm) | up | ✓ | — | ✓ | ✓ |
| [zm20240520](https://www.sec.gov/Archives/edgar/data/1585521/000158552124000091/zm-20240430ex991.htm) | snapshot | ✗ | — | — | — |
| [box20240528](https://www.sec.gov/Archives/edgar/data/1372612/000095017024065181/box-ex99_1.htm) | down | ✗ | — | ✗ | ✗ |
| [okta20240529](https://www.sec.gov/Archives/edgar/data/1660134/000166013424000085/okta-4302024_ex991.htm) | up | ✓ | — | ✓ | ✓ |
| [crm20240529](https://www.sec.gov/Archives/edgar/data/1108524/000110852424000007/crm-q1fy25xexhibit991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [mdb20240530](https://www.sec.gov/Archives/edgar/data/1441816/000144181624000108/mdb-43024xex991xrelease.htm) | down | ✗ | — | ✗ | ✗ |
| [docu20240606](https://www.sec.gov/Archives/edgar/data/1261333/000126133324000083/q125ex-991er.htm) | up | ✗ | — | ✗ | ✗ |
| [asgn20240724](https://www.sec.gov/Archives/edgar/data/890564/000089056424000017/earningsrelease-q224.htm) | skip | ✓ | — | — | — |
| [ddog20240808](https://www.sec.gov/Archives/edgar/data/1561550/000156155024000109/ex-991x20240630x8k.htm) | up | ✓ | — | ✓ | ✓ |
| [zm20240821](https://www.sec.gov/Archives/edgar/data/1585521/000158552124000178/zm-20240731ex991.htm) | up | ✗ | — | ✗ | ✗ |
| [box20240827](https://www.sec.gov/Archives/edgar/data/1372612/000095017024100997/box-ex99_1.htm) | up | ✗ | — | ✗ | ✗ |
| [okta20240828](https://www.sec.gov/Archives/edgar/data/1660134/000166013424000134/okta-7312024_ex991.htm) | up | ✓ | — | ✓ | ✓ |
| [crm20240828](https://www.sec.gov/Archives/edgar/data/1108524/000110852424000020/crm-q2fy25xexhibit991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [mdb20240829](https://www.sec.gov/Archives/edgar/data/1441816/000144181624000185/mdb-73124xex991xrelease.htm) | up | ✗ | — | ✗ | ✗ |
| [docu20240905](https://www.sec.gov/Archives/edgar/data/1261333/000126133324000118/q225ex-991er.htm) | up | ✗ | — | ✗ | ✗ |
| [asgn20241023](https://www.sec.gov/Archives/edgar/data/890564/000089056424000021/earningsrelease-q324.htm) | skip | ✓ | — | — | — |
| [ddog20241107](https://www.sec.gov/Archives/edgar/data/1561550/000156155024000171/ex-991x20240930x8k.htm) | up | ✓ | — | ✓ | ✓ |
| [zm20241125](https://www.sec.gov/Archives/edgar/data/1585521/000158552124000257/zm-20241031ex991.htm) | up | ✗ | — | ✗ | ✗ |
| [okta20241203](https://www.sec.gov/Archives/edgar/data/1660134/000166013424000165/okta-10312024_ex991.htm) | up | ✓ | — | ✓ | ✓ |
| [crm20241203](https://www.sec.gov/Archives/edgar/data/1108524/000110852424000033/crm-q3fy25xexhibit991.htm) | up | ✓ | — | ✓ | ✓ |
| [box20241203](https://www.sec.gov/Archives/edgar/data/1372612/000095017024132766/box-ex99_1.htm) | skip | ✓ | — | — | — |
| [docu20241205](https://www.sec.gov/Archives/edgar/data/1261333/000126133324000148/q325ex-991er.htm) | up | ✗ | — | ✗ | ✗ |
| [mdb20241209](https://www.sec.gov/Archives/edgar/data/1441816/000144181624000257/mdb-103124xex991xrelease.htm) | up | ✗ | — | ✗ | ✗ |
| [asgn20250205](https://www.sec.gov/Archives/edgar/data/890564/000089056425000006/earningsrelease-q424.htm) | skip | ✓ | — | — | — |
| [ddog20250213](https://www.sec.gov/Archives/edgar/data/1561550/000156155025000017/ex-991x20241231x8k.htm) | snapshot | ✓ | — | — | — |
| [zm20250224](https://www.sec.gov/Archives/edgar/data/1585521/000158552125000027/zm-20250224ex991.htm) | snapshot | ✗ | — | — | — |
| [crm20250226](https://www.sec.gov/Archives/edgar/data/1108524/000110852425000002/crm-q4fy25xexhibit991.htm) | initial | ✓ | — | — | — |
| [okta20250303](https://www.sec.gov/Archives/edgar/data/1660134/000166013425000043/okta-1312025_ex991.htm) | snapshot | ✓ | — | — | — |
| [box20250304](https://www.sec.gov/Archives/edgar/data/1372612/000095017025031977/box-ex99_1.htm) | snapshot | ✓ | — | — | — |
| [mdb20250305](https://www.sec.gov/Archives/edgar/data/1441816/000144181625000046/mdb-13125xex991xrelease.htm) | snapshot | ✗ | — | — | — |
| [docu20250313](https://www.sec.gov/Archives/edgar/data/1261333/000126133325000016/q425ex-991er.htm) | snapshot | ✗ | — | — | — |
| [asgn20250423](https://www.sec.gov/Archives/edgar/data/890564/000089056425000019/earningsrelease-q125.htm) | skip | ✓ | — | — | — |
| [ddog20250506](https://www.sec.gov/Archives/edgar/data/1561550/000156155025000118/ex-991x20250331x8k.htm) | up | ✓ | — | ✓ | ✓ |
| [zm20250521](https://www.sec.gov/Archives/edgar/data/1585521/000158552125000087/zm-20250430ex991.htm) | up | ✗ | — | ✗ | ✗ |
| [box20250527](https://www.sec.gov/Archives/edgar/data/1372612/000095017025077683/box-ex99_1.htm) | up | ✓ | — | ✓ | ✓ |
| [okta20250527](https://www.sec.gov/Archives/edgar/data/1660134/000166013425000091/okta-4302025_ex991.htm) | unchanged | ✓ | — | ✓ | ✓ |
| [crm20250528](https://www.sec.gov/Archives/edgar/data/1108524/000110852425000027/crm-q1fy26xexhibit991.htm) | up | ✓ | — | ✓ | ✓ |
| [mdb20250604](https://www.sec.gov/Archives/edgar/data/1441816/000144181625000116/mdb-43025xex991xrelease.htm) | up | ✗ | — | ✗ | ✗ |
| [docu20250605](https://www.sec.gov/Archives/edgar/data/1261333/000126133325000073/q126ex-991er.htm) | up | ✗ | — | ✗ | ✗ |
| [asgn20250723](https://www.sec.gov/Archives/edgar/data/890564/000089056425000036/earningsrelease-q225.htm) | skip | ✓ | — | — | — |
| [ddog20250807](https://www.sec.gov/Archives/edgar/data/1561550/000156155025000216/ex-991x20250630x8k.htm) | up | ✓ | — | ✓ | ✓ |
| [zm20250821](https://www.sec.gov/Archives/edgar/data/1585521/000158552125000138/zm-20250731ex991.htm) | up | ✗ | — | ✗ | ✗ |
| [okta20250826](https://www.sec.gov/Archives/edgar/data/1660134/000166013425000156/okta-7312025_ex991.htm) | up | ✓ | — | ✓ | ✓ |
| [box20250826](https://www.sec.gov/Archives/edgar/data/1372612/000095017025111447/box-ex99_1.htm) | up | ✓ | — | ✓ | ✓ |
| [mdb20250826](https://www.sec.gov/Archives/edgar/data/1441816/000144181625000176/mdb-73125xex991xrelease.htm) | up | ✗ | — | ✗ | ✗ |
| [crm20250903](https://www.sec.gov/Archives/edgar/data/1108524/000110852425000083/crm-q2fy26xexhibit991.htm) | up | ✓ | — | ✓ | ✓ |
| [docu20250904](https://www.sec.gov/Archives/edgar/data/1261333/000126133325000129/q226ex-991er.htm) | up | ✗ | — | ✗ | ✗ |
| [asgn20251022](https://www.sec.gov/Archives/edgar/data/890564/000089056425000058/earningsrelease-q325.htm) | skip | ✓ | — | — | — |

逐条标注理由见 gold.json，实际提取的原文证据及错误见 results.json。来源、原件路径与摘要校验值见 sources.json。
