# Normalized candidate data

此目录存放由 data/raw/ 来源文件转换出的候选标准化数据，不是正式发布数据。

## 北京全网本地数据集

`beijing_rail_dataset.sqlite` 按 28 条乘客线路、30 个统计区段组织北京城市轨道交通。线路名录和统计口径见 `data/beijing/operating_lines.json`。运营商示意图提供站序、站点编码和绘图点，站间距来自京港地铁逐线路表，公告单独记录乘客运营状态。回环和跨线班次保留各自来源的原始表达。

| 表或视图 | 内容 |
|---|---|
| `lines`、`line_sections` | 线路、统计区段、示意图线点和来源 |
| `line_stations` | 线路站位、原站码、示意坐标和乘客运营状态 |
| `station_distances`、`station_distance_links` | 官方站间距原表，后者按线路内唯一站名连接站位，未对应的端点为空 |
| `distance_disagreements` | 同线路同向区间存在多个里程值的记录 |
| `service_candidates` | 固定 GitHub 快照中的交路、日期组和时刻表 |
| `transfer_candidates`、`fare_rule_candidates` | 含方向、时段等原始条件的换乘候选和票价分组 |
| `source_documents`、`dataset_metadata` | 输入文件哈希、来源、运营状态依据及许可审核状态 |

使用已归档的当前资料离线重建：

```powershell
python -X utf8 -m tools.data_pipeline.source_manifest
python -X utf8 -m tools.data_pipeline.operator_map
python -X utf8 -m tools.data_pipeline.operator_distances --html-dir data/raw/mtr_station_distances --retrieved-on 2026-12-08
python -X utf8 -m tools.data_pipeline.line_coverage
python -X utf8 -m tools.data_pipeline.beijing_dataset
python -X utf8 -m pytest -q
```

示例查询按地图顺序查看 18 号线的线路站位：

```sql
SELECT sequence_index, station_name, external_code, passenger_status
FROM line_stations
WHERE line_id = 'L18'
ORDER BY sequence_index;
```

里程冲突和名称差异留在库内供核对。例如，1 号线及八通线资料对四惠至四惠东给出不同里程，西郊线两处来源分别使用「国家植物园」和「植物园」。候选时刻、换乘和票价待逐项核验。移动端发布库仍使用 `dev_sample`，本地数据集的再发布许可待核实。

## 全网寻路候选包

`beijing_route_candidate.json` 可在本机按站位查询。28 条线路包含 1,039 条有向轨道边和 237 条有向换乘候选边。用于拓扑查询的边使 540 个候选上下客站位两两可达。封闭站以及预留站点继续保留在轨道序列中，查询只允许从候选上下客站位出发或到达。

[区间与换乘核验表](../sources/beijing_route_reconciliation_2026-12-08.md)解释西郊线站名映射、14 号线预留点、昌平线补充区间及四惠双向里程差异。蓟门桥 → 西土城和四惠东 → 四惠的官方里程留空。

候选包使用北京地铁查询器的 84 条原始全网响应，保留 1,031 条有向计划用时观测。经过多个不停车站位的观测仍以原整段累计秒差记录。方向、时段受限的换乘条件保留在证据中，单靠受限候选的换乘边暂不参与拓扑查询。查询器用时仅用于核对乘车部分，候车、步行、票价及来源再发布许可仍待核验。

```powershell
python -X utf8 -m tools.data_pipeline.beijing_route_candidate build
python -X utf8 -m tools.data_pipeline.beijing_route_candidate query --from-line L17 --from-station 永安里 --to-line L17 --to-station 潘家园西
```

查询优先减少换乘，其次减少乘车站数。`operatorPlannedRideSec` 是所选路线的运营商查询器乘车用时观测之和。无法完整匹配观测时返回空值。

当前候选产物：
- official_station_candidates.json：北京市交通委官方站点 CSV 的 555 条线路-站点记录，保留原始站点编码和行序；物理站点 ID 未推断。
- official_station_serialization_check.json：CSV/RDF 记录集合对账；数字站点编码去除前导零后相同。
- github_line_station_candidates.json：固定 GitHub 快照中 28 个线路 JSON5 文件的 540 条线路站点实例及站间距候选；不包含推测运行时间。
- github_json5_line_candidates.json：JSON5 适配器生成的 28 个线路候选，保留 `sourceData.train_routes`、`date_groups`、`timetable`、`loop` 等语义和 Git blob SHA。
- official_github_reconciliation.json：按显式线路映射生成的官方站点与 GitHub JSON5 候选对账报告。

本地命令环境恢复后，可使用以下命令重新生成官方站点候选和 CSV/RDF/XLSX 格式对账：

```powershell
python tools/data_pipeline/official_station_import.py --xlsx "data/raw/beijing_open_data/北京市交通委员会-轨道站点信息（出行）.xlsx" "data/raw/beijing_open_data/市交通委-轨道站点信息（出行）.xlsx"
```

GitHub 线路候选目前由固定 commit 的 JSON5 文件静态提取并保留原始 blob SHA；完整 train_routes、timetable、transfer 和 fare 语义仍在 raw 快照内。

重新生成 JSON5 候选和对账报告：

```powershell
python tools/data_pipeline/json5_adapter.py
python tools/data_pipeline/candidate_reconciliation.py
```

对账只比较线路候选中的站点名称和顺序记录。`physicalStationId` 保持为空，重名、官方未映射类别和名称差异进入 `unresolvedWarnings`，不会写入正式网络或生成换乘边。

