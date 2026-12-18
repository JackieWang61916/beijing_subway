# MetroMind 最快路线数据源专项调研

日期：2026-12-10
项目：`E:\\Github\\beijing_subway`
目标：评估是否能够通过北京地铁官方数据、GitHub 开源数据集和既有本地归档，补齐真正最快路线所需的区间运行时间、候车时间和换乘步行时间。

## 一、结论

**可以补齐大部分数据，但需要分层接入并保留来源等级；不能把所有公开可见或 GitHub 数据一律标记为官方。**

当前本地项目已经有一项非常有价值的数据资产：2026-12-08 从北京地铁运营商线网图查询器采集的 84 条响应、1,031 条不同方向的计划用时观测。它们是相邻乘客站之间的运营商计划累计秒差，不能解释为纯区间运行时间或实际列车发到时刻，但可作为乘客乘车区间耗时的重要权威校验/权重来源。

另有：
- 北京地铁官方线路图 XML，版本 20260630，包含站点级 `ut/dt/us/ds` 字段；字段方向语义和异常值仍需与运营商查询器逐边对照，不可盲目将 `ut` 复制成双向时间。
- GitHub 社区时刻表数据，含工作日/周末、站点、方向、首班和发车间隔/列车时刻，可用于时段候车估算；其精度、人工修订和数据许可需要明确标注。
- 官方换乘 XML 可提供部分方向性换乘步行时间；社区 metadata 可补充更多换乘方向，但需核验来源与适用性。

## 二、区间乘车时间

### 1. 本地已归档的运营商查询器观测（优先级最高）

位置：`data/raw/bjsubway_route_observations/full/`

本地 README 记录：
- 采集日期：2026-12-08。
- 84 条原始响应。
- 1,031 条不同方向的计划用时观测。
- 原始响应 URL、获取时间、预期线路/站序、SHA-256 均保存在 `source.json`。
- 2、10、13 号线按连续区间分段，回放时验证线路代码和完整站序。
- `plannerDeltaSec` 是查询器逐站累计秒数之差；数据保留 `stopping` 标记。

边界：
- 这些秒差不是纯区间运行时间、站停时间或实际列车到发时刻。
- 若查询器省略不停车的中间站，时间适用于返回的两个乘客站之间。
- 来源再利用许可在本项目中仍标记为待核实；可用于本地分析和对照，正式分发 APK 前需完成许可审查。

推荐用法：将其命名为 `operator_planned_ride_seconds` 或 `passenger_stop_to_stop_elapsed_seconds`，作为“运营商规划乘车耗时”权重；不要命名为纯 `run_time`。优先覆盖同方向的相邻可上下客站，保留采集时间和原始响应哈希。

### 2. 北京地铁官方线网 XML

本地文件：`data/raw/bjsubway_map/beijing.xml`
来源记录：`data/raw/bjsubway_map/source.json`
- 官方地图 URL：`https://map.bjsubway.com/subwaymap/beijing.xml?v=20260630`
- 采集时间：2026-12-08。
- 源文件 last-modified：2026-06-24。
- 版本：20260630。
- 再利用许可：`publicly_viewable_reuse_permission_pending_review`。

XML 站点记录包含 `ut`、`dt`、`us`、`ds` 等字段。GitHub 项目 OpenMetro 的北京适配器将 `@_ut` 作为官方来源的区间时间字段使用，并对明显违反物理速度上限的值降级后再用查询器补齐。但它将 `direction` 标记为 both，未完整利用 `dt`；本项目不应直接照搬这一简化映射。应以本地 1,031 条方向性查询器观测验证字段方向语义，识别异常、零值和方向差异后再采用。

已知异常案例：OpenMetro 的适配器说明官方 XML 对大兴机场线部分长区间发布了物理上不合理的时间（约 12km / 110s），其实现会进行速度上限校验。这证明官方字段也需要数据质量检查，不能因为来源官方就无条件采纳。

### 3. OpenMetro 的公开北京规范化数据（用于交叉核对，不直接复制）

