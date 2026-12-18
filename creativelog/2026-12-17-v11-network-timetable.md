# V11 全网时刻表试算

2026-12-17。任选两个不同的站点组，可按到达起点站台的时刻比较路线。旧的固定案例仅保留作回归测试，未打进 APK。

## 数据

[全网编译器](../tools/data_pipeline/network_timetable.py) 校验冻结研究库、V6 发车索引指纹，复用 V9 服务日修正与同交路、同班序候选链重建规则。把站名限定在线路内，应用名录中的别名，并逐一检查对应的有向乘车区间。通过不停的站点可用于绘图，不能作为这班车的登乘或下车点。

- [时刻包](../apps/mobile/assets/network_timetable.json) 含 28 条线路、335 组交路与日期组合、19,375 条候选链和 393,918 个原始时刻事件。4 组站点班次数不相等的记录和 18 条时刻不递增的链没有使用。
- 输入有 7 种日期组。按各线的 weekday 数组分配到周一至周日。周一至周四当前使用相同的运行图。未推断调休或具体节假日。
- 环线首尾按方向和日期组单独处理。排除标有 loop=false 的终止记录，按先后顺序配对仍未占用的后续发车，保留两端原始链的首事件 ID。1,556 条推定连接只用于试算。首都机场线按有向区间检查航站楼绕行顺序。
- 217 条可用换乘边中，157 条使用社区正向记录，56 条按来源规范反向估算。阎村东和荣昌东街各两个方向的步行时长缺少可直接采用的依据，数据保持空值。界面将其标为假设，默认每次 5 分钟，可自行修改。用户额外预留另计。
- 不使用缺少通行依据的条件换乘边。部分同名站位缺乏可用的换乘关系，按原有规则保留不同线路选项。439 个站点组并非官方物理站数。

## 寻路与界面

[Dart 试算引擎](../packages/metro_routing/lib/src/network_timetable.dart) 从起点组全部站位出发，以终点组中最早的可达时刻结束。对每个停站模式二分查找可乘候选，扫描所有下游停靠站。快慢车、短交路分开比较。车内连续乘坐不重复候车，同线换车要求有后续发车。换乘后不能直接再串接另一条换乘边。禁用首选路线上的单条换乘边重新搜索，按换乘站序去重，最多展示三个方案。备选不保证穷举。

[Flutter 比较页](../apps/mobile/lib/timetable_screen.dart) 展示到起点站台的时间、候车、各段表列时刻、步行依据和预留。切换日期组、站台时间或换乘余量后重新计算。选中起终点即自动调整视野，时刻方案用自己的站序高亮。过晚无接续时给出空结果，可返回查看独立的少换乘拓扑方案。

未获得全部实际到站时间、独立的物理车次 ID、实测换乘通道时间或实时运营信息。表列时间以站点发车分钟为准，不保证赶车。数据仅限本地内测，第三方资料再发布许可待复核。

## 验收

- [回归用例](../contracts/golden_tests/network_timetable.json) 覆盖双向、跨环线、直达、跨线、航站楼、缺失步行和远郊。另测同站、末班后、无效参数和换乘边连续拼接。
- 每种运行图在 07:45 以 439 个站点组依次作为起点，执行单源全网搜索，每次覆盖其余 438 组。每种 192,282 个有向组合，四种合计 769,128 次可达性检查。采用默认步行假设和 0 额外预留，未逐一验证真实运营可行性或任意时刻。
- Python 171 项、Dart 寻路 64 项、Flutter 14 项通过。Dart 和 Flutter 静态分析通过。[Schema](../contracts/schemas/network_timetable.schema.json) 校验通过，强行启用正式寻路的负例被拒绝。
- 在 iPhone_18_Pro_Max Android AVD（emulator-5556，1320 × 2868）实测 2 号航站楼至万寿寺，检查路线对比、分段时刻和地图，并交换起终点后调整日期组与预留。长距离路线的起终点和两个换乘点均已显示。未验证原生 iOS。
- 本机构建 APK 与 AVD 安装文件 SHA-256 一致，为 `369ae8749a4e487521c0837594d77d86b2ab514f44b810d62418588a01baa15f`。内置线网、地图、时刻包均与工作区文件逐字节一致。

在根目录复算到新文件再核对。已有文件不会被覆盖。

```powershell
$out = Join-Path $env:TEMP ("network-" + [guid]::NewGuid() + ".json")
python -m tools.data_pipeline.network_timetable --output $out
Get-FileHash $out,apps/mobile/assets/network_timetable.json
python -m pytest -q
Push-Location packages/metro_routing
dart analyze
dart test
Pop-Location
Push-Location apps/mobile
flutter analyze --no-pub
flutter test --no-pub
Pop-Location
```
