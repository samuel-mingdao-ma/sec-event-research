# Filing Desk · 美股 SEC 公告研究

[打开公开研究网页](https://samuel-mingdao-ma.github.io/sec-event-research/) · [浏览公开数据快照](https://samuel-mingdao-ma.github.io/sec-event-research/data/v1/snapshot.json)

A public research desk for US SEC filings and changes in full-year revenue guidance. Explore time-stamped filings, compare reported ranges, and follow each observation to its original SEC document.

网页由 GitHub Pages 托管，无需登录，在桌面和手机浏览器都可访问。网站读取版本化的公开 JSON，后续 App 可复用同一数据接口。数据采集器在发布者的 Mac 运行；有内容变化时发布程序按 15 分钟间隔检查并更新 GitHub，页面展示最近快照的时间。

本项目在本机持续发现 EDGAR 公告，归档原件，抽取有原文依据的同财年美元合并营收区间。当前阶段产物是事件与证据，收益排序和策略回测属于后续阶段。

## 查看和管理

以下命令从项目目录执行，使用安装服务时的 Python 3.12，只依赖标准库。

```sh
python3 service.py status
python3 collector.py status
python3 collector.py latest --limit 5
python3 collector.py guidance --limit 5
```

`service.py install` 安装或更新本用户的 macOS LaunchAgent，退出终端后持续工作，下次登录自动启动。电脑休眠、关机或网络断开时会出现采集空窗。恢复后会用 SEC 日索引补档；补档的发现时间保留实际补档时刻。`python3 service.py stop` 停止服务并取消登录自启，历史数据继续保存在本机。

- SQLite 数据库位于 `~/Library/Application Support/SECEventResearch/data/filings.sqlite3`。在写入中复制数据库时，应使用 SQLite backup 命令或 API，以包含 WAL 中的数据。
- 实际运行的代码副本和日志分别在上述目录的 `runtime/` 和 `logs/`。改动源码后执行 `python3 service.py install`；更换提取规则后，执行 `python3 collector.py reprocess`，旧提取结果保留版本号。
- 采集器使用项目标识声明 User-Agent，单进程共享每 0.55 秒最多一次请求的限速器。可通过环境变量 `SEC_USER_AGENT` 指定自己的机构联系标识后重新运行安装命令。

## 公开网页与数据接口

GitHub Pages 从 `main` 分支的 `docs/` 发布。浏览器与未来的移动客户端均可读取 `data/v1/snapshot.json`。日期时间采用 UTC；JSON 中的 `filings` 是最新公告，`guidance` 是当前采集器产生的候选，`examples` 是经核对的历史示例，`validation` 给出留出样本的检验结果。公开列表最多展示 100 条 8-K、6-K 及其修订。快照注明发布时刻，Mac 休眠时网站继续展示最近一次成功发布的版本。

在克隆的项目目录运行 `python3 -m http.server 8000 --directory docs`，即可在本机预览已发布版本。需要发布自己采集的数据时，先用 `python3 public_snapshot.py` 从本地只读数据库导出快照。已取得自己仓库写入权限的维护者可运行以下命令配置发布服务：

```sh
python3 publish_snapshot.py check --repo OWNER/REPOSITORY
python3 publish_snapshot.py install --repo OWNER/REPOSITORY
python3 publish_snapshot.py status
```

发布服务每 15 分钟检查一次，仅在公开数据有变化时通过 GitHub 更新该 JSON 文件。运行 `python3 publish_snapshot.py stop` 可单独停止更新，已发布网页仍可访问。

## 覆盖范围与时钟

每 60 秒轮询 SEC Latest Filings 的 8-K、6-K、10-K、10-Q 和 20-F 订阅，并识别订阅中对应的 /A 修订。8-K、6-K 的正文和 EX-99 系列附件按 URL 和 SHA-256 归档。提取器读取 HTML 和纯文本；二进制附件只归档。定期报告保存索引原件和文档链接，供后续构建公司关系时使用。每小时对已完成交易日的官方 master index 进行对账。首次运行从最近一次索引开始，以后按已完成日期续接。软件允许网络错误进入重试队列。SEC 返回限流或拒绝时会退避，单份资源的 403 错误会保留原因并延后重试。[SEC 实时订阅](https://www.sec.gov/files/about/secrss.shtml) · [SEC 日索引和访问规范](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

| 表及字段 | 含义 |
|---|---|
| `filings.source_updated_at` | SEC 订阅给出的更新时间，日索引本身没有这个字段。 |
| `filings.accepted_at` | 从索引页读取的 SEC 受理时间，由美东时间转成 UTC。公开发布、被本机看到、完成计算分别有自己的时钟。 |
| `filings.first_seen_at`、`acquisition` | 本机收到含该 accession 的首个发现响应的 UTC 时刻；标明启动拉取、后续轮询或日索引补档。 |
| `documents.received_at`、`sha256`、`raw_gzip` | 本机下载到该版本原件的 UTC 时刻、校验摘要与无损压缩原文。 |
| `documents.parsed_at`、`guidance.ready_at` | 文档完成解析和具体提取结果可用的本机时刻。无符合条件的结果时仍记录解析状态。 |
| `parse_runs` | 已登记的每个文档版本、提取器版本的首次完成时间与提取条数，包含零结果。 |
| `polls`、`targets` | 各轮成功或失败、返回数、新增数，及逐文件工作状态和重试原因。 |

`filings` 按 accession 去重，`filing_issuers` 保留联合申报的发行人，`documents` 保留观察到的原件版本。新 accession 的修订作为新申报记录。已知 accession 在订阅中出现更晚的更新时间，会触发重抓；未在订阅体现的静默替换可能漏过。初次补档或历史下载的本机时钟不能作为当年可以交易的时点。

## 阅读指引结果

可比项为同财年、同口径的全年合并营收美元区间。两个端点均以美元存储，百分比变化按新旧区间的中点计算。每条结果携带证据原文和提取器代码哈希。

- `explicit_in_document` 表示同一份原件明确披露了新、旧区间。
- `versus_last_observed_filing` 使用同一 CIK、同一财年的较早申报，且在当前结果生成时已经解析。输出给出该历史原件链接。若最近的较早申报给出互相冲突的区间，则保留当前观察。公开渠道中间可能另有未收录的更新。
- `range_only` 表示只有当前数值，欠缺足以比较的前值。跳过、漏提和指引持平是三种不同情形。

[冻结版本与留出验证结果](validation/summary.md) · [逐份标注与复现说明](validation/README.md)

```sh
python3 -m unittest discover -s tests
python3 validation/fetch_originals.py
python3 validation/evaluate.py validation/extended_a
python3 validation/evaluate.py validation/extended_b
python3 validation/evaluate.py validation/stream_controls
```
