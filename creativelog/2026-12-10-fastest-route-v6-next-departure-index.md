# MetroMind 最快路线 V6：换乘缺口审计与下一班车索引

日期：2026-12-10
输入基线：`data/baselines/2026-12-10-v0/`
输入融合：`data/staging/fastest_route/2026-12-10-v0/`
输入 V5 质量结果：`data/staging/fastest_route/2026-12-10-v5/`
新输出：`data/staging/fastest_route/2026-12-10-v6/`

## 一、V5 用户实际验收

用户在 Windows 环境执行：
- `pytest -q tests/test_fastest_route_quality.py`：9 passed（0.13s）。
- V5 质量分析生成成功。
- 派生时刻表：28 条线、2,138 个解析组、108 个派生组、395,415 个发车事件；其中 378,688 显式、16,727 继承；0 错误。
- 显式时刻表：2,032 组、378,688 发车事件；0 filter issues、0 schedule errors。
- 换乘：226/226 候选匹配；179 个唯一拓扑方向对有候选，58 个拓扑方向对无候选；214 条候选有正时间、12 条候选无正时间；23 个条件替代对，0 同条件时间冲突。
- XML ut/dt 方向性残差仍不够证明字段语义。
- `productionPromotionAllowed=false`。

## 二、V5 输出复核发现

1. 派生时刻表 108 组全部解析、无报告错误；但这只证明 JSON5 引用可展开，不证明继承后的服务交路、实际列车运行路径、时刻表新鲜度及再分发许可已全部独立核实。
2. 换乘拓扑 237 条有向边中 58 条没有社区候选时间；另外 12 条候选记录的 walk time 为 null/0。V5 中 `topologyPairsWithoutPositiveTime=0` 的含义是这些 12 条对应的拓扑 pair 还有其他正时间候选，并非这 12 条记录本身可用。
3. 公开运营组织已证明换乘通道可能随日期/时段改变方向可用性。例如 2026-04-22 北京市政府公开报道慈寿寺、首经贸、珠市口、蓟门桥四站实行工作日高峰单向、其他时段双向的差异化换乘。因此时间模型必须区分 `walk_time_seconds` 与 `availability_conditions`，不能把单向通道仅当作一个固定步行时间。

## 三、V6 代码修改

### 换乘审计增强（`match_transfer_candidates`）

- 对 58 条无候选有向拓扑边输出可读线路名、站名、稳定 node ID。
- 单独输出 12 条候选记录缺少正向步行时间的记录，保留方向、日期组、applyTime、距离、台阶和 candidate ID。
- summary 增加 `candidateRecordsWithoutPositiveTime`。
- 区分“拓扑无候选”“候选无正时间”“存在其他正时间候选”的三种状态。
- 新增测试验证零时间候选和完全缺失拓扑边分别统计。

### 下一班车 SQLite 索引

新增 `build_departure_index()`，从 V5 派生解析的 JSONL 构建 staging SQLite：
- `departure_events` 表保留 line/station/direction/date_group/departure minute/time。
- 保留 route names、route mapping status、schedule/filter status、explicit/inherited 状态。
- 保留 source repository、commit、license、inherited_from 和 derivation_chain。
- 建立复合索引 `(line_id, station, direction, date_group, departure_minute)`，支持在某个站点/方向/服务日类型按出发分钟查询下一班候选。
- metadata 记录事件数、组数、route mapping 状态分布、派生状态分布、SQLite 文件大小和 SHA-256。
- `quality_summary.json` 增加 `nextDepartureIndex`。

新增测试会用 06:05 查询验证返回 06:10 下一班车，并检查来源和继承状态没有丢失。

## 四、边界

SQLite 索引只提供“给定站点、方向、服务日和时刻，查找下一班候选”的能力；它还没有解决：
- 候选列车跨站的 trip identity / pattern continuity。
- 下一站到达/发车时刻和区间运行时间的严格关联。
- 站台到站时刻与列车发车时刻之间的停站时间。
- 线路方向、短线、跳停、贯通交路在每个站点的可达性。
- 时变换乘通道是否可用。
因此不能把该索引当成完整的最快路线算法，也不能直接用于生产路线权重。

## 五、V6 验收命令

```powershell
python -X utf8 -m pytest -q tests/test_fastest_route_quality.py
python -X utf8 -m tools.data_pipeline.fastest_route_quality
Get-Content data/staging/fastest_route/2026-12-10-v6/quality_summary.json -Encoding UTF8
```

输出目录已升级到 V6；目标存在时拒绝覆盖。V0–V5 均保留，正式数据、Flutter、Dart 路由包和 APK 不修改。

## 六、外部运营证据

北京市政府 2026-04-22 公开报道：慈寿寺、首经贸、珠市口、蓟门桥在工作日特定高峰时段采用单向换乘，其余时段双向通行。该证据用于证明换乘边需要时段可用性模型；本次未把报道中的运营规则写入正式换乘数据，仍需核对适用方向、具体通道和持续有效日期。
来源：https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202604/t20260422_4602650.html
