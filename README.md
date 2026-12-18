# MetroMind 北京地铁智能导航

## 从 GitHub 检出后

仓库包含移动端、Dart 包、数据编译工具、契约、回归用例和界面预览源码。根据 [项目规则](AGENTS.md)，未核验的运营数据、原始采集资料、研究库、内测安装包及包含候选数据的预览产物仅保留在本机。开发样例可直接运行 `python tools/data_pipeline/build_db.py` 验证。CI 在无研究资料的检出中仅执行不依赖这些资料的检查。

运行完整内测版时，请从本人已获准使用的本地快照恢复 `apps/mobile/assets/` 下的 `beijing_route_candidate.json`、`official_operator_map.json` 和 `network_timetable.json`。也可在具备原始资料和冻结基线的工作区按[数据说明](data/normalized/README.md)和[时刻表说明](creativelog/2026-12-17-v11-network-timetable.md)复建。历史回归测试还需 `corridor_v10.json`。[移动端说明](apps/mobile/README.md)列出了构建命令。设计预览的离线数据组件可通过 `node design/preview/build.mjs` 重新生成。

MetroMind 是面向北京地铁的离线优先导航原型。当前实现基于方案设计的 V1.1 基线，先建设可追溯的数据包、确定性本地寻路和跨语言契约，再接入 Flutter 移动端。

## 当前状态

2026-12-17 更新。可在[线网图](apps/mobile/README.md)点击站点查看途经线路、方向和候选首末发车范围。选齐不同起终点后自动弹出路线卡片，默认按时间比较并高亮最快候选方案，可在卡片内切换到少换乘。[全网时刻表试算](creativelog/2026-12-17-v11-network-timetable.md)覆盖 28 条线路。结果基于候选发车链和换乘估值，未核实实际到站时间与真实车次身份。内测包仅用于本地验证。

当前已经实现的基础能力：

- Python 数据流水线：线路/站点/区间/换乘引用、区间方向和权重、区间/换乘 ID 唯一性、换乘类型及布尔属性校验；SQLite 编译、Manifest 与 SHA-256 生成；完整发布包先在同级 staging 目录构建和校验，再通过目录切换发布，构建失败时保留上一份数据库与清单。
- 跨语言契约：网络、路线请求、路线结果 JSON Schema 与开发阶段黄金路线用例。
- `metro_domain`：站点、线路、区间、换乘、票价规则、路线请求/结果等纯 Dart 领域模型及 Repository/RoutePlanner 接口。
- `metro_routing`：站点-线路分离的有向图、最快路线、最少换乘、无障碍边过滤、时间拆分和票价计算。
- `metro_data`：SQLite 网络数据读取、Manifest/SHA-256 校验，以及按目录原子切换和失败恢复的数据包安装器。
- Dart 单元测试：共享黄金用例及贯通运营、单向区间、虚拟换乘、计费连续性、无障碍过滤、SQLite 映射、数据包完整性和安装失败保护测试。
- JSON5 候选适配：解析固定 GitHub 快照的 28 个线路 JSON5 文件，保留站序、站间距、时刻表、贯通语义和来源 blob SHA。
- 官方候选对账：按显式线路映射输出官方站点候选与 GitHub 线路候选的 matched、officialOnly、githubOnly 和未决警告。
- [Flutter 内测版](apps/mobile/README.md)支持全网站点搜索、离线路线查询、乘车步骤和线网高亮。

正式导航所需的候车、步行、票价与无障碍数据仍在核验。移动端签名更新、跨平台发布和 iOS 真机验证仍待完成。

`network.json` 中的数值来自设计文档的 `dev_sample`，只用于开发验证，不代表北京地铁当前运营数据，也不构成数据授权。未知的区间无障碍属性按不可验证处理，不会默认宣称可无障碍通行。

## 数据源建设

- 数据源审计：`data/sources/audit_2026-12-06.md`
- 来源登记：`data/sources/sources.yaml`
- 许可台账：`data/sources/licenses.yaml`
- 字段映射方案：`data/sources/field_mapping.md`
- GitHub 固定快照初审：`data/sources/github_snapshot_review.md`
- 官方站点数据对账：`data/sources/official_station_reconciliation_2026-12-06.md`
- 原始数据归档规则：`data/raw/README.md`
- 标准化候选数据规则：`data/normalized/README.md`
- JSON5 线路候选：`data/normalized/github_json5_line_candidates.json`
- 官方/GitHub 候选对账：`data/normalized/official_github_reconciliation.json`
- 北京全网本地 SQLite 数据集：`data/normalized/beijing_rail_dataset.sqlite`
- 线路名录及官方统计口径：`data/beijing/operating_lines.json`

本地全网数据集覆盖北京城市轨道交通 28 条乘客线路和 30 个统计区段。已归档北京地铁官方线网 XML、京港地铁站间距资料和市交通委站点导出文件。交路、时刻表、换乘和票价候选来自 Beijing-Subway-Tools 固定提交 `629ce448f5b749e6d7e318af3cb57ec705a4402e`。数据结构与复建命令见 [候选数据说明](data/normalized/README.md)。全网运营资料仍需持续核验，本地数据集的再发布许可待核实。

在原始数据下载、字段映射、许可审查和拓扑交叉验证完成前，不覆盖 `data/beijing/network.json`；该文件仍为开发样例。

## 本地验证

在项目根目录运行 Python 检查：

```powershell
python tools/data_pipeline/build_db.py
python tools/data_pipeline/json5_adapter.py
python tools/data_pipeline/candidate_reconciliation.py
python -m pytest -q
```

分别在三个 Dart 包目录运行单元测试：

```powershell
cd packages/metro_domain
dart pub get
dart test

cd ../metro_routing
dart pub get
dart test

cd ../metro_data
dart pub get
dart test
```

当前验证使用 Dart SDK 3.14.2。若本机没有 `dart` 命令，可将官方 Windows SDK 解压到 `.tools/dart-sdk/`，然后把 `.tools/dart-sdk/bin` 加入当前会话的 PATH；`.tools/` 仅作为本地工具缓存，不属于产品发布包。

生成的 SQLite 与 manifest 位于 `data/releases/`。测试命令应在安装 Python、Dart SDK 的开发环境执行；未实际运行的检查不会标记为通过。

## 目录

```text
contracts/              Python、Dart 共用的 Schema 与黄金用例
data/                   Data-as-Code 数据、来源台账和发布产物
tools/data_pipeline/    数据校验与 SQLite 编译
packages/               纯 Dart 领域、寻路和数据访问包
apps/mobile/            Flutter 内测客户端、线网图及离线试算界面
docs/adr/               架构决策记录
tests/                  Python 验证测试
```

## 参考项目

参考项目只用于数据结构、跨平台 UI 和公共交通应用边界设计，接入任何外部数据前仍需单独核验许可证、来源和当前有效性。

- [Beijing-Subway-Tools](https://github.com/Mick235711/Beijing-Subway-Tools)
- [beijing-subway-map](https://github.com/next-beijing-prism/beijing-subway-map)
- [trufi-core](https://github.com/trufi-association/trufi-core)
