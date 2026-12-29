# 2026-12-29 · 13 号线与首都机场线候选时刻

本次更新针对 [411 处站图差异](../data/sources/line13_airport_2026-12-29/README.md)。西直门东行只采用 269 个非边界发车分钟，保留 6 个较早边界及争议提示。机场线调整两个进城站位的 136 个发车分钟。调整按原事件和站位定位，不改冻结 V11 字节、出城终点、生产资格或收费规则。

## 可查验资料

- [逐站与原始证据](../data/sources/line13_airport_2026-12-29/station_evidence.jsonl)提供站位、方向、日期组、新旧序列摘要、官方首末边界和来源索引。
- [事件决定](../data/sources/line13_airport_2026-12-29/event_decisions.jsonl)保存原始首事件 ID、站位、交路、站图序号、相邻图及处理状态。以站位和首事件组成联合键，避免同一机场线候选链的两个站点互相覆盖。
- [归档指纹](../data/sources/line13_airport_2026-12-29/receipts.jsonl)覆盖现行与历史站图、官网站点页、接口和开源版本。完整逐站时刻和原图限本地研究。辅助官网页面见[背景资料](../data/sources/line13_airport_2026-12-29/context_receipts.jsonl)。
- [公开文件清单](../data/sources/source_manifest_2026-12-29.jsonl)和[本机包指纹](../data/sources/departure_package_manifest_2026-12-29.jsonl)分别记录版本、文件大小、SHA-256 和使用范围。
- [20 个固定样例](../contracts/golden_tests/line13_airport.json)覆盖工作日及双休日、机场线周五、出库、霍营终到、共享区间、零余量换乘与晚一分钟不可达。

## 核对方法

先核实四个来源版本。13 号线旧表与 12 月 16 日勘误后的运行图对照，机场线以 12 月 20 日修订对照。最后核验 12 月 28 日快照，并与 12 月 29 日官网逐站图做完整顺序匹配。10 月历史图片不能证明 12 月服务月份，上传时间也不能替代生效日期。

78 张站图分别检查车站目录、线路站位、方向、日期组、首末表和图像哈希。读取顺序不排序、不按最近分钟猜配。六张差异图的 707 个时刻沿用原图哈希相同的逐行转读，重点复读跨小时、周五和末班位置。由候选首事件和相邻站反查每一处差异，匹配交路及终点。三条西直门边界在两组日期上都有冲突，按原先较早口径试算。13 号线色标另查 64 张图，记录色标位置摘要，在缺图例时不反推发车时刻。

`line13_airport_reference.json` 通过[数据契约](../contracts/schemas/line13_airport_reference.schema.json)和核验版本指纹绑定，SQLite 独立保存为 `departure_reference`。内置与外部数据都把同一份补充表交给纯 Dart 引擎。损坏的内置补充表可独立回退，外部 SQLite 与清单不符时拒绝导入。当前 App 使用内置资产，外部 SQLite 通过数据包适配器做集成验证。

## 回放步骤

公开仓库可以运行核验摘要、结构与合成测试。需读取运营资料的测试使用本机证据目录。以同日较早的 10 号线和全网版本为对照组，准备 `data/releases/beijing-p0-2026-12-29-network`，以及 `data/staging/p0-13-airport-2026-12-29` 下的 `sources`、`transcriptions` 和 `probes`。来源文件旁须有同名 `.meta`，逐字节校验本批归档。此流程不联网下载。使用其他日期的图片需要先做版本复核。

以下命令以仓库根目录为起点。输出选一个未占用的目录。回放会刷新核验报告和末班回归用例。

```powershell
$work = 'data/staging/p0-13-airport-2026-12-29'
$before = 'data/releases/beijing-p0-2026-12-29-network'
$bundle = "$work/rebuilt"
python -m tools.data_pipeline.departure_review --assets "$before/assets"
python -m tools.data_pipeline.p0_bundle --assets "$before/assets" --reference "$before/assets/line10_loop_reference.json" --transfers "$before/assets/network_transfer_reference.json" --departures "$work/line13_airport_reference.json" --output $bundle
python -m tools.data_pipeline.sync_p0_bundle $bundle
python -m tools.data_pipeline.network_timetable_review_queue --jsonl data/sources/network_timetable_review_queue.jsonl --markdown data/sources/network_timetable_review_queue.md
python -m tools.data_pipeline.p0_all_pairs --assets "$bundle/assets" --work "$work/all-pairs"
python -m tools.data_pipeline.p0_report --assets "$bundle/assets" --work "$work/engine" --output "$work/reports"
python -m tools.data_pipeline.network_route_quality --assets "$bundle/assets" --mode all
python -m tools.data_pipeline.direct_departure_checks --assets "$bundle/assets"
python -m tools.data_pipeline.departure_impact --before $before --release $bundle
python -m tools.data_pipeline.departure_lookup --assets "$bundle/assets" --output $bundle
```

回放包含 196 份本次官网规划响应，并沿用全网核验的 200 份历史响应。接续边界用 Python 逆向扫描和 Dart 正向搜索校验。日期组枚举周一至周四、周五、周六、周日。额外预留、缺失步行估值、争议站位和分时规则分别单独测试。全站对和真实列车运营的证据等级不同。

```powershell
$env:METROMIND_P0_SQLITE = (Resolve-Path "$bundle/sqlite").Path
python -m pytest -q
foreach ($package in @("metro_domain","metro_routing","metro_data")) {
  Push-Location "packages/$package"
  dart analyze
  dart test
  Pop-Location
}
Push-Location apps/mobile
flutter analyze --no-pub
flutter test --no-pub
Pop-Location
```

## 设备与本地交付

- 本机研究目录为 `data/releases/beijing-p0-2026-12-29-13-airport`。在浏览器打开 `departures.html` 对照 78 张站图，打开 `last_train.html` 比较任意站对。完整分钟与站对明细不入 Git。[发车页示例](../docs/screenshots/line13-airport-compare.png) · [末班页示例](../docs/screenshots/line13-cutoff.png)
- 模拟器使用 `iPhone_18_Pro_Max` 的只读实例，Android API 37，1320 × 2868，安装 Debug。验证西直门普通发车、末班分歧、机场线日期组及共享航站楼段。截图来自 Android 模拟器。
- 本机 ARM64 包为 `0.3.3-p0-13-airport`，版本码 3006，Release 模式，调试证书。检查签名、ABI 与七份资产，未在 ARM 真机或 iOS 上验收。未发布新的 GitHub Release。
