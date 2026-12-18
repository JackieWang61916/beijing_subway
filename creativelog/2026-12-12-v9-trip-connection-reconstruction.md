# MetroMind V9 沙河到九龙山列车连接验收

2026 年 12 月 12 日，北京时间。Windows 本机，Python 3.13.5，SQLite 3.45.3。

**已验收时刻表候选链的一对一性、跨站连续性和服务日归属。可独立确认的真实运营车次仍为 0。** 未用运营商规划秒差推算到站，也未把候选编号写成 `tripId`。本轮不计算沙河至九龙山总用时或最早到达方案。

[完整报告](../data/staging/fastest_route/2026-12-12-v9/README.md) · [质量摘要](../data/staging/fastest_route/2026-12-12-v9/quality_summary.json) · [逐段案例](../data/staging/fastest_route/2026-12-12-v9/shahe_jiulongshan.json) · [候选库](../data/staging/fastest_route/2026-12-12-v9/trip_connection_candidates.sqlite)

## 沙河早高峰与末班短交路

[V8 复用反例](2026-12-12-v8-local-acceptance.md)中，工作日沙河 07:47 和 07:51 都选中了巩华城 07:54 的事件 6806。本轮按同线路、方向、日期组、完整交路标签集合分组。只有应经站位的记录数相等且时刻无冲突时才按原始班序配对。中间站在同一条链中承接前、后两段，无法接续的车次不向后一班借用事件。

工作日首段 244 条发车记录在 V8 中找到 242 条候选，涉及 195 个不同终点事件，94 个起点共用终点。V9 的 244 个起点对应 244 个不同终点。双休日为 149 对 149。两组各有 5 班在朱辛庄结束，可继续到六道口或西土城的分别为 239 班、144 班。

| 候选链 | 沙河 | 巩华城 | 朱辛庄 | 六道口 | 西土城 |
|---|---|---|---|---|---|
| v9-candidate-8803 | 07:47 · 11172 | 07:49 · 6804 | 07:54 · 10370 | 08:17 · 2388 | 08:22 · 16875 |
| v9-candidate-8804 | 07:51 · 11174 | 07:54 · 6806 | 07:58 · 10372 | 08:22 · 2390 | 08:26 · 16877 |
| v9-candidate-8929 | 23:57 · 11373 | 24:00 · 7005 | 24:05 · 10587 | 已终止 | 已终止 |

表中列出节选站位的服务日时刻和 V6 事件 ID。24:00、24:05 落在次日凌晨，同属前一运营日。10587 没有后继。终点站表列时间不能自动解释成旅客到达时间。

**仍需核对同车身份。** 若放宽同交路的顺序约束，工作日沙河首段有 12 条连接允许与相邻班次交换。下一段也有实例。巩华城 07:47、07:49 对应朱辛庄 07:51、07:54，交换两条连接后时间仍递增。只有时钟先后无法排除另一种连接。

## 三条路径与证据范围

- 冻结拓扑和运营商查询去重后得到三条路径，分别经西土城和双井、六道口和望京、朱辛庄和南锣鼓巷及金台路。共 65 个有向区间，工作日和双休日 130 组均有连接，合并交路检查未发现相邻班次顺序颠倒。
- 对所涉 7 个方向的完整时刻表，共检查 84,826 个事件，保留 2,910 条链、84,231 个事件、81,321 条连接。每个事件至多一个前驱和一个后继，两端重复分配均为 0。放宽次序后有 1,165 条连接可局部交换，其他连接同样未获物理车次证明。
- [待核记录](../data/staging/fastest_route/2026-12-12-v9/withheld_patterns.json)隔离了 8 号线 17 班、595 个事件。工作日木樨园至海户屯 1 班、双休日金鱼胡同至王府井 16 班在相邻站出现同分钟记录。未补秒或重新编号。
- 案例路径外，6 号线黄渠至常营、通州北关至通运门共 9 处先后次序变化，分别涉及待避和快车通过。工作日途经金台路但不停的事件 314958 不可用于换乘。
- 7 个换乘处均不拼接下一班。朱辛庄和南锣鼓巷在冻结拓扑里仅有反向换乘边。全部到站字段、换乘步行秒数和全程时长保持空值，候选库禁止正式寻路。

## 服务日与数据核对

[服务日差异](../data/staging/fastest_route/2026-12-12-v9/service_day_audit.json)重放了 V6 全网 395,415 个事件。根据源时刻块顺序、明确的 24 小时以上时刻和继承链处理午夜，孤立的 00:xx 不统一后移。校正 35 个时刻，其中 2 个由继承传播。重放交路筛选后 1,118 个标签有变化，去重共 1,135 条。1 号线八通线苹果园西行另隔离 4 条不应继承的记录，登记 4 条 V6 未收录的应继承记录，没有编造 ID。