每个标准化产物必须附带：
- 对应 raw artifact 的 SHA-256
- 转换脚本版本 / Git commit
- 字段映射规则
- 站点/线路匹配报告
- 冲突及缺失字段报告
- 许可状态
- 生成时间

禁止：
- 未经复核直接覆盖 data/beijing/network.json
- 将站名相同视为同一物理站点（需结合线路、官方编码和站点位置）
- 将线路站序当成双向运营方向证明
- 将地图坐标直接写入 schematicX/schematicY
- 将未知无障碍属性默认设为 true

## 最快路线数据融合原型（隔离 staging）

新增 `tools/data_pipeline/fastest_route_fusion.py`，不修改 `data/raw/`、`data/normalized/` 或 `data/beijing/`：

```powershell
# 先冻结当前数据基线；目标目录已存在时会拒绝覆盖
python -X utf8 -m tools.data_pipeline.fastest_route_fusion snapshot

# 在独立 staging 目录生成乘车时间、候车候选、方向性换乘候选及 XML 对照报告
python -X utf8 -m tools.data_pipeline.fastest_route_fusion fuse

# 单元测试
python -X utf8 -m pytest -q tests/test_fastest_route_fusion.py
```

基线默认写入 `data/baselines/2026-12-10-v0/`，包含 raw、normalized、sources、data/beijing、data/releases 和完整 contracts 的字节副本及 SHA-256 清单。融合产物默认写入 `data/staging/fastest_route/2026-12-10-v0/`，包括 `route_graph.json`、`waiting_time_candidates.json`、`transfer_time_candidates.json`、`xml_time_comparison.json` 和 `fusion_summary.json`。

注意：候车时刻表和换乘步行数据目前只作为保留原始条件的候选，不自动提升为可信运营权重；XML `ut/dt` 仅做方向性对照。融合产物禁止直接发布到 `data/beijing/` 或 `data/releases/`。基线和 staging 均采用“目标已存在即失败”的策略，避免覆盖历史版本。

## 第二阶段：时间字段与时刻表质量分析

在 v0 基线和融合 staging 已生成后运行：

```powershell
python -X utf8 -m tools.data_pipeline.fastest_route_quality
python -X utf8 -m pytest -q tests/test_fastest_route_quality.py
```

默认只读取 `data/baselines/2026-12-10-v0/` 与 `data/staging/fastest_route/2026-12-10-v0/`，输出到新的 `data/staging/fastest_route/2026-12-10-v6/`；目标存在时拒绝覆盖。输出包括 `xml_directional_analysis.json`（按查询方向和线路统计 ut/dt 残差）、`transfer_topology_match.json`（换乘候选与有向拓扑匹配、缺失和冲突）、`timetable_decode_report.json`（delta 展开、派生项、过滤规则问题）以及 `timetable_departures.jsonl`（仅显式时刻表的发车事件）。V1–V4 的显式时刻表解码报告保留派生引用并标记 unresolved；V5 另行生成递归解析后的候选发车事件，不覆盖显式原始解码文件，也不自动升级为正式权威时刻表。V2 还会剥离与线路名完全一致的站名尾缀（例如 `木樨地(1号线)` 仅用于节点匹配，原始站名仍保留），并按方向/日期/时段条件拆分重复换乘记录，将不同条件下的时间视为候选替代方案而非直接判定冲突；只有相同条件组内时间值不同才计为冲突。逐班事件增加 `scheduleStatus` 和 `filterStatus`，质量摘要附带过滤原因计数与错误样例。V4 在 `trains` 精确时刻过滤未命中时，允许将唯一的 `00:xx` 匹配到同一服务日时间轴上的 `24:xx`，同时保留原过滤时刻、实际匹配时刻和 `unique_next_day_clock_alias` 审计记录；若存在多个同分时刻候选则报歧义，不会猜测。V5 新增 `resolved_timetable_departures.jsonl` 与 `derived_timetable_resolution.json`，按上游规范解析 station/direction/date-group 三层 `derive_from`，支持跨站/跨方向/日期组继承、分钟 offset、route exclude、来源链、循环/缺失引用及目的方向 route-name 兼容性检查；V5 的派生事件仍只在 staging 中作为研究候选。V6 新增 `timetable_index.sqlite`：按 line/station/direction/date_group/departure_minute 建立 SQLite 复合索引，保留 route mapping、派生状态和 source commit 等 provenance，可用 `departure_minute >= 当前分钟 ORDER BY departure_minute LIMIT 1` 查询下一班候选；该索引不等于列车跨站 trip matching，也不代表完整最早到达算法。换乘报告额外输出带线路名/站名的 58 条缺候选有向边，以及 12 条无正向耗时候选记录，防止将“有拓扑边”误认为“有可用步行时间”。

## 第三阶段：列车连接时间对齐审计（V8）

在 V0 基线和 V6 下一班车索引已生成后运行：

```powershell
python -X utf8 -m pytest -q tests/test_trip_connection_audit.py
python -X utf8 -m tools.data_pipeline.trip_connection_audit
```

默认输出到 `data/staging/fastest_route/2026-12-11-v8/`，目标已存在时拒绝覆盖。该审计将运营商相邻站点计划耗时与同线路、同方向、同日期组、同列车交路标签的下一站发车时刻做候选对齐，报告时间残差分布。方向映射来自固定 JSON5 `train_routes.reversed` 标记，属于映射候选；时间残差可能包含站停、分钟取整、不同列车或缺班。报告不生成物理 tripId，不生成可投喂 Dart 引擎的 `ScheduledRideConnection`，不允许生产晋级。
