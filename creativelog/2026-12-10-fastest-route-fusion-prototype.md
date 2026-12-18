# 最快路线数据融合原型实施记录

日期：2026-12-10
项目：`E:\\Github\\beijing_subway`
范围：在不修改正式数据和移动端的前提下，建立可回滚的基线快照机制与独立融合 staging。

## 一、用户确认的保护要求

融合前必须将当前数据作为初始版本保存，后续可找回。本次按此要求设计：
- 基线目录固定为 `data/baselines/2026-12-10-v0/`。
- 原始数据、标准化候选、来源核验资料、北京本地数据、当前发布库（data/releases）及完整 contracts 进行字节级复制。
- 为快照中每个文件生成 SHA-256 和字节数。
- 再核对快照中的 raw 文件是否与现有 `data/raw/source-manifest.json` 一致。
- 基线目录已存在时直接失败，不允许覆盖。
- 融合只写入 `data/staging/fastest_route/2026-12-10-v0/`，不覆盖 `data/raw/`、`data/normalized/`、`data/beijing/` 或 `data/releases/`。

## 二、本次已写入的代码与文档

1. `tools/data_pipeline/fastest_route_fusion.py`
   - `snapshot`：创建不可变数据基线，记录完整 SHA-256 清单。
   - `fuse`：读取现有 SQLite 候选库、线路/站点核验表、84 条运营商查询器响应及官方 XML。
   - 使用既有 `build_candidate` 和 `attach_planner_observations`，将 1,031 条方向性乘客站间计划耗时匹配到候选有向轨道路径。
   - 从 SQLite `service_candidates` 提取工作日/双休日、方向、班次、短线 filters 等候车候选，保留完整 timetable 和 train route 数据。
   - 从 SQLite `transfer_candidates` 提取方向、时段条件、步行分钟、距离、台阶数，所有社区候选明确标记 `community_candidate_unverified` 和许可待审。
   - 对官方 XML 的 `ut/dt` 与运营商 planner seconds 做逐边对照；不自动推断字段语义或选取权重。
   - 输出独立的 route graph、waiting candidates、transfer candidates、XML comparison 和 fusion summary。
   - summary 明确设置 `productionPromotionAllowed=false` 并列出尚未解除的阻塞项。
2. `tests/test_fastest_route_fusion.py`
   - 测试快照字节复制、哈希清单及防覆盖。
   - 测试工作日/双休日时刻表与 filters 的保留。
   - 测试换乘方向、时段限制和未核实许可标记。
   - 测试 XML `ut/dt` 只做比较、不自动升级为可信权重。
3. `data/normalized/README.md`
   - 添加基线、融合 staging 和测试命令说明。

## 三、执行方式

在项目根目录 PowerShell 中依次运行：

```powershell
python -X utf8 -m tools.data_pipeline.fastest_route_fusion snapshot
python -X utf8 -m tools.data_pipeline.fastest_route_fusion fuse
python -X utf8 -m pytest -q tests/test_fastest_route_fusion.py
```

输出位置：
- 基线：`data/baselines/2026-12-10-v0/`
- staging：`data/staging/fastest_route/2026-12-10-v0/`

若基线创建成功，先检查 `baseline-manifest.json` 的 artifactCount、totalBytes 和 rawSourceManifestSha256。若 raw 文件与既有 source-manifest 不一致，snapshot 会中止，不会创建一个不可信的“初始版本”。

## 四、当前执行状态与限制

用户于 2026-12-10 在本地 PowerShell 实际执行了 snapshot、fuse 和新增测试，结果如下：

- Baseline 成功创建：`data/baselines/2026-12-10-v0/`。
- 基线清单：217 个文件，30,623,671 bytes。
- raw source-manifest SHA-256：`1d970693d9fa62b9ea4ea411edbc5518db50bf508c0fdbf8455af064ec1ec1cf`，与融合 summary 中的 raw manifest 哈希一致。
- Fusion staging 成功创建：`data/staging/fastest_route/2026-12-10-v0/`。
- 拓扑：28 条线路、547 个节点、1,039 条有向轨道边、237 条换乘边；未关联站间距 0、未解析换乘 0；仍有 2 条里程冲突。
- 运营商查询器：84 个原始响应、1,031 个 planner delta；匹配 1,031、未匹配 0、时间冲突 0。
- XML 时间对照：1,026 条可比较、5 条未匹配；ut 有值 975 条、dt 有值 954 条；对 planner 的平均绝对差分别 56.34s / 55.91s。字段方向语义仍未知，禁止据此自动选用。
- 候车候选：28 条线路、540 个有时刻表站点、1,080 个站点-方向组、9,105 个 schedule blocks、11,208 个 filters、56 个 train routes。
- 换乘时间候选：226 条，其中 214 条有时间、12 条无时间；59 条有方向限制、10 条有时段限制；另有 1 条贯通运营候选。
- `pytest -q tests/test_fastest_route_fusion.py`：4 passed（0.11s）。

重要解释：
- 1,031 条 planner 观测全部匹配到候选路径，但它们是乘客站间计划累计耗时差，不等于纯区间运行时间。
- XML 的 ut/dt 两组平均绝对差都约 56 秒，且两个候选数值接近，不能据此判断方向语义；下一步应按线路/方向/站点位置分层查看残差、异常值和样本缺失。
- 226 条换乘时间目前是候选记录，并未全部证明与 237 条拓扑换乘边一一匹配。
- 9,105 个 schedule blocks 和 11,208 个 filters 是原始结构计数，不等于已证明每条线路的每一班车都可准确推算下一班。
- 当前 `productionPromotionAllowed=false` 保持不变。

此前 Git status 命令返回：
`fatal: not a git repository (or any of the parent directories): .git`
因此没有 Git commit 回滚点；回滚基线由字节级快照和 SHA-256 manifest 提供。

未修改：
- `data/raw/`
- `data/normalized/` 中既有候选数据文件
- `data/beijing/`
- `data/releases/`
- Dart 领域、寻路、Flutter UI 和 APK。

## 五、后续验收标准

脚本执行后，必须核验：
- baseline-manifest 与 raw source-manifest 哈希一致。
- 原始 84 条查询响应全部通过 SHA-256 回放校验。
- 1,031 条 planner delta 的匹配、未匹配和冲突数量可解释。
- XML `ut/dt` 方向性比较有独立报告，不自动选取。
- 候车候选保留工作日/周末、方向、短线和越行 filters。
- 换乘候选保留 A→B/B→A 方向差异及 apply_time 条件。
- 所有来源许可状态可追溯。
- 测试通过后，仍需人工审阅数据冲突和许可状态，才允许进入时变最早到达算法的实现阶段。
