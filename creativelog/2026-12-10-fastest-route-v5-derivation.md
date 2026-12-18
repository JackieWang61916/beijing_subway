# MetroMind 最快路线数据 V5：派生时刻表解析与午夜过滤修正

日期：2026-12-10
输入基线：`data/baselines/2026-12-10-v0/`
输入融合：`data/staging/fastest_route/2026-12-10-v0/`
新输出：`data/staging/fastest_route/2026-12-10-v5/`

## 一、用户 V4 实际验收反馈

- V4 命令生成质量报告成功：378,688 条显式发车事件，17 条午夜过滤问题归零，scheduleErrors=0。
- V4 pytest：5 passed、1 failed。失败是合成歧义测试：schedule 同时包含 00:00 和 24:00 时，过滤输入 00:00 仍命中了精确 00:00。
- 根因：过滤逻辑的精确匹配优先于全服务日 minute-of-day 歧义判断，导致隐藏第二个候选。
- 修复后逻辑：对 00:xx 输入先检查 00:xx/24:xx 同分候选；多个候选报 `filter_train_time_ambiguous`。对明确写出的 24:xx–47:xx 输入，优先按完整服务日分钟精确匹配，不与 00:xx 混淆。
- 新增回归：00:00 与 24:00 同时存在时拒绝歧义；24:00 明确输入仍匹配 24:00；唯一 24:00 可作为 00:00 的次日别名。

## 二、V5 派生时刻表解析

新增 `resolve_derived_timetable_candidates()`，并接入 `build_quality_analysis()`，从 V0 baseline SQLite 只读读取 timetable/service_candidates，输出：
- `resolved_timetable_departures.jsonl`
- `derived_timetable_resolution.json`
- `quality_summary.json` 新增 `derivedTimetableResolution`，分别统计 explicitDepartureEvents 与 inheritedDepartureEvents

解析覆盖上游 specification.md 的三层继承：
- station-level：从同线路另一站继承相同方向和日期组。
- direction-level：从同站或指定 station 的另一方向继承相同日期组。
- date-group-level：从相同站点/方向的另一日期组继承。
- 支持 offset（正负分钟）、exclude（按已识别 route name 排除）。
- 支持 source later、递归链和 cycle 检查。
- 支持上层继承后本地 schedule 追加；本地 filters 只作用于本地追加车次，继承车次保留源 route assignments。
- 继承事件保留 source repository/commit/license、inheritedFrom 和 derivationChain，并改写目标 station/direction/dateGroup。
- 检查 offset 后时间是否在 00:00–47:59 范围内。
- 检查继承 route names 是否存在于目标方向；默认全程车仅在方向下恰有一个空配置 route 时推断，否则标记 unresolved。
- 对 source missing、cycle、conflicting derive levels、offset/exclude invalid、duplicate inherited/local departure、route mapping issues 输出报告。
- 对上层已继承的 key 若再声明低层 derive_from，按规范报 conflicting_derive_levels；destination-only direction/date keys 可独立新增或声明自己的 derive_from。

## 三、新增测试

`tests/test_fastest_route_quality.py` 新增：
- direction-level derive：跨站继承、offset、exclude、保留 local schedule、默认全程 route assignment。
- date-group derive：继承 offset + local schedule 合并，循环引用被检测。
- station-level derive：继承源站现有方向；目标站新方向不在源站存在时独立开始。
- 午夜过滤：00:00/24:00 歧义拒绝，明确 24:00 精确命中。

当前预期测试数量：9 项。**尚未在用户环境执行。**

## 四、版本与保护

- `DEFAULT_OUTPUT` 升级到 `data/staging/fastest_route/2026-12-10-v5/`。
- `FUSION_SCHEMA` 升级到 `metromind.fastest_route_quality.v5`。
- V0 baseline、V0 fusion、V1、V2、V3、V4 均不覆盖。
- 正式数据、Flutter UI、寻路逻辑和 APK 不修改。
- `productionPromotionAllowed=false` 保持。

## 五、执行命令

```powershell
python -X utf8 -m pytest -q tests/test_fastest_route_quality.py
python -X utf8 -m tools.data_pipeline.fastest_route_quality
Get-Content data/staging/fastest_route/2026-12-10-v5/quality_summary.json -Encoding UTF8
```

运行后重点核验：
1. V5 的 `derivedTimetableResolution`：resolvedGroups、derivedGroups、departureEvents、errorReasonCounts。
2. `derived_timetable_resolution.json` 的 errors，特别是 cycle、missing source、conflicting levels、default route unresolved、route mismatch。
3. `resolved_timetable_departures.jsonl` 中 station/direction/dateGroup、routeNames、derivationChain 是否合理。
4. 显式时刻表事件与解析后的派生事件数量差异。
5. 任何 unresolved route mapping 都不得进入 earliest-arrival routing。
