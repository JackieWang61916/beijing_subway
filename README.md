<h1 align="center">MetroMind · 北京地铁离线导航</h1>

<p align="center">
  在地铁图上点两站，比较哪条路线更快、哪条路线换乘更少。
</p>

<p align="center">
  <a href="https://github.com/JackieWang61916/beijing_subway/actions/workflows/ci.yml"><img alt="Python 与 Dart 持续集成" src="https://github.com/JackieWang61916/beijing_subway/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  &nbsp; <a href="#android-内测版">App 截图</a>
  &nbsp;·&nbsp; <a href="#十二屏交互原型">设计总览</a>
  &nbsp;·&nbsp; <a href="#本地运行">本地运行</a>
  &nbsp;·&nbsp; <a href="#项目结构">项目结构</a>
</p>

## 首末班与换乘核对 · 2027-01-02

**为什么车站有首班，路线却没有？** 复兴门西行公布首班为 05:08，工作日可试算的首个完整交路从 05:36 开始。到苹果园最晚 23:34，23:55 的车只到古城。现在可以在「首末对照」中直接看这两类时间。

| 09 逐站发车 | 10 首末对照 | 11 末班接续 | 12 换乘对比 |
| :---: | :---: | :---: | :---: |
| [![逐站发车](docs/screenshots/boundary-departures.png)](docs/screenshots/boundary-departures.png) | [![首末对照](docs/screenshots/boundary-first-last.png)](docs/screenshots/boundary-first-last.png) | [![末班接续](docs/screenshots/boundary-cutoffs.png)](docs/screenshots/boundary-cutoffs.png) | [![换乘对比](docs/screenshots/boundary-walk.png)](docs/screenshots/boundary-walk.png) |

这四屏来自 ScreenBench 工作台，对应 **两个本地网页入口**，与下方 Flutter 应用分开。两个网页均可切换全部四种视图。

- **142 项边界**中，65 项站图与公布一致但缺完整交路证据，37 项站图和公布相冲突，40 项只有官方汇总。
- **24 组交路**继续暂扣。西郊线 20 个缺图方向日期组已对照官方首末班，亦庄 T1 线 26 个仍缺官方逐班资料。22 号线新增 38 张节日图单列。
- **9,271,680 次末班边界检查**没有算法差异。新版 SQLite 新增只供查证的资料表，候选发车分钟沿用 12 月版本。

[逐条证据和许可](data/sources/boundaries_2027-01-02/README.md) · [复核队列](data/sources/network_timetable_review_queue.md) · [回归结果](data/sources/boundaries_2027-01-02/checks.json) · [工作台与数据包复建](creativelog/2027-01-02-boundaries.md)

## 15 号线与换乘复核 · 资料截止 2026-12-31

本轮核对 15 号线全部 **76 张方向与日期组站图**。望京西和奥林匹克公园的双休日四张图与较早版本一致。192 处差异中，80 处在前后站之间找不到对应时刻，112 处只有相近的另一分钟。缺少同月逐车凭证，保留候选并提示。望京西西行另有首班冲突，官网汇总 05:06、站图 05:07，建议 05:06 前到站台。

| 望京西周六首班 | 争议上车提示 | 荣昌东街估值试算 | 出站换乘余量 |
| :---: | :---: | :---: | :---: |
| [![双休日站点](docs/screenshots/line15-station.png)](docs/screenshots/line15-station.png) | [![候选 11:26 和站图 11:25](docs/screenshots/line15-departure.png)](docs/screenshots/line15-departure.png) | [![试算仅余 30 秒](docs/screenshots/line15-trial.png)](docs/screenshots/line15-trial.png) | [![换乘余量明细](docs/screenshots/line15-connection.png)](docs/screenshots/line15-connection.png) |

阎村东与荣昌东街四条有向换乘仍缺实测步行秒数，默认按 5 分钟。仅在出行设置主动开启「荣昌东街方向试算」后，亦庄线转 T1 才按去向估算。反向沿用手动假设。