仓库：`Naptie/openmetro`
- `data/cn-beijing/segments.json`：515 条区间记录。
- 乘车时间来源分布：487 条 `source`、27 条 `planner`、1 条 `estimated`。
- `data/QUALITY.md` 更新时间：2026-10-24。
- 其适配器从官方 `beijing.xml @ut` 获取源时间，再用官方 route planner 查询填补缺失/降级项。

注意：该项目质量报告将 515 条区间标为 100% complete，但应仍保留 source/derived/estimated 的逐条等级。本项目应读取原始字段而不是只采用“complete”总标签。

## 三、候车时间 / 发车间隔

### 1. 站点级列车时刻表：beijing-subway-schedule

仓库：`BoyInTheSun/beijing-subway-schedule`
数据文件：`train_schedule_all/schedule.json`（约 10.28MB），并提供工作日、周末拆分文件。
README 说明：
- 数据来自北京地铁运营有限公司及北京京港地铁有限公司官网公布的各站到站时刻表。
- 将官方时刻表图片 OCR 后人工纠错，转换为列车逐站时刻。
- 记录列车在各站的时刻，区分工作日和双休日。
- 作者明确提示 OCR 和人工修订仍可能有错误。
- 许可证：CC BY-SA 4.0。

用途：可构建按日期类型、方向、站点和时段查询的下一班车索引；对于指定出发时刻，候车时间可由“到站后可乘坐的下一班车时刻 - 乘客到达站台时刻”计算。列车时刻精度为分钟；若输入记录为到站时刻而非关门发车时刻，需要增加站停时间修正或明确作为估算。

限制：需要逐线路核对服务交路、越行、短线折返、跳停和特殊节假日时刻。不能只用一个全日平均间隔代替下一班车查询。

### 2. Beijing-Subway-Tools 的站点时段间隔数据

本地快照：
`data/raw/github/Beijing-Subway-Tools/629ce448f5b749e6d7e318af3cb57ec705a4402e/data/beijing/`

示例：
- 7号线数据截止 2026-05-24，包含工作日/双休日、站点、方向、`first_train`、`delta` 间隔数组和特殊车次 filters。
- 14号线数据截止 2026-10-13，同样包含方向和时段间隔。
- metadata.json5 包含方向性换乘分钟数、步行距离和台阶数。

许可证说明：仓库代码采用 MIT；README 称数据基于公开来源和北京地铁及其他官方网站，但 MIT 软件许可证不能自动证明所有上游数据均可无条件再分发。本项目当前数据源登记仍将相关数据许可标记为需核验。

用途：可以把 `delta` 解码为站点发车序列，支持“到达站台时刻 → 下一班可乘列车”的时变候车计算。必须保留日期类型、方向、服务交路、短线/越行 filters 和来源更新时间。

### 3. East Asian Metro Dataset 的线路频率表（全日基线/交叉验证）

仓库：`hanyuchengatdelft/east-asian-metro-dataset`
文件：`data/route_frequency_sources.csv`、`data/route_information.csv`
- 数据与文档采用 CC BY 4.0，但上游来源的署名要求仍须继承。
- Beijing 有 28 条 route records（含同一线路拆分/方向记录），23 条以运营商站点时刻表逐小时统计发车次数，4 条从同线 trunk 继承，1 条使用运营方公布的分段间隔。
- 数据 read_on 为 2026-08-23，线路源数据日期截至 2026-07-17（个别旧数据更早）。
- 7号线：平均 headway 7.0 分钟，公布 peak 3.0 分钟、offpeak 10.0 分钟。
- 14号线：平均 headway 6.2 分钟，公布 peak 3.0 分钟、offpeak 8.6 分钟。
- 该数据集的北京运行时间使用 Amap 首末班列车沿线时间推进、分钟精度；并非每一段都来自逐车时刻。频率来源比纯估算好，但对 2号线、10号线等存在 trunk 继承，不宜作为精确的站点级下一班车表。

用途：作为缺少详细列车时刻表时的平均候车时间基线、线路 headway 合理性校验和回退模型。随机到站假设下可用 headway/2 作为平均等待时间；必须标记为平均值，不应冒充按具体出发时刻计算的下一班车时间。

## 四、换乘步行时间

