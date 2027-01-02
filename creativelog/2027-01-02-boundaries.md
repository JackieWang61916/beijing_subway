# 2027-01-02 · 北京地铁首末班复查与查询工作台

沿用 2026-12-31 版的九份路网和时刻输入。版本 `beijing-p0-2027-01-02-boundaries` 增加边界证据、末班回归和离线网页。随包 Android 安装文件沿用 3008，四种查询视图属于工作台和离线网页，未给 Flutter 增加页面。

## 复查入口

- [142 项边界、24 组暂扣和 46 个缺图方向](../data/sources/boundaries_2027-01-02/README.md)按来源区分公布、站图和可试算分钟。
- [全网队列](../data/sources/network_timetable_review_queue.md)继续保留既有编号。71 条汇总项通过 `boundaryReview.ids` 链接到本次 212 个条目。
- [末班回归](../data/sources/boundaries_2027-01-02/checks.json)逐个比对 6 种条件下的 4 个日期组和 CSV 摘要。[本地交付清单](../data/sources/boundary_package_manifest_2027-01-02.jsonl)仅发布文件摘要。[公开清单](../data/sources/source_manifest_2027-01-02.jsonl)登记代码涉及的资料和截图。

## 查看第 09 至 12 屏

本机 ScreenBench 项目为 `beijing_subway`，使用「雾蓝寻光」模板。点下方编号聚焦，双击屏幕开始交互。两个独立 HTML 入口均包含全部四种视图。解压研究包后也可以直接用新版浏览器打开 `departures.html` 和 `last_train.html`，无须联网或启动服务。

从有权使用的同版本研究包恢复工作台数据时，在仓库根目录运行以下命令。恢复程序先与公开的 SHA-256 清单核对，再提取数据，生成的组件由 Git 忽略。

```powershell
python -m tools.data_pipeline.boundary_reader --restore data/releases/beijing-p0-2027-01-02-boundaries/departures.html
```

原八屏的编译入口已补上 `packages/metro_routing` 的依赖配置和六份时刻、换乘与站图补充资料。恢复九份本地输入后，在 `packages/metro_routing` 执行 `dart pub get`，回到仓库根目录执行 `node design/preview/build.mjs` 和 `node design/preview/check.mjs`。后者将 29 条线路、440 个站点组及 4,272 个可上车方向与日期组合交叉核对。首都机场线 3 号航站楼的两个方向标签须先逐分钟证实均前往 2 号航站楼，再对照合并后的站点显示。

六道口到车公庄周六 07:45、每次留 1 分钟时，两套方案都用时 40 分钟、换乘 3 次。经蓟门桥步行 330 秒，经西土城步行 480 秒。用同版本 Dart 引擎复核了并列时的排序。

[逐站发车](../docs/screenshots/boundary-departures.png) · [首末对照](../docs/screenshots/boundary-first-last.png) · [末班接续](../docs/screenshots/boundary-cutoffs.png) · [换乘对比](../docs/screenshots/boundary-walk.png)

使用 ego-browser 检查四屏及两个 HTML 入口。在 320、390、440、840、1240 像素宽度下检查横向溢出，验证了争议班次过滤、首末班对照、周日延长运营、换向和步行假设。工作台截图使用实际页面渲染结果。

## 公开测试

```powershell
python -m tools.data_pipeline.boundary_audit --public-only
python -m pytest -q tests/test_boundary_audit.py tests/test_boundary_reader.py tests/test_boundary_delivery.py
```

公开部分可以检查来源指纹、条目范围、队列对应、版本与[黄金用例](../contracts/golden_tests/boundary_review.json)。涉及原始证据和发布产物的测试需要本地归档。

## 有原始资料时重建

保留 [12 月基线](2026-12-31-line15.md) 和前期复核存档。1 月 2 日快照使用 `data/staging/p0-boundaries-2027-01-02/raw` 下按回执 key 保存的文件及其同名 .meta。12 月原件保存在原有快照。仅在新的输出目录执行构建，避免覆盖历史研究包。原始完整时刻、图片和响应不随 Git 分发。

```powershell
$base = 'data/releases/beijing-p0-2026-12-31-line15'
$inputs = "$base/assets"
$work = 'data/staging/p0-boundaries-2027-01-02'
$release = 'data/releases/beijing-p0-2027-01-02-boundaries'
python -m tools.data_pipeline.boundary_audit
python -m tools.data_pipeline.p0_bundle --assets $inputs --reference "$inputs/line10_loop_reference.json" --transfers "$inputs/network_transfer_reference.json" --departures "$inputs/line13_airport_reference.json" --minutes "$inputs/network_minute_reference.json" --platform-evidence "$inputs/platform_evidence.json" --output $release
python -m tools.data_pipeline.network_timetable_review_queue --timetable "$inputs/network_timetable.json" --jsonl data/sources/network_timetable_review_queue.jsonl --markdown data/sources/network_timetable_review_queue.md
python -m tools.data_pipeline.p0_all_pairs --assets $inputs --work "$work/all-pairs"
python -m tools.data_pipeline.boundary_reader --scenarios
python -m tools.data_pipeline.boundary_reader --certify
python -m tools.data_pipeline.boundary_delivery index
python -m tools.data_pipeline.boundary_reader
```

保留本版研究包根目录的 README 后运行 `python -m tools.data_pipeline.boundary_delivery package` 生成 ZIP，再以 `python -m tools.data_pipeline.boundary_delivery catalog` 刷新公开清单。外部 SQLite 回放将 `METROMIND_P0_SQLITE` 指向本版 sqlite 目录，并在 `packages/metro_data` 中执行 `dart test -j 1`。