全网 193,160 个有向站对、4 个日期组、6 种条件共进行 **9,271,680 次末班边界检查**。两种算法结果一致，原五种条件与上版相比无变化。单独开启方向试算后，908 个站对在周一至周四、周五显示更晚的出发时间，相关换乘均只余 30 秒。请预留安检和进出站时间，优先选择较早班次。

[复核结论与来源](data/sources/line15_2026-12-31/README.md) · [验收限制](data/sources/line15_2026-12-31/acceptance.json) · [逐站对照示例](docs/screenshots/line15-board.png) · [末班试算示例](docs/screenshots/line15-comparison.png) · [本地包及测试](creativelog/2026-12-31-line15.md)

## 前一版本 · 北京全网发车分钟复核 · 2026-12-31

**可任选 440 个站点组试算。全网真实运营时刻尚未通过最终验收。** 当前开发版含 29 条线路、561 个可上下车站位。按到达站台时间计算候车和换乘，支持「避开争议上车」。

| 本次核对 | 当前处理 |
| --- | --- |
| 上一版的 33 个待核上车事件 | 27 处采用站图，6 处保留较早边界和预警。天宫院另有 1 处因连续两班共用一个分钟数而漏报，共调整 28 个站位发车分钟 |
| 4 号线、9 号线与房山线 | 工作日安河桥北 20:13 暂只试算到公益西桥。恢复 3 组经郭公庄的贯通候选，双向合计 18 组 |
| 阎村东、荣昌东街 | 前者站内同台，后者出站经天桥。4 个有向换乘均无可核实的步行秒数。默认按 5 分钟试算，可选 1 至 15 分钟的七档假设 |
| 全网逐站排查 | 另有 244 个上车分钟与当前公开图无法直接对应，按站位和首事件提示。西郊线与亦庄 T1 线共 46 个方向日期组缺运营方逐站图 |
| 末班核验 | 对 193,160 个有向站对，按 4 个日期组、5 种条件验证最晚到站台分钟和下一分钟。两种算法共核对 7,726,400 次，未发现计算差异 |

例如，昌平西山口进城候选全程末班为 **22:51**，到朱辛庄的短交路末班为 **23:36**。相较 12 月 29 日的 13 号线与首都机场线版本，默认条件下 43 个有向站对的 152 个日期组合推迟 1 分钟。部分换乘没有余量，请预留时间。日期组只覆盖常规服务，跨年夜加车公告单列。

[复核结论与来源](data/sources/minute_review_2026-12-31/README.md) · [29 线覆盖](data/sources/minute_review_2026-12-31/by_line.jsonl) · [审计队列](data/sources/network_timetable_review_queue.md) · [末班样例](data/sources/last_train_reachability_matrix.md) · [数据包与回放](creativelog/2026-12-31-minute-review.md)

| 昌平西山口周末末班 | 跨午夜直达 | 郭公庄无需下车 | 荣昌东街出站换乘 |
| :---: | :---: | :---: | :---: |
| [![昌平线末班分终点显示](docs/screenshots/minutes-changping.png)](docs/screenshots/minutes-changping.png) | [![23:36 从昌平西山口出发，次日 00:05 到朱辛庄](docs/screenshots/minutes-midnight.png)](docs/screenshots/minutes-midnight.png) | [![18:28 丰台科技园跨线直达阎村东](docs/screenshots/minutes-through.png)](docs/screenshots/minutes-through.png) | [![荣昌东街出站经天桥，步行按 15 分钟假设](docs/screenshots/minutes-rong.png)](docs/screenshots/minutes-rong.png) |

[下一分钟无车](docs/screenshots/minutes-after-last.png) · [阎村东末班冲突](docs/screenshots/minutes-yan.png) · [公益西桥至新宫](docs/screenshots/minutes-xingong.png) · [逐站发车查询预览](docs/screenshots/minutes-station-check.png) · [末班和步行条件比较预览](docs/screenshots/minutes-walk-check.png)

