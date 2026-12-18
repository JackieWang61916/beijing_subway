# MetroMind 最快路线数据质量分析第二阶段

日期：2026-12-10
项目：`E:\\Github\\beijing_subway`
输入基线：`data/baselines/2026-12-10-v0/`
输入融合层：`data/staging/fastest_route/2026-12-10-v0/`
目标输出：`data/staging/fastest_route/2026-12-10-v1/`

## 一、本阶段目标

1. 将 XML `ut/dt` 与运营商 planner 观测按线路及查询方向拆分统计，不再只看全局 MAE。
2. 将换乘候选逐条匹配到有向物理线路站点对，识别无时间、无候选、重复和冲突。
3. 按上游 JSON5 规范解码时刻表压缩 delta，检查过滤规则和派生引用。
4. 所有结果仅写入新的 v1 staging，不覆盖 v0 baseline、v0 fusion、正式数据或 APK。

## 二、本轮新增代码

### `tools/data_pipeline/fastest_route_quality.py`

- XML 方向残差：按线路代码和 planner query case 的 forward/reverse 分组，分别统计 ut/dt 的样本数、signed mean、MAE、median absolute error、P90 和误差阈值计数。输出“较低残差候选”但不将其当成字段语义证明。
- 换乘拓扑匹配：用 SQLite 线路名、候选站名与 route graph 的有向 transfer edge 做精确匹配；区分没有候选记录和有候选但没有正向耗时；保留方向、时段条件、距离、台阶和许可标记；单独提取九龙山。
- 时刻表 delta 解码：实现上游 grammar `int | [repeat_count, nested_delta_array]`；支持 `first_train + delta` 与显式 `trains`；将增量累加为发车分钟和 HH:MM。
- 过滤规则：按 `trains` 或 `first_train/skip_trains/until/count` 识别 route assignment；校验 train route 名称及时刻；当 count 与 until 同时出现时仍验证 until 格式。
- 派生时刻表：保留 `derive_from` 引用并计数，但不在本阶段把尚未递归解析的派生项伪装成明确发车事件。
- 输出逐发车 JSONL，并保留 repository、commit、license provenance。
- 默认只读取 V0 baseline 和 V0 staging，先校验 baseline manifest、SQLite、XML 和 observations manifest 的 SHA-256，再写入新的 V1 staging；目标已存在即拒绝覆盖。

### `tests/test_fastest_route_quality.py`

覆盖：
- 嵌套 delta 的重复展开。
- schedule 发车时间累加和 route filter 分配。
- `count + until` 时的 until 格式校验。
- 发车事件 JSONL、来源信息及派生项标记。
- XML forward/reverse 统计分组。
- 九龙山有向换乘候选到拓扑边的匹配。

### 文档

- 更新 `data/normalized/README.md`，增加第二阶段执行说明。

## 三、执行命令

项目根目录 PowerShell：

```powershell
python -X utf8 -m tools.data_pipeline.fastest_route_quality
python -X utf8 -m pytest -q tests/test_fastest_route_quality.py
```

预期生成：
- `data/staging/fastest_route/2026-12-10-v1/xml_directional_analysis.json`
- `data/staging/fastest_route/2026-12-10-v1/transfer_topology_match.json`
- `data/staging/fastest_route/2026-12-10-v1/timetable_decode_report.json`
- `data/staging/fastest_route/2026-12-10-v1/timetable_departures.jsonl`
- `data/staging/fastest_route/2026-12-10-v1/quality_summary.json`

## 四、验收边界

- XML ut/dt 的低残差关联只能提供方向候选，不能证明字段语义；正式采用仍需结合运营商方向定义和独立时刻样本。
- 换乘站名/线路匹配只证明拓扑端点一致，不证明实际站内步行路径、适用时段、方向通道和再分发权利。
- 时刻表解码当前仅输出显式 schedule block；`derive_from` 先登记为 unresolved，不生成虚假的发车事件。
- schedule filter route assignment 依据上游 JSON5 规范执行，但短线、越行、跳停服务是否覆盖目标站仍需后续按 train_routes 与站序逐车校验。
- 该阶段输出仍为研究候选，不可发布为正式最快路线权重。

## 五、当前执行状态

## 第二阶段实际验收（用户 Windows Python 环境）

