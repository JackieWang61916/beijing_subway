<h1 align="center">MetroMind · 北京地铁离线导航</h1>

<p align="center">
  在地铁图上点两站，比较哪条路线更快、哪条路线换乘更少。
</p>

<p align="center">
  <a href="https://github.com/JackieWang61916/beijing_subway/actions/workflows/ci.yml"><img alt="Python 与 Dart 持续集成" src="https://github.com/JackieWang61916/beijing_subway/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  &nbsp; <a href="#android-内测版">App 截图</a>
  &nbsp;·&nbsp; <a href="#八屏交互原型">设计总览</a>
  &nbsp;·&nbsp; <a href="#本地运行">本地运行</a>
  &nbsp;·&nbsp; <a href="#项目结构">项目结构</a>
</p>

## Android 内测版

| 按时间比较 | 少换乘 | 出行设置 |
| :---: | :---: | :---: |
| [![六道口到车公庄的地图高亮与三条候选路线](docs/screenshots/android-auto.png)](docs/screenshots/android-auto.png) | [![切换到少换乘后，地图高亮经清河站和西直门的路线](docs/screenshots/android-fewest.png)](docs/screenshots/android-fewest.png) | [![选择到达起点站台的时间、出行日期和换乘预留](docs/screenshots/android-settings.png)](docs/screenshots/android-settings.png) |

以上为 Flutter 应用在 Android 模拟器上的运行截图，点击可查看原图。内测数据覆盖 **28 条线路**，可从 **439 个站点组** 中选择起终点。搜索、地图和路线计算都在本机完成。

### 从六道口到车公庄，怎么选？

截图中的乘客在工作日 07:45 到达六道口站台。选好终点后，路线卡片自动弹出，地图同步高亮当前方案。

- **赶时间**时，按时间比较会优先显示表列时刻最早的方案。图中经蓟门桥、北太平庄和积水潭，换乘 3 次，试算约 27 分钟，包含候车和换乘步行估值。
- **想少换一次车**时，在同一张卡片切换到「少换乘」。图中经清河站和西直门，换乘 2 次。这里的 31 分钟只计算乘车时间，不能直接与前面的 27 分钟比较。

| 操作 | 可以看到什么 |
| --- | --- |
| 点站名或站点圆点 | 查看途经线路、方向、下一停靠站及表列首末班范围，也可以直接设为起点或终点。 |
| 上拉或下拉路线卡片 | 上拉查看分段乘车、候车和步行详情，点站数展开中途站。下拉保留方案栏，腾出空间看地图。 |
| 切换方案 | 比较最多三条候选路线。用时和换乘次数相同时，优先显示不同的换乘站。 |
| 点卡片右上角的时间 | 调整到达起点站台的时间、日期组和每次换乘预留。应用设置后自动重新计算。 |

> **出行提示**　时间比较使用站点表列发车分钟和候选班次链，无法保证实际到站时间或一定能赶上换乘。缺少步行资料的方案会标注“含假设”，默认每次按 5 分钟试算，可修改。短交路、节假日及临时运营变动请以运营方公告为准。

## 八屏交互原型