以上为 Android 模拟器与本机离线页截图。最新 ARM64 研究包保留在本地，公开下载的 0.3.3 仍为之前版本。

## 13 号线与首都机场线 · 2026-12-29

开发版已把 **405 个复核后的发车分钟**用于自动路线比较。原有 411 处差异中，西直门东行采用 269 处，首都机场线进城采用 136 处。西直门的 6 个首末班边界在官方汇总和站图之间仍差一分钟，App 保留较早值并同时列出两个来源。

| 西直门双来源 | 周六 05:41 到站台 | 机场线周五 17:05 | 机场线周六 17:05 |
| :---: | :---: | :---: | :---: |
| [![西直门首班和两个方向末班的来源对照](docs/screenshots/line13-xizhimen.png)](docs/screenshots/line13-xizhimen.png) | [![05:43 上车](docs/screenshots/line13-weekend.png)](docs/screenshots/line13-weekend.png) | [![2 号航站楼 17:06 上车](docs/screenshots/cae-friday.png)](docs/screenshots/cae-friday.png) | [![2 号航站楼 17:07 上车](docs/screenshots/cae-weekend.png)](docs/screenshots/cae-weekend.png) |

**末班变化**　默认条件下 34 个有向站对、108 个日期组合的候选最晚出发时间变晚。其中 8 个组合在西直门恰好接上，换乘没有余量。例如工作日新街口到朱辛庄按 23:26 试算，每次换乘多留 2 分钟后是 23:18。请预留进站和换乘时间。

采用 12 月 29 日官网方向图与开源修订逐项核对。10 月历史原图只作对照，尚无明确服务月、实体车次和秒级到发证据。内测包使用独立补充表，冻结 V11 仍保留原字节。新版 ARM64 包在本地验证，公开 Release 暂未更新。

[逐站和逐事件记录](data/sources/line13_airport_2026-12-29/README.md) · [全网五种条件复算](data/sources/line13_airport_2026-12-29/impact.json) · [换乘余量示例](docs/screenshots/line13-cutoff.png) · [离线对照页示例](docs/screenshots/line13-airport-compare.png) · [构建与回放](creativelog/2026-12-29-line13-airport.md)

## 10 号线与全网路线核验 · 2026-12-29

开发版覆盖 **29 条线路、440 个站点组、561 个可上下车站位**。起终点可任选。按时间比较会同时考虑候车、乘车、步行、换乘次数和通道开放时段。较晚到达换乘站的路线如果少走路或少换车，也有机会保留。

| 下一班发车 | 发现终点冲突 | 避开争议上车 | 跨线直达 |
| :---: | :---: | :---: | :---: |
| [![十里河周六 06:10 到站，06:11 上车](docs/screenshots/line10-shilihe.png)](docs/screenshots/line10-shilihe.png) | [![三元桥外环 23:14 提示核对终点](docs/screenshots/line10-before-strict.png)](docs/screenshots/line10-before-strict.png) | [![跳过争议班次后改乘 23:18](docs/screenshots/line10-after-strict.png)](docs/screenshots/line10-after-strict.png) | [![阎村东到国家图书馆可选 75 分钟直达](docs/screenshots/pareto-direct-map.png)](docs/screenshots/pareto-direct-map.png) |