双休日 7 号线群芳至高楼金从 00:08 对 24:10 改为 24:08 对 24:10，另有 24:16 对 24:18。首班与规划秒差的残差由 86,394 秒变为 −6 秒。只在连接完成后对照 V8，80,951 条有观测，带符号残差中位数 −2 秒，绝对残差 P90 为 44 秒。其余 370 条永定门外至北京南站连接保留空观测。所有残差只用于诊断。

| 核对材料 | 实际结果与限制 |
|---|---|
| [北京地铁首末班和查询站序](../data/sources/shahe_jiulongshan_operator_2026-12-12.json) | 昌平线 3 站、7 号线 2 站共 14 个首末班时钟，分别与两组时刻表核对，28/28 一致。昌平线 3 站进城方向的 6 张逐班图本次请求返回 404，未计入核验。 |
| [京港地铁 14 号线原表指纹](../data/sources/shahe_jiulongshan_mtr_2026-12-12.json) | 独立读取望京至九龙山 10 站、两种日期组的 20 张图，识别时分和终点颜色，3,700 条与候选记录一致。按各站全部班次的先后顺序另行核对，工作日 214 组、双休日 156 组的整段时钟与终点一致。图表不含物理车号。 |
| [开源虚拟车次](../data/sources/shahe_jiulongshan_virtual_runs_2026-12-12.json) | 5 组完整站序与钟点指纹一致。[资料说明](https://github.com/BoyInTheSun/beijing-subway-schedule/tree/11aaff22708c2317fa6e07305c30e73ae2d04308)表明其与本地数据共享上游，不能算第二份独立车次证据。 |

官方图表仅作本地核对，保留来源页、原图 URL、采集时间、原图和识别序列的 SHA-256。识别采用人工读样、跨图数字模板和终点色标，先提取后比较。本地流水线只读证据指纹，不依赖在线请求或图像识别库。未取得实际日期的运营商逐班到发记录，第三方再分发许可仍待审查。

## 实现与验证

- [服务日重放](../tools/data_pipeline/service_day.py)、[一对一重建](../tools/data_pipeline/trip_chains.py)、[案例核对](../tools/data_pipeline/connection_case.py)、[审计入口](../tools/data_pipeline/trip_connection_reconstruction.py)和[逐车记录核对](../tools/data_pipeline/dated_trip_audit.py)均使用 Python 标准库。未修改 V0 至 V8、开发样例、发布包及 Flutter 寻路接口。
- [案例黄金用例](../contracts/golden_tests/shahe_jiulongshan_v9.json)固定输入指纹和 5 个反例。[逐车输入契约](../contracts/schemas/dated_stop_times_v9.schema.json)与[审计产物契约](../contracts/schemas/trip_connection_reconstruction_v9.schema.json)通过 Draft 2020-12 校验，另校验了报告、样例和逐班命令输出。向换乘处写入虚构步行秒数或开启正式寻路的负例均被拒绝。
- 逐车入口要求一个来源在每个服务日用一个车次号提交一段连续站序，至少两个发车时刻，实际时间带北京时区。只接受逐站发车分钟严格一致的链，冲突双方均不计数。日期组须由证据提供，不能按自然日自动推断节假日。该工具不认证来源，匹配结果仍需复核。

```text
python -X utf8 -m pytest -q tests/test_service_day.py tests/test_trip_chains.py tests/test_trip_connection_reconstruction.py tests/test_dated_trip_audit.py --tb=short
57 passed in 12.69s

python -X utf8 -m pytest -q
166 passed in 11.54s

packages/metro_routing > dart analyze
No issues found!
packages/metro_routing > dart test -r expanded
+39: All tests passed!
```

在独立目录复算，除生成时间外摘要全部字段相同，其余 5 个文件逐字节一致。再次指向已有目录时按预期拒绝覆盖。另用独立脚本核对 V0 的 217 个文件、V9 的 11 项输入及样例和发布包指纹。从 V6 和服务日差异按 1,464 个站位与交路分组重新排序，逐一核对 84,231 个事件、81,321 条连接和暂扣的 17 班。SQLite 完整性、外键、自身顺序、原始事件和 V8 观测关联均通过。

- 质量摘要 SHA-256 `21bb583f01e4a6b81530c469f88ccd261f4421833e20bc5d31ef40a6b2acc8d2`
- 候选库 SHA-256 `9309370ad65b4c4eded5e78bf267afb196d4a1b09b7d582e95f370aa5d23147b`

## 复查命令

在项目根目录可指定全新目录复算。第二条命令用[虚构线路](../contracts/golden_tests/dated_trips_v9.json)测试读取入口，与北京候选库应有 0 条匹配。后续仅在取得带日期、车次号及逐站到发的真实记录时替换输入文件。

```powershell
python -X utf8 -m tools.data_pipeline.trip_connection_reconstruction --output data/staging/fastest_route/2026-12-12-v9-replay
python -X utf8 -m tools.data_pipeline.dated_trip_audit contracts/golden_tests/dated_trips_v9.json
```

下一步优先核实巩华城至朱辛庄的相邻班次和短交路终止记录，再核对换乘方向与服务日期。暂不将候选时刻转成正式边权。
