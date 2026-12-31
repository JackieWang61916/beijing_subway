# 2026 年 12 月 31 日 · 北京全网发车、换乘与末班核验

本次仍使用本地引擎。新版本在 13 号线与首都机场线补充资料之后，按站位、运行方向、日期组、首事件编号和站序应用 [network_minute_reference](../contracts/schemas/network_minute_reference.schema.json)。V11 底表哈希不变。没有创建后端，没有把规划器累计耗时、待避时间或终点估算改成运营方实测到发记录。

[审计结论与全部来源](../data/sources/minute_review_2026-12-31/README.md) · [共享回归用例](../contracts/golden_tests/network_minute_review.json) · [复核队列](../data/sources/network_timetable_review_queue.md) · [末班矩阵](../contracts/golden_tests/last_train_reachability_matrix.json)

## 复核方法

1. 对照 12 月 29 日及 31 日的运营方资料和两份锁定版本的 GitHub 原始资料，按字节摘要验证站图，记录官网缓存校验结果。图中待避、换行、短交路和不同日期组分别处理。对原始 33 个预警逐个复查，天宫院的 16:04 在两端代表不同班次，补上一个关联事件。
2. 2 号线按方向、日组验证已有接续。未被引用的发车可以独立始发。修改涉及环线时，将前一候选链的同一后段一并核验，禁止在复制区间重新上车。
3. 对工作日 9 号线与房山线核对 46 个方向站位的 414 个跨线标记，在郭公庄按原事件和相同衔接分钟连接。对 4 号线安河桥北 20:13 这条链，只撤下公益西桥至新宫的未证实尾段，检查前序站均未改时。
4. 对 2,114 组可乘发车列校验图片覆盖。将 244 个新增未匹配上车事件与原六个边界分开。另保留 3 个 10 号线终点冲突及 1 个燕房线双休日末班冲突。风险过滤只针对该站该班的登乘，不能按车次首编号从全网删除行程。
5. 对照阎村东和荣昌东街 10 种方向组合，以同方向单段对照复核规划累计差。在 7 个步行档位、4 个日期组和 2 种争议设置下，独立求解能接上第二段的末班，再由实际 Dart 引擎试验当分钟和下一分钟。
6. 全站对采用反向可达性与 Dart 正向搜索对照。比较新旧包时选两个最晚时刻中较晚的那个，用相同条件分别查询，并核对命中行程的变更或新增排除事件。两种算法共享候选数据，不能由计算结果反推车辆真实运行。

## 公开仓库可执行的验证

需要 Python 3.11 或更新版本。公开检查可在不下载完整时刻表的情况下验证证据关联、结果计数、文件指纹和合成边界用例。

~~~powershell
python -m pip install pytest "json5>=0.9,<1" "jsonschema>=4.18,<5"
python -m tools.data_pipeline.p0_evidence --public-only
python -m tools.data_pipeline.minute_acceptance --public-only
python -m pytest -q tests/test_minute_review.py tests/test_minute_acceptance.py tests/test_minute_queue.py tests/test_minute_transfers.py tests/test_minute_impact.py tests/test_minute_lookup.py
~~~

## 在本机重建研究包

完整回放使用已获授权的归档文件及同名 `.meta`。需要 12 月 27 日全网归档、29 日专项的 `sources`、`probes.jsonl`、`route-checks`、`walk-requests-full.jsonl`、`net-audit`、`supplemental-sources`，以及 31 日的 `sources`、`line4`、`net-audit`。原始图片、原始响应、设备配置和编译后的时刻表不在 Git 中。重新采集时应建立新目录并重新复核，不能沿用旧签名或把读取日期写成运行图的适用日期。

在仓库根目录运行。以下命令会刷新核验记录、回归样例及内置资料。输出路径须为空，原有版本可继续作为对照。