- **10 号线**按内外环、工作日和双休日核对 45 站共 180 张官网站图。7 张分钟差异图已逐项处理。十里河内环双休日按 06:11 试算。911 条首尾接续保留推定标记，195 条回库交路到终点即停止。[逐站核验与原始资料](data/sources/line10_2026-12-29/README.md)
- **换乘与寻路**可在「出行设置」选择「避开争议上车」和「使用分时换乘估值」。后者默认关闭。1,992 次查询的到达时间、换乘次数和步行耗时组合与独立逐轮算法一致。[算法、分时规则与验证](data/sources/network_2026-12-29/README.md)
- **末班接续**对 193,160 个有向站对，逐一检查 4 个日期组、5 种单独条件的最晚站台分钟和下一分钟，共 7,726,400 次边界检查。两种算法使用同一批候选资料。官网查询没有返回实际可达结论。[末班核验](data/sources/line10_2026-12-29/impact.json) · [可选分时模式](data/sources/network_2026-12-29/estimated_cutoffs.json)
- [上版对照实验](data/sources/station_trials_2026-12-29/README.md)将 411 处差异全部替换，以评估可能的影响。12 月 29 日的 13 号线与首都机场线版本采用其中与边界证据相容的 405 处。

目前能核实的是站图发车分钟。运行图适用月份、物理车次、秒级到发、节假日和临时调整仍需运营证据。请预留进站及换乘时间。[复核队列](data/sources/network_timetable_review_queue.md) · [构建与测试](creativelog/2026-12-29-network.md) · [来源清单](data/sources/source_manifest_2026-12-29.jsonl)

## 9 号线双休日发车分钟复核

开发版现按 2026 年 12 月 27 日核验的官方双休日站图试算。北行、南行各 12 个发车站位，每处 151 班。与冻结底表相比，3,624 个发车分钟中有 1,414 处变化。该轮仅处理双休日。工作日跨线复核见 12 月 31 日记录。

| 郭公庄周六 05:56 | 候车及乘车 | 周日 22:50 仍可接续 | 周日 22:51 无法接续 |
| :---: | :---: | :---: | :---: |
| [![下一班 06:02 上车](docs/screenshots/line9-weekend-card.png)](docs/screenshots/line9-weekend-card.png) | [![候车 6 分钟，试算 06:05 到达](docs/screenshots/line9-weekend-detail.png)](docs/screenshots/line9-weekend-detail.png) | [![国家图书馆到阎村东的无余量提示](docs/screenshots/line9-last-2250.png)](docs/screenshots/line9-last-2250.png) | [![错过末班接续](docs/screenshots/line9-after-2251.png)](docs/screenshots/line9-after-2251.png) |

默认换乘条件下，周六和周日各有 1,223 个有向站对的最晚出发分钟改变，其中 264 个需提前，959 个可推迟。按分钟衔接不保证实际赶得上。站图没有提供逐车秒级到发和明确生效月份，原始事件索引、时刻底表及生产资格均未改变。

[按方向逐站核对](data/sources/line9_weekends_2026-12-27/README.md) · [末班变化](data/sources/line9_weekends_2026-12-27/impact.json) · [全站对复算](data/sources/line9_weekends_2026-12-27/all_station_cutoffs.json) · [最新队列](data/sources/network_timetable_review_queue.md)

## 北京全线 P0 基线 · 2026-12-27

开发版现可在 **440 个站点组之间任选两站**，按 4 种运行图试算。数据按项目口径分为 29 条线路、561 个可上下车站位，包括 22 号线和 14 号线红庙站。搜索“通州北关”也能找到运河商务区。

| 跨线直通 | 末班仍可接续 | 下一分钟 | 9 号线修订前的提示 |
| :---: | :---: | :---: | :---: |
| [![阎村东至国家图书馆，在郭公庄无需下车](docs/screenshots/p0-verified-through.png)](docs/screenshots/p0-verified-through.png) | [![红庙到平谷，22 点仍有全程车](docs/screenshots/p0-last-2200.png)](docs/screenshots/p0-last-2200.png) | [![22 点 01 分无全程车](docs/screenshots/p0-after-2201.png)](docs/screenshots/p0-after-2201.png) | [![郭公庄周六 05 点 56 分上车风险](docs/screenshots/p0-warning-0556.png)](docs/screenshots/p0-warning-0556.png) |

