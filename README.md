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

**[下载 MetroMind 0.2.0 雾蓝版 APK](https://github.com/JackieWang61916/beijing_subway/releases/download/v0.2.0/MetroMind-0.2.0-universal.apk)**　·　[SHA-256 校验文件](https://github.com/JackieWang61916/beijing_subway/releases/download/v0.2.0/MetroMind-0.2.0-universal.apk.sha256)　·　[版本说明](https://github.com/JackieWang61916/beijing_subway/releases/tag/v0.2.0)

适用于 Android 7.0 及以上，通用包包含 ARM64、ARMv7 和 x86_64。这个内测包沿用旧版的 Android 调试证书签名，仅供测试。安装包自带 **28 条线路、439 个可选站点组** 的离线资料，搜索、地图与路线计算均在本机完成。

| 线网首页 | 按线选站 | 车站首末班 |
| :---: | :---: | :---: |
| [![雾蓝版线网首页及底部选站面板](docs/screenshots/android-home.png)](docs/screenshots/android-home.png) | [![按 1 号线站序浏览并查看换乘线路](docs/screenshots/android-picker.png)](docs/screenshots/android-picker.png) | [![西单站两个方向的首末班时刻](docs/screenshots/android-station.png)](docs/screenshots/android-station.png) |

| 按时间比较 | 少换乘 | 出行设置 |
| :---: | :---: | :---: |
| [![北京南站到国贸的两种时刻方案](docs/screenshots/android-auto.png)](docs/screenshots/android-auto.png) | [![少换乘方案在大望路换乘](docs/screenshots/android-fewest.png)](docs/screenshots/android-fewest.png) | [![调整出发时间与换乘预留并预览结果](docs/screenshots/android-settings.png)](docs/screenshots/android-settings.png) |

以上图片来自 Android 17 模拟器中实际运行的 Flutter 应用。点开可看原图，也可以查看[分段乘车详情](docs/screenshots/android-itinerary.png)。

### 从北京南站到国贸，怎么选？

以周一至周四 07:45 到达北京南站站台、终点选择国贸的 1 号线站点组、换乘不额外预留为例，本地时刻表有两种候选方案。

- **想早到**，经宣武门、建国门换乘两次，试算 29 分钟，表列 08:14 到达。
- **想少换一次车**，经西单换乘一次，试算 31 分钟，表列 08:16 到达。

切换到「少换乘」会直接按静态线网比较换乘次数。图中经大望路换乘一次，经过 10 站，计划乘车约 27 分钟。这个数字不含候车和步行，不能与上面的总时长直接比较。

| 操作 | 可以看到什么 |
| --- | --- |
| 点站名或地图圆点 | 查看线路、下一停靠站和表列首末班，设置起点或终点。 |
| 点选站框 | 搜索站名、线路，或在左栏选择线路、按站序查找。 |
| 拖动面板或切换方案 | 下拉腾出地图空间，上拉浏览最多三条方案。点卡片同步高亮路线。 |
| 点「路线详情」 | 按时间轴查看候车、乘车和步行，点站数展开途经站与通过不停站。 |
| 点右上角的时间 | 预览日期、时间、步行假设或换乘预留变化后的方案，点「应用设置」重新比较。 |
| 点首页书签或站点详情书签 | 在本机保存常用站点，恢复为起点或终点。最近查询会自动保存在“收藏与历史”中。 |
| 打开「数据包管理」 | 查看数据包版本、审计状态，校验内置资产 SHA-256，并查看回滚状态。 |

> **出行提示**　时间比较使用站点表列发车分钟和候选班次链，无法保证实际到站时间或一定能赶上换乘。缺少步行资料的方案会标注“含假设”，默认每次按 5 分钟试算，可修改。短交路、节假日及临时运营变动请以运营方公告为准。

## 八屏交互原型

下图用北京南站到国贸的行程展示选站、路线比较、换乘详情和末班车后无可接续班次等场景。雾蓝版已用原生 Flutter 组件实现，实际运行界面见[上方截图](#android-内测版)。

[![MetroMind 八屏交互原型，包含线网图、搜索选站、按时间比较、乘车详情、车站首末班、出行设置、少换乘和无可接续班次](design/preview/MetroMind.png)](design/preview/MetroMind.png)

<p align="center">
  <a href="design/preview/MetroMind.png">查看高清原图 · 3600 × 4062</a>
  &nbsp;·&nbsp; <a href="design/">浏览设计源码</a>
</p>

## 本地运行

**源码仓库提供代码、数据契约和开发样例。** 完整 APK 在 [GitHub Releases](https://github.com/JackieWang61916/beijing_subway/releases/tag/v0.2.0) 分发。Git 不跟踪全网 JSON、原始采集资料、研究数据库或含完整数据的预览组件。克隆仓库即可验证样例流水线，运行完整 App 需先准备下述本地数据。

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

全网内测使用北京地铁、京港地铁和北京市交通委员会的公开资料，以及 [Beijing-Subway-Tools 固定快照](https://github.com/Mick235711/Beijing-Subway-Tools/tree/629ce448f5b749e6d7e318af3cb57ec705a4402e)。本次内测包随附[数据来源及第三方声明](apps/mobile/assets/credits.txt)，各原始资料的权利归相应权利人。参见[来源登记](data/sources/sources.yaml)、[许可台账](data/sources/licenses.yaml)和[字段映射](data/sources/field_mapping.md)。

[全网可达性检查](creativelog/2026-12-17-v11-network-timetable.md)在四种运行图下分别以 07:45 为起点，覆盖 769,128 个有向站点组与日期组组合。这项检查验证了指定条件下的连通性，不能证明任意时刻的实际换乘可行性。实时到站、全网票价与无障碍通行仍待核验。

更多资料见[开发记录](creativelog/)、[P0 全网时刻与换乘审计](creativelog/2026-12-19-p0-network-accuracy-audit.md)、[站点与地图交互](creativelog/2026-12-17-v12-station-map.md)和[项目协作规则](AGENTS.md)。界面与交通应用参考项目包括 [beijing-subway-map](https://github.com/next-beijing-prism/beijing-subway-map) 和 [Trufi Core](https://github.com/trufi-association/trufi-core)。