~~~powershell
$work = 'data/staging/p0-minute-2026-12-29'
$before = 'data/releases/beijing-p0-2026-12-29-13-airport'
$bundle = 'data/releases/beijing-p0-2026-12-31-minutes'
python -m tools.data_pipeline.minute_sources --assets "$before/assets"
python -m tools.data_pipeline.p0_bundle --assets "$before/assets" --reference "$before/assets/line10_loop_reference.json" --transfers "$before/assets/network_transfer_reference.json" --departures "$before/assets/line13_airport_reference.json" --minutes "$work/network_minute_reference.json" --output $bundle
python -m tools.data_pipeline.sync_p0_bundle $bundle
python -m tools.data_pipeline.minute_transfers --assets "$bundle/assets"
python -m tools.data_pipeline.minute_queue
python -m tools.data_pipeline.minute_guards
python -m tools.data_pipeline.network_timetable_review_queue --jsonl data/sources/network_timetable_review_queue.jsonl --markdown data/sources/network_timetable_review_queue.md
python -m tools.data_pipeline.p0_report --assets "$bundle/assets" --work "$work/engine" --output "$work/reports"
python -m tools.data_pipeline.p0_all_pairs --assets "$bundle/assets" --work "$work/all-pairs"
python -m tools.data_pipeline.network_route_quality --assets "$bundle/assets" --mode all
python -m tools.data_pipeline.minute_impact --release $bundle
python -m tools.data_pipeline.minute_acceptance
python -m tools.data_pipeline.minute_lookup --assets "$bundle/assets" --output $bundle
~~~

`network_minute_reference.json` 对应 SQLite 表 `minute_reference` 及 Dart 的 `minuteReference`，只在前四份参考齐备时加载。SQLite 读取器验证 manifest 与表的对应关系。内置包的某份补充资料损坏时，仍可回退到之前通过校验的资料。App 目前直接读取内置 JSON，外部 SQLite 的一致性通过独立适配器测试。

~~~powershell
$env:METROMIND_P0_SQLITE = (Resolve-Path "$bundle/sqlite").Path
python -m pytest -q
foreach ($package in @('metro_domain','metro_routing','metro_data')) {
    Push-Location "packages/$package"
    dart analyze
    dart test
    Pop-Location
}
Push-Location apps/mobile
flutter analyze --no-pub
flutter test --no-pub
flutter build apk --release --no-pub --target-platform android-arm64 --split-per-abi --build-name=0.3.3-p0-minutes --build-number=3007
Pop-Location
~~~

## 设备验证

在 iPhone_18_Pro_Max 的只读 Android 17 模拟实例上安装 0.3.3-p0-minutes Debug，版本码 3007，分辨率 1320 × 2868。核对昌平西山口的工作日与周六末班、23:36 跨日到达及 23:37 无可用班次、丰台科技园 18:28 贯通、公益西桥 21:06 去新宫的下一班，以及两处换乘的假设和过滤开关。

两份 APK 的八个数据文件与 SQLite 清单逐一核对。ARM64 包只含 arm64-v8a，APK v2 签名验证通过。临时模拟器已关闭。浏览器验证了 320、390、440 和 840 像素宽的离线查询页、换向、日期及步行假设切换。

本地打包时将 ARM64 文件与内测说明放在研究目录内，先运行 `python -m tools.data_pipeline.minute_delivery` 校验资产、生成 ZIP 与公开摘要。已有归档不会被覆盖。只刷新公开清单可使用 `--catalog-only`。

## 使用范围

本地 `departures.html` 提供按车站、方向和日期组的候选发车查询。`last_train.html` 复用已验证的 440 站组结果，并对 10 组换乘站对提供七档步行假设比较。两页均可断网打开。分时换乘默认关闭，通道开放限制不因切换估值而放宽。

ARM64 安装包采用 Release 模式及现有 Android 调试证书，仅供本机内测。公开分支保留可复核的差异、测试、回执及校验结果，未更新 GitHub Release。iOS 真机、Android ARM 真机、实际末班、临时运行图和第三方资料再发布许可均不在已验收范围内。