本轮比对了 2,052 张运营方站图和 200 份官方路线结果。全网 193,160 个有向站对都检查了末班分钟及下一分钟。核验覆盖四种日期组和四种换乘条件。正反向算法使用同一候选表，结果一致只能验证计算逻辑。实际末班、假日和临时调整请以运营方公告为准。

[核验结论与复现步骤](creativelog/2026-12-27-p0-verification.md) · [来源与许可](data/sources/p0_2026-12-27/README.md) · [代表路线的末班时刻](data/sources/last_train_reachability_matrix.md) · [复核队列](data/sources/network_timetable_review_queue.md)

## Android 内测版

**[下载 MetroMind 0.3.3 内测 APK](https://github.com/JackieWang61916/beijing_subway/releases/download/v0.3.3/app-release.apk)**　·　[已发布版本说明](https://github.com/JackieWang61916/beijing_subway/releases/tag/v0.3.3)

已发布的 0.3.3 包含 28 条线路、439 个可选站点组，沿用 Android 调试证书。上方 29 线 P0 更新已在本地和模拟器验证，尚未随 GitHub Release 分发。搜索、地图与路线计算均在本机完成。

| 线网首页 | 按线选站 | 车站首末班 |
| :---: | :---: | :---: |
| [![雾蓝版线网首页及底部选站面板](docs/screenshots/android-home.png)](docs/screenshots/android-home.png) | [![按 1 号线站序浏览并查看换乘线路](docs/screenshots/android-picker.png)](docs/screenshots/android-picker.png) | [![西单站两个方向的首末班时刻](docs/screenshots/android-station.png)](docs/screenshots/android-station.png) |

| 按时间比较 | 少换乘 | 出行设置 |
| :---: | :---: | :---: |
| [![北京南站到国贸的两种时刻方案](docs/screenshots/android-auto.png)](docs/screenshots/android-auto.png) | [![少换乘方案在大望路换乘](docs/screenshots/android-fewest.png)](docs/screenshots/android-fewest.png) | [![调整出发时间与换乘预留并预览结果](docs/screenshots/android-settings.png)](docs/screenshots/android-settings.png) |

以上图片来自 Android 17 模拟器中实际运行的 Flutter 应用。点开可看原图，也可以查看[分段乘车详情](docs/screenshots/android-itinerary.png)。

### 已发布版本的路线示例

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
| 打开「数据说明」 | 查看候选时刻来源、核验范围和许可声明。 |

> **出行提示**　时间比较使用站点表列发车分钟和候选班次链，无法保证实际到站时间或一定能赶上换乘。缺少步行资料的方案会标注“含假设”，默认每次按 5 分钟试算，可修改。短交路、节假日及临时运营变动请以运营方公告为准。

## 十二屏交互原型

前八屏是 Android 应用原型。第 09 至 12 屏是离线查询页的四种视图，可以在本机 ScreenBench 的「我的项目」中双击操作，见[页面示例](#首末班与换乘核对--2027-01-02)。

下图用北京南站到国贸的行程展示选站、路线比较、换乘详情和末班车后无可接续班次等场景。雾蓝版已用原生 Flutter 组件实现，实际运行界面见[上方截图](#android-内测版)。

[![MetroMind 八屏交互原型，包含线网图、搜索选站、按时间比较、乘车详情、车站首末班、出行设置、少换乘和无可接续班次](design/preview/MetroMind.png)](design/preview/MetroMind.png)

<p align="center">
  <a href="design/preview/MetroMind.png">查看高清原图 · 3600 × 4062</a>
  &nbsp;·&nbsp; <a href="design/">浏览设计源码</a>
</p>

## 本地运行

**源码仓库提供代码、数据契约、复核指纹和开发样例。** 已发布 APK 见 [GitHub Releases](https://github.com/JackieWang61916/beijing_subway/releases)。Git 不跟踪全网 JSON、原始采集资料、研究数据库或含完整数据的预览组件。克隆仓库即可验证样例流水线和已登记的站图指纹，运行完整 App 需先准备下述本地数据。

### 验证开发样例

使用 Python 3.11 或更高版本，在新检出的项目根目录运行以下命令。建议使用独立的 Python 虚拟环境。

```bash
python -m pip install pytest "json5>=0.9,<1" "jsonschema>=4.18,<5"
python tools/data_pipeline/build_db.py
python -m pytest -q tests/test_data_pipeline.py
python -m tools.data_pipeline.p0_evidence --public-only
python -m tools.data_pipeline.minute_acceptance --public-only
python -m pytest -q tests/test_p0_evidence.py tests/test_p0_regression_artifacts.py tests/test_p0_matrix_report.py
```

编译器读取 [dev_sample](data/beijing/network.json)，在 `data/releases/` 生成 `beijing.sqlite` 和含 SHA-256 的 `manifest.json`。样例中的时刻、站点关系和票价仅用于测试。更多不依赖本地资料的检查见 [CI 配置](.github/workflows/ci.yml)。

<details>
<summary><strong>运行 Flutter 内测版</strong></summary>

从有权使用的同一版本本地研究包恢复以下九个文件。核验和同步步骤见[开发版复现说明](creativelog/2026-12-31-line15.md)。

| 文件 | 用途 |
| --- | --- |
| `apps/mobile/assets/beijing_route_candidate.json` | 站点、线路、有向区间与换乘关系 |
| `apps/mobile/assets/official_operator_map.json` | 线网示意图、线路颜色与站点坐标 |
| `apps/mobile/assets/network_timetable.json` | 日期组、停站模式、候选发车链与换乘估值 |
| `apps/mobile/assets/line9_weekend_reference.json` | 独立的 9 号线双休日逐站发车分钟和终点估算依据 |
| `apps/mobile/assets/line10_loop_reference.json` | 十里河发车分钟、终点色标与首末班冲突提示 |
| `apps/mobile/assets/network_transfer_reference.json` | 分时与站台方向步行估值，默认关闭 |
| `apps/mobile/assets/line13_airport_reference.json` | 13 号线与首都机场线发车分钟、来源及 6 个暂扣边界 |
| `apps/mobile/assets/platform_evidence.json` | 15 号线逐站证据、首班预警和可选的方向步行估值 |
| `apps/mobile/assets/network_minute_reference.json` | 发车分钟、4 号线乘车范围、3 组贯通候选与未匹配分钟的上车提示 |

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

第 09 至 12 屏通过同一版本的本地研究包复建，见[操作说明](creativelog/2027-01-02-boundaries.md)。

前八屏需要上文九份本地资产、Node.js 和 Dart SDK。先在 `packages/metro_routing` 运行 `dart pub get`，再回到项目根目录构建。运行检查前也需恢复第 09 至 12 屏的本地查询组件。Windows 环境若只提供 `dart.bat`，请将 `METROMIND_DART` 指向 SDK 中的 `dart.exe`。构建脚本通过 Dart 复用移动端的路线引擎，生成供设计工作台使用的本地组件。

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

[最新全网末班复算](data/sources/boundaries_2027-01-02/checks.json)覆盖 772,640 个有向站对与日期组合。实际车次身份、秒级到发、四条有向换乘的步行耗时仍待核验。[早期可达性记录](creativelog/2026-12-17-v11-network-timetable.md)保留原版本的站点和统计口径。

更多资料见[开发记录](creativelog/)、[P0 全网时刻与换乘审计](creativelog/2026-12-19-p0-network-accuracy-audit.md)、[站点与地图交互](creativelog/2026-12-17-v12-station-map.md)和[项目协作规则](AGENTS.md)。界面与交通应用参考项目包括 [beijing-subway-map](https://github.com/next-beijing-prism/beijing-subway-map) 和 [Trufi Core](https://github.com/trufi-association/trufi-core)。
