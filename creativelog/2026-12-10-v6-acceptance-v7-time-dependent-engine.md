# MetroMind V6 验收与 V7 时变寻路引擎原型

日期：2026-12-10
项目：`E:\\Github\\beijing_subway`

## 一、V6 用户实测验收

- `python -X utf8 -m pytest -q tests/test_fastest_route_quality.py`：11 passed（0.20s）。
- V6 分析流水线成功，schema=`metromind.fastest_route_quality.v6`。
- 28 条线路、2,138 个时刻表组、395,415 条发车事件（378,688 显式、16,727 继承），108 个派生组，0 个派生错误。
- SQLite 下一班车索引：395,415 条事件、2,138 个查询组、105,783,296 bytes；SHA-256 `2d27dfec1e2613be317ab6676b9594f2b915769dd751c6566412e26f202ec409`。
- 换乘：226/226 候选匹配；58 条拓扑方向边无候选；12 条候选记录无正向步行时间；214 条有正时间。注意 `topologyPairsWithoutPositiveTime=0` 只表示每个有候选的拓扑 pair 至少有另一条正时间记录，不代表 12 条零/空时间记录本身可用。
- `productionPromotionAllowed=false`，没有发布数据或 APK。

## 二、V7 纯 Dart 实验性时变寻路引擎

按 `AGENTS.md` 的并行边界，只修改 `packages/metro_routing/`，没有修改数据流水线、领域包或 Flutter UI。

新增：
- `lib/src/time_dependent_routing_engine.dart`
- `test/time_dependent_routing_engine_test.dart`
- `README.md`
- `lib/metro_routing.dart` 导出新 API。

模型：
- `ScheduledRideConnection`：一段相邻乘客站位之间的精确列车连接，包含 tripId、线路、方向、出发/到达本地时间、服务日期组和来源。
- `ScheduledTransferEdge`：有向换乘，包含步行时间、源/目标方向约束及可用时间窗。
- `TransferAvailabilityWindow`：支持日期组和跨午夜的本地时间窗。
- `TimeDependentRoute`：分别返回总耗时、候车、乘车、车内停站 dwell、步行和逐步路径。

算法：
- 以（站点线路节点、当前 tripId、方向、换乘后目标方向约束）作为搜索状态。
- 只允许登乘出发时间不早于乘客到达时间的列车连接。
- 同一 tripId 连续乘车不计站台候车，停站 dwell 单独统计。
- 换乘后按下一可用时间窗等待；校验进站方向和出站方向。
- 按服务日期组过滤列车连接；使用已有纯 Dart PriorityQueue。
- 每条 ride/transfer 默认 `routingEligible=false`，构造引擎时拒绝未审查数据；查询只接受城市本地时间，不接受 UTC。

测试新增 10 项（尚未通过本机执行）：
- 最早到达选择，而不是最早出发选择。
- 同一列车跨站连续乘车与 dwell 分离。
- 换乘时间窗等待。
- 换乘源方向和目标方向约束。
- 跨午夜窗口。
- 日期组过滤。
- 无可登乘列车时不可达。
- 未审查 ride/transfer 数据拒绝加载。
- UTC 时间输入拒绝。
- 起终点相同的零耗时路线。

## 三、关键限制（明确禁止误用）

V6 的 395,415 条事件是站点级发车候选，不包含可靠的物理列车 trip identity，也没有完整的相邻站点到达/发车时刻对。复核 `operator_route_observations.py` 后确认：解析器按查询路径中的相邻站点行计算 `destination.cumulativeSec - origin.cumulativeSec`，再将 1,031 条结果匹配到有向拓扑路径。因此这些是相邻站点区间的运营商计划耗时候选（还需核实累计时刻与站停语义），不是整段多站累计时间；但它们仍不含日期化发车/到达时间和物理列车 trip identity，不能单独构造完整时变列车连接。

因此新 Dart 引擎目前只用合成测试数据验证，尚未从 V6 SQLite 自动构造真实北京 ride connections；没有接入 `MetroRoutePlanner`、现有 `MetroRoutingEngine`、SQLite repository、Flutter UI 或 release data。不得声称已能算出沙河到九龙山的真实最快路线。

换乘 `apply_time` 的上游规范允许省略 start/end 并默认首末班车时刻。V7 模型当前要求明确的分钟窗；数据适配器必须先结合已核实的服务日首末班车补齐默认值。58 条缺候选方向边、12 条无正时间候选以及数据许可待审记录不得设置 `routingEligible=true`。

## 四、工具验证状态

- `flutter format` 本地命令成功，输出 `Formatted 4 files (0 changed)`。
- 首次通过本地 MCP 执行 `flutter analyze` / `flutter test` 时，因源码变化触发构建授权检查而失败；不是 Dart 分析器或测试用例的失败结果。
- 用户随后在 Windows 本机执行 `F:\\flutter\\bin\\dart.bat pub get`：成功，依赖已恢复（3 个包有兼容约束内的更新版本提示，不影响当前测试）。
- 用户执行 `F:\\flutter\\bin\\dart.bat analyze`：`No issues found!`。
- 用户执行 `F:\\flutter\\bin\\dart.bat test`：`All tests passed!`，最终测试计数到 +39；覆盖现有 CandidateMetroNetwork 与新增时变寻路测试，包括方向约束、跨午夜窗口、UTC 本地时间保护和未审查边拒绝加载。
- 用户在最新源码状态下再次执行 `F:\\flutter\\bin\\dart.bat analyze`：`No issues found!`；`F:\\flutter\\bin\\dart.bat test`：`All tests passed!`，最终计数 +39。V7 当前代码状态的静态分析和包级测试已通过。
- 尚未构建 APK，也未接入真实北京时刻表数据或 Flutter UI。

## 五、下一步

1. 用户本机更新 MetroMind 构建授权。
2. 运行 `flutter analyze` 和 `flutter test`，修复实际报告的 Dart 编译/测试问题。
3. 另建 Python 数据流水线，把已核实的站序、时刻表、列车交路、站停和区间时间匹配成相邻站点 trip connections；不能从 headway 或累计 planner delta 猜造 trip。
4. 解析换乘 `apply_time` 默认首末班时刻和方向限制，补齐缺失的 58 条有向边，核实 12 条无正时间候选。
5. 通过来源许可、时间语义、路线连续性和黄金路线测试后，才考虑适配到正式 Dart routing API。

## 六、版本保护

- V0–V6 数据版本保留。
- 不修改 `data/raw/`、`data/normalized/` 既有产物、`data/beijing/`、`data/releases/`。
- 不修改 Flutter UI、正式路由引擎旧实现或 APK。
- V7 仅为独立实验性 Dart 引擎，默认拒绝未核实的真实数据。