- 修复 Delta 根级重复表达式后，`pytest -q tests/test_fastest_route_quality.py`：5 passed（0.07s）。
- `python -m tools.data_pipeline.fastest_route_quality` 成功生成 V1 staging。
- XML 对照：ut 975 样本、MAE 56.34s、median AE 41s、P90 AE 103s；dt 954 样本、MAE 55.91s、median AE 40s、P90 AE 103.4s。正向按线路平均 MAE ut 80.39s / dt 90.98s；反向 ut 87.88s / dt 75.23s。方向关联有线索但不能证明字段语义。
- 换乘：226 候选中 224 匹配、2 未匹配；177 个唯一拓扑方向对有候选，60 个拓扑方向对无候选。32 个重复方向对中 23 个具有不同时间值；后续发现其中可能包含时段条件替代，不应全部算作冲突。九龙山 7→14 为 120s、14→7 为 30s（社区候选、许可待审）。
- 时刻表：28 条线、2,032 个显式时刻表组、377,471 个发车事件；25 个过滤问题、36 个 schedule errors；派生引用 4 项尚未展开。V1 报告体积超过 MCP 单次读取上限，下一版已计划加入摘要错误分类。
- `productionPromotionAllowed=false`，未发布正式权重。

## 第三阶段 V2 代码改进（待用户执行）

- `match_transfer_candidates` 新增仅针对精确线路尾缀的别名规范化，修复候选 224（木樨地 1/16 号线）和 226（大钟寺 12/13 号线）因站名带括号线路名而无法匹配的问题；原始站名保留，另输出 normalized 名称。
- 重复换乘记录现在按 from/to direction、dateGroup、applyTime 形成条件组；不同条件组时间差记为 conditional alternatives；仅同一条件组内存在不同时间值才计为冲突。这样不会把复兴门 1→2 的普通 3.5 分钟与工作日特定时段 1 分钟错误合并。
- 发车事件增加 scheduleStatus / filterStatus，避免有坏 block 或过滤异常的时刻表被下游误当作完全干净事件。
- 报告摘要新增 filterIssueReasonCounts、scheduleErrorReasonCounts 和前 30 条 errorSamples，便于在 MCP 文件读取限制下审查。
- 默认输出升级为新目录 `data/staging/fastest_route/2026-12-10-v2/`，V0、V1 均不覆盖。
- 新增 V2 测试，覆盖线路尾缀别名和时段条件替代/冲突分类。
- V2 已由用户执行：6 项测试全部通过；226/226 换乘候选匹配，58 个有向拓扑换乘对没有候选时间，23 个重复对被识别为条件替代，0 个同条件时间冲突；时刻表仍报告 36 个 delta 解析错误和 25 个 filter 时间不匹配。
- 对照上游 specification.md 第 140–152 行后发现 delta 根数组歧义：例如 `[9, [2, [10, ...]]]` 是一个 single_spec 加 multi_spec 的序列，不是 root repeat。旧代码把所有两元素根数组都误判为 repeat，导致大量合法 schedule blocks 被标为无效。
- 已在 V3 修复根数组消歧：当第二项自身是有效 multi_spec 时，将根数组按 delta_array 顺序解析；否则保留上游示例中的 root-level repeat shorthand。新增回归用例 `[9, [2, [10, 10, 9]]]`。
- V3 用户验收：6 passed（0.08s）；37.8 万条发车事件，scheduleErrors=0；仍有 17 条 filter_train_time_not_in_schedule，全部为 L7/L13 的 `00:xx` 精确过滤时间。
- 对照原始 line7.json5 / line13.json5 发现，服务时刻轴允许 24–47 点表示次日（specification.md 第 136 行），但个别精确 trains filter 使用 `00:xx` 表示同一服务日的午夜附近列车。V4 仅在没有 exact match 且同一 minute-of-day 在该时刻表中唯一时，才将 `00:xx` 关联到 `24:xx`；多个候选会报歧义，不会猜测，并输出审计记录。
- V4 已写入：`_filter_times` 支持可审计的午夜别名；新增唯一别名与多候选歧义两类回归测试；默认输出升级至 `data/staging/fastest_route/2026-12-10-v4/`，不覆盖 V0–V3。
- V4 尚未在用户环境运行。`derive_from` 仍未物化，需下一轮按上游 specification.md 的站点/方向/日期组继承、offset、exclude 和来源链规则实现，不能将当前显式时刻表误称为完整全站覆盖。