下图用北京南站到国贸的行程展示选站、路线比较、换乘详情和末班车后无可接续班次等场景。它是界面设计稿，当前 Android 版的实际样式见[上方截图](#android-内测版)。

[![MetroMind 八屏交互原型，包含线网图、搜索选站、按时间比较、乘车详情、车站首末班、出行设置、少换乘和无可接续班次](design/preview/MetroMind.png)](design/preview/MetroMind.png)

<p align="center">
  <a href="design/preview/MetroMind.png">查看高清原图 · 3600 × 4062</a>
  &nbsp;·&nbsp; <a href="design/">浏览设计源码</a>
</p>

## 本地运行

**公开仓库提供源码、数据契约和开发样例。** 完整北京线网、原始采集资料、研究数据库、内测 APK 和含候选数据的预览组件未随仓库发布。仅克隆仓库即可验证样例流水线，运行完整 App 还需要本地数据。

### 验证开发样例

使用 Python 3.11 或更高版本，在新检出的项目根目录运行以下命令。建议使用独立的 Python 虚拟环境。

```bash
python -m pip install pytest "json5>=0.9,<1"
python tools/data_pipeline/build_db.py
python -m pytest -q tests/test_data_pipeline.py
```

编译器读取 [dev_sample](data/beijing/network.json)，在 `data/releases/` 生成 `beijing.sqlite` 和含 SHA-256 的 `manifest.json`。样例中的时刻、站点关系和票价仅用于测试。更多不依赖本地资料的检查见 [CI 配置](.github/workflows/ci.yml)。

<details>
<summary><strong>运行 Flutter 内测版</strong></summary>

从有权使用的本地快照恢复以下三个文件。也可以按[候选数据说明](data/normalized/README.md)和[全网时刻表记录](creativelog/2026-12-17-v11-network-timetable.md)复建。

| 文件 | 用途 |
| --- | --- |
| `apps/mobile/assets/beijing_route_candidate.json` | 站点、线路、有向区间与换乘关系 |
| `apps/mobile/assets/official_operator_map.json` | 线网示意图、线路颜色与站点坐标 |
| `apps/mobile/assets/network_timetable.json` | 日期组、停站模式、候选发车链与换乘估值 |

在 Android 设备或模拟器就绪后运行以下命令。项目已在 Flutter 3.50.2、Dart 3.14.2 环境验证，iOS 尚未完成真机验证。

```bash
cd apps/mobile
flutter pub get
flutter analyze --no-pub
flutter test --no-pub
flutter run --no-pub
```

[移动端说明](apps/mobile/README.md)包含内测包构建方式。历史回归测试另需 `apps/mobile/assets/corridor_v10.json`，当前 App 不加载该文件。

</details>

<details>
<summary><strong>复建设计预览</strong></summary>

准备好上述三份本地资产、Node.js 和 Dart SDK 后，在项目根目录执行以下命令。Windows 环境若只提供 `dart.bat`，请将 `METROMIND_DART` 指向 SDK 中的 `dart.exe`。构建脚本通过 Dart 复用移动端的路线引擎，生成供设计工作台使用的本地组件。

```bash
node design/preview/build.mjs
node design/preview/check.mjs
```

</details>

## 项目结构

| 模块 | 职责 |
| --- | --- |
| [Flutter 客户端](apps/mobile/lib/) | 站点搜索、地图绘制、路线卡片与出行设置 |
| [领域模型](packages/metro_domain/) · [寻路引擎](packages/metro_routing/) | 定义路线请求与结果，处理有向路网、快慢车、短交路及跨午夜时刻 |
| [数据访问](packages/metro_data/) · [数据流水线](tools/data_pipeline/) | SQLite 读写、数据校验、清单生成与安装失败回滚 |
| [数据契约](contracts/schemas/) · [回归用例](contracts/golden_tests/) | 统一 Python 和 Dart 的数据格式，验证代表性路线 |

当前 App 使用内置 JSON。SQLite 编译和数据包回滚已单独实现，尚未接入全网在线更新。设计取舍见[本地优先架构决策](docs/adr/0001-v1-1-local-first-data-as-code.md)。

### 数据与验证

全网内测使用北京地铁、京港地铁和北京市交通委员会的公开资料，以及 [Beijing-Subway-Tools 固定快照](https://github.com/Mick235711/Beijing-Subway-Tools/tree/629ce448f5b749e6d7e318af3cb57ec705a4402e)。第三方数据的再发布许可仍待核验。参见[来源登记](data/sources/sources.yaml)、[许可台账](data/sources/licenses.yaml)和[字段映射](data/sources/field_mapping.md)。

[全网可达性检查](creativelog/2026-12-17-v11-network-timetable.md)在四种运行图下分别以 07:45 为起点，覆盖 769,128 个有向站点组与日期组组合。这项检查验证了指定条件下的连通性，不能证明任意时刻的实际换乘可行性。实时到站、全网票价与无障碍通行仍待核验。

更多资料见[开发记录](creativelog/)、[站点与地图交互](creativelog/2026-12-17-v12-station-map.md)和[项目协作规则](AGENTS.md)。界面与交通应用参考项目包括 [beijing-subway-map](https://github.com/next-beijing-prism/beijing-subway-map) 和 [Trufi Core](https://github.com/trufi-association/trufi-core)。