### 1. 官方 interchange.xml

OpenMetro 北京适配器会抓取：
`https://map.bjsubway.com/subwaymap/interchange.xml`
解析方向性换乘时间字段 `<ex fl tl s t/>`，将 `t` 写入 `walk_time_seconds`；并校验两条线路确实在对应物理站点停靠，避免过期图例误关联。

OpenMetro 公开规范化数据有 256 条方向性换乘时间：
- 114 条来自 `bjsubway-interchange-xml`。
- 142 条来自 `baidu-transit`。

重要质量提醒：其 QUALITY.md 把 256 条都标为 official，但我们直接统计 transfers.json 的 source_id 后发现 142 条实际来自百度 Transit，不是北京地铁运营商官方 XML。本项目不能照搬“256 条全部官方”的概括，必须按每条 source_id 分层。

本地当前尚未归档 interchange.xml；建议在完成再利用许可确认后，下载原始 XML、记录 SHA-256、last-modified 和采集时间，再生成方向性换乘边。

### 2. Beijing-Subway-Tools metadata.json5

本地快照解析到：
- 89 个换乘站有记录。
- 152 条方向性换乘记录。
- 每条可包含分钟、步行距离、台阶数。
- 记录具有明显方向差异，不能简单把 A→B 反向复制成 B→A。

例：九龙山 7号线→14号线为 2.0 分钟、约 70m、113 级台阶；14号线→7号线为 0.5 分钟、约 30m、42 级台阶。该例说明换乘时间应建成有向边。

用途：作为官方 interchange.xml 缺失边的候选补充和人工核验清单。当前来源再利用许可仍待审查，且每条记录的实际适用站内通道/站台位置需要核对；不要将 152 条都标为官方精确时间。

### 3. 百度 Transit / 其他地图服务

OpenMetro 使用 142 条百度 Transit 换乘时间补齐其余覆盖。此类数据适合用作对照或补缺线索，但涉及第三方服务条款、来源授权和商业再分发限制；在未完成许可审查前，不应直接打包进 APK 作为可再分发数据。

## 五、官方开放数据平台检索结果

北京市公共数据开放平台的“轨道延时信息”是延时运营记录，不是常态列车发车间隔或站间运行时间；页面显示数据范围为 2022–2024、更新频率 6月，不能用于构建常态最快路线的候车模型。

“乘客引导基础信息”是乘客引导/枢纽等基础资料，也不是站点时刻表或发车频率。

北京轨道交通服务规范要求运营单位通过广播、电子显示屏等向乘客提供列车到达及间隔时间信息，但这不等同于公开、可批量下载的 GTFS/API。

## 六、建议的融合策略

### 目标数据结构

每条有向乘车边：
- `from_stop_id`, `to_stop_id`, `line_id`, `direction_id`, `service_pattern_id`
- `ride_elapsed_seconds`
- `time_source`（operator_planner / official_map_xml / operator_timetable_derived / community_estimate）
- `time_precision`、`collected_at`、`valid_from`、`valid_to`
- `stopping`、`skip_stop`、`confidence`

每个站点/线路/方向/服务日类型：
- 逐车 `departure_events` 或时段 `headway_bands`
- `service_calendar`（weekday/weekend/holiday）
- `service_pattern_id`（short-turn/through/skip-stop）
- `wait_source`、`confidence`

每条有向换乘边：
- `from_line_id`, `to_line_id`, `walk_time_seconds`
- `distance_m`, `stairs_count`, `accessibility`
- `source_id`, `source_precision`, `verified_at`

### 路线算法

采用 time-dependent Dijkstra / earliest-arrival：
1. 从物理起点的全部可上下客线路站位作为多源状态。
2. 由当前到达时刻查询该站点/方向下一班可乘列车，加入真实等待时间。
3. 乘车边使用同一服务交路的相邻停站时刻差。
4. 到达换乘站后，加入方向性步行时间，再查询下一班列车。
5. 对物理终点的所有线路站位求最早到达时间。
6. 路线结果拆分显示乘车、候车、换乘步行三项，并显示数据置信度。

