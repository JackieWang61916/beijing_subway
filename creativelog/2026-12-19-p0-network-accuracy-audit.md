# P0 全网时刻、换乘方向和首末班审计

2026-12-19。范围是当前北京全网离线时刻包、候选路网和 V9 连接审计。没有把未核验的外部数据直接覆盖到产品数据。

## 当前产物检查

- 28 条线路、335 组交路与日期组合、19,375 条候选链、393,918 个时刻事件。
- 所有候选链的站点时刻严格递增，班次序在同一模式内不倒退。
- 首事件 ID 没有重复，环线推定连接的首事件 ID 也没有重复。
- 217 条可用于拓扑查询的换乘边中，157 条使用候选资料的正向时间，56 条使用有来源编号的反向估算，4 条没有可采用的正向时间。
- 4 条未知换乘保持 `unknown_assumption`，没有写入虚构秒数。它们是房山线/燕房线双向连接，以及亦庄线/亦庄 T1 线双向出站连接。App 只在试算时使用用户可调的默认 5 分钟。
- V9 重放复查通过。395,415 条索引事件、2,910 条候选链、81,321 条连接，起点和终点重复分配均为 0。真实物理车次仍为 0，正式寻路资格仍为 false。

## 直接修复

`tools/data_pipeline/network_timetable.py` 和 `apps/mobile/assets/network_timetable.json` 现在额外记录：

- 每个时刻模式的 `lineId`，避免只通过节点 ID 猜线路。
- 每条被暂扣链的 `lineId`、方向、日期组、原因和站点计数。
- 每条换乘的 `status`，区分 `source_estimate`、`reverse_estimate` 和 `unknown_assumption`。

当前暂扣明细是 4 条站点计数不相等和 18 条相邻站分钟不递增。计数不相等主要是短交路、始发或回库交路的站点范围不同，不能通过补记录修正。相邻站相同分钟没有秒级证据，继续保留为暂扣，不能把分钟差当作真实到发秒数。

### 2026-12-19 原图复核结果

- 8号线 18 条记录中，16 条在固定 GitHub 提交的 2026-10 原始图片中能看到两站同一分钟。图片仍没有秒级信息，结论为 `withheld_confirmed_minute_no_seconds`，没有改写时间。
- 2 条与该外部归档月份的分钟表存在差异，结论为 `withheld_archive_month_mismatch`。它们是双休日 20:12 金鱼胡同→王府井，以及工作日 14:01 木樨园→海户屯。不同归档月份不能直接覆盖当前时刻包。
- 1号线八通线 4 条短交路尚未获得逐车或逐图的足够交路证据，继续保持 `pending_manual_review`。

复核记录已经写入 `data/sources/network_timetable_review_queue.jsonl` 和对应 Markdown 表格。当前队列的结论数量是 16 条原图确认同分钟但缺秒、2 条跨月份冲突、4 条待核。

## GitHub 候选资料复核

本轮检查了 [MuNingWang/beijing-subway-timetables](https://github.com/MuNingWang/beijing-subway-timetables)。该仓库保存 2026-10 北京地铁官方时刻表原图、OCR 分钟表和首末班记录，可作为 P0 复核来源。

当前不直接合并它的数值，原因如下：

- 仓库没有可识别的许可证声明。
- 首末班记录中有 94 条缺失或格式异常。
- 1,440 条时刻表 OCR 记录中有 1,438 条带不确定行，报告明确要求人工对原图复核。
- 首末班记录没有统一的服务日期组，不能直接覆盖本地工作日/双休日运行图。
- 该仓库声明其为公开资料整理，与运营方没有隶属关系。

因此，本轮把它登记为候选复核源，没有把机器 OCR 结果写入正式候选链。后续应优先选取能逐图人工核验、带原图 SHA-256 和明确许可记录的记录，再更新相应线路。

## 验证命令

```powershell
python -X utf8 tools/data_pipeline/network_timetable_audit.py --output $env:TEMP/network_timetable_audit.json
python -X utf8 -m tools.data_pipeline.network_timetable_review_queue --jsonl data/sources/network_timetable_review_queue.jsonl --markdown data/sources/network_timetable_review_queue.md
python -X utf8 -m pytest -q
cd packages/metro_routing
dart analyze
dart test
```

`network_timetable_audit.py` 是当前全网审计入口，输出每条线路、方向、日期组的候选首末发车范围、链数量和暂扣状态，并检查事件 ID 复用与周一至周日的有向站点覆盖。全网审计结果为 `structurally_valid_withheld_evidence`。全网时刻表契约由 `contracts/schemas/network_timetable.schema.json` 校验。候选包仍是研究数据，不是生产时刻表或真实车次证明。
