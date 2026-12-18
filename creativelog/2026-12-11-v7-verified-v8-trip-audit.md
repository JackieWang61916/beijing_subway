# MetroMind V7 最终验证与 V8 列车连接时间对齐审计

日期：2026-12-11
项目：`E:\\Github\\beijing_subway`

## 一、V7 最新本机验证

用户在 Windows PowerShell 最新源码状态下执行：

```powershell
F:\\flutter\\bin\\dart.bat analyze
F:\\flutter\\bin\\dart.bat test
```

结果：
- Dart analyze：`No issues found!`
- Dart test：`All tests passed!`，最终计数 `+39`。
- 这是方向性换乘、跨午夜窗口、UTC 输入拒绝和 `routingEligible` 默认拒绝未审查边等后续修改后的最新验证。
- 39 项是实际测试计数；之前曾预计 43 项，现以实际 +39 为准。

## 二、运营商区间时间语义复核

检查 `tools/data_pipeline/operator_route_observations.py`：
- `_matching_stops` 读取查询器返回的每个路径站点累计秒数。
- `parse_route_response` 对相邻返回站点计算 `destination.cumulativeSec - origin.cumulativeSec`。
- `read_archive` 从归档 raw response 重建 observation。
- 因此 1,031 条 planner delta 是查询路径相邻站点之间的计划耗时差候选，而非全部为多站累计段。
- 仍需验证累计秒数的精确运营语义（起点离站/到达、终点到达/发车、停站是否包含），且不含物理列车 trip identity 和具体日期化发车/到达时刻；不能直接生成真实 trip connection。

## 三、V8 新增审计模块

新增 `tools/data_pipeline/trip_connection_audit.py`：
- 只读 V0 baseline SQLite、V0 operator route observation archive 和 V6 `timetable_index.sqlite`。
- 校验 V0 baseline manifest 中 SQLite 与 observation manifest SHA-256。
- 校验 V6 index schema、event count，并与 V6 `quality_summary.json` 中保存的 index SHA-256 对照。
- 通过线路 operator_map_code 对齐观测线路；通过 service_candidates.train_routes.reversed 将 query forward/reverse 映射到 timetable direction（该映射只视为候选证据）。
- 对每条相邻站点 planner run-time observation，在工作日/双休日分别读取起点和终点发车事件。
- 仅对两站具有相同 route name 的候选发车序列做时间对齐：起点发车分钟 + planner run seconds，查找终点不早于该估算时刻的下一班同 route departure。
- 统计 schedule alignment gap（可能含站停、分钟精度、不同列车、缺失服务等），最多保留每段 12 条样例。
- 明确报告 `physicalTripIdentity=not_proven`，不输出 `ScheduledRideConnection`，不设置生产准入。

新增 `tests/test_trip_connection_audit.py`，4 项测试覆盖：
1. 同交路标签的时间对齐残差。
2. 不同交路标签不得匹配。
3. 起点无交路标签的事件计数。
4. 非正区间耗时拒绝。

新增 V8 输出：
- `trip_connection_audit.json`
- `quality_summary.json`
- `README.md`

默认目录：`data/staging/fastest_route/2026-12-11-v8/`，存在即拒绝覆盖。

## 四、范围与限制

- 这一步只是时刻表与相邻区间耗时的候选时间对齐，不等于物理列车身份匹配。
- route name 标签不等于 train trip identity；一个 route pattern 内仍可能有多班列车。
- 终点下一班同交路发车与当前起点列车的到达不一定属于同一列车；残差不可以当作 station dwell 的确定值。
- query forward/reverse 到 timetable direction 依赖 JSON5 `reversed` 标记，必须人工抽样核验线路站序和方向定义。
- 数据来源许可仍 pending review。
- 任何 V8 候选都不能设置 `routingEligible=true` 或进入正式 Flutter 路由。

## 五、用户执行

```powershell
cd E:\\Github\\beijing_subway
python -X utf8 -m pytest -q tests/test_trip_connection_audit.py
python -X utf8 -m tools.data_pipeline.trip_connection_audit
Get-Content data/staging/fastest_route/2026-12-11-v8/quality_summary.json -Encoding UTF8
```

本轮 V8 Python 命令尚未在用户 Windows 环境执行；不能声称审计结果已生成或测试已通过。

## 六、版本保护

- 不修改 V0–V6 数据。
- 不修改 `data/raw/`、正式 `data/beijing/`、`data/releases/`。
- 不修改 Flutter UI、既有 `MetroRoutingEngine`、V7 时变寻路 API。
- V7 继续保持纯 Dart 实验引擎；V8 是独立 Python 审计。