若用户不选择出发时刻，默认使用设备当前时间；若仅有 headway 平均值，则用 headway/2 作为随机到站期望等待，并明确标注“平均估算”。不要把缺失值置零。

### 数据优先级建议

1. 经许可可用的运营商逐车时刻表 / 站点方向时刻表。
2. 运营商路线查询器 1,031 条方向性乘客站间计划耗时（许可确认后作为权威计划耗时）。
3. 官方 XML 的区间/换乘字段（逐字段质量校验）。
4. 官方运营方公开发车间隔公告。
5. CC BY-SA 4.0 社区时刻表（完成署名和 ShareAlike 方案后）。
6. CC BY 4.0 East Asian Metro Dataset 的平均 headway（继承上游署名）。
7. 其他第三方地图估算，仅内部校验或在授权后使用。

## 七、许可与分发注意事项

- 本地官方地图 XML 和运营商 route planner observations 的 source.json 均标记为 publicly viewable but reuse permission pending review；公开可访问不自动等于可商业再分发。
- `beijing-subway-schedule` 的时刻表数据为 CC BY-SA 4.0；若将其纳入 APK/数据发布包，需要署名、标明修改并评估 ShareAlike 对派生时刻表数据的影响。
- `east-asian-metro-dataset` 为 CC BY 4.0，但其文档要求继承具体上游来源的署名要求。
- `Beijing-Subway-Tools` 的 MIT 许可明确覆盖仓库代码；其数据基于公开网站，不应未经单独审查就把 MIT 理解为所有上游运营数据的无条件再分发许可。
- OpenMetro 的质量总表把百度来源换乘时间也标为 official，本项目应采用逐记录 source_id，而不是总表标签。

## 八、调研来源

- Beijing Subway official map and route planner: https://map.bjsubway.com/
- Official Beijing map XML: https://map.bjsubway.com/subwaymap/beijing.xml?v=20260630
- Official interchange XML (referenced by OpenMetro): https://map.bjsubway.com/subwaymap/interchange.xml
- OpenMetro Beijing adapter: https://github.com/Naptie/openmetro/tree/main/packages/adapters/cn-beijing
- OpenMetro Beijing canonical data quality: https://github.com/Naptie/openmetro/blob/main/data/QUALITY.md
- Beijing-Subway-Tools: https://github.com/Mick235711/Beijing-Subway-Tools
- Beijing subway schedule: https://github.com/BoyInTheSun/beijing-subway-schedule
- Beijing subway routemap and schedule license: https://github.com/BoyInTheSun/beijing-subway-routemap
- East Asian Metro Dataset: https://github.com/hanyuchengatdelft/east-asian-metro-dataset
- GTFS frequencies reference: https://gtfs.org/documentation/schedule/reference/#frequenciestxt
- Beijing public data portal, rail delay data: https://data.beijing.gov.cn/zyml/ajg/sjtw/16f17bf3d3dc4844b593d8e77228f0fa.htm
- Beijing public data portal, passenger guidance data: https://data.beijing.gov.cn/zyml/ajg/sjtw/96fb0e66adef41aab7a98797a2e0cd1c.htm
- Beijing rail transit service requirements: https://www.bjsubway.com/support/ccgd/

## 九、实施建议

建议下一阶段先做离线数据融合原型，不立即改线上寻路 UI：
1. 下载并归档官方 `interchange.xml`，登记 SHA-256 和来源元数据。
2. 对 1,031 条 operator planner observation 与当前 candidate graph 的有向乘车边做逐条覆盖率和异常值报告。
3. 对 XML `ut/dt/us/ds` 与 planner deltas 做方向性差异分析，确认字段语义后才写入正式权重。
4. 将 Beijing-Subway-Tools 的工作日/周末逐站 headway/timetable 解码为 next-departure 索引。
5. 以九龙山 7↔14 为样本核对方向性换乘步行时间；把 89 站/152 方向的社区 metadata 与官方 XML 做差异表。
6. 实现 time-dependent Dijkstra 并用真实路线查询器方案作回归基准。
7. 完成许可审查和来源署名后再打包 APK。

本轮仅完成数据调研与报告，不修改寻路算法、正式数据集或 APK。
