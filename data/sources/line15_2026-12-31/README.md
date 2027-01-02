# 北京地铁 15 号线与四条换乘方向复核

本次资料截点为 2026-12-31。**已定位 192 个上车位置的版本差异，未改写发车分钟。** 四个方向的实测步行秒数均为空。App 新增望京西西行首班预警、荣昌东街单向估值对照和换乘余量提示。[验收结果](acceptance.json)保留真实运营验收限制。

## 为什么 192 处不能直接改时

核对了 20 站、76 个有上车记录的方向与日期组。逐站图合计 13,652 个发车分钟，候选表有 13,520 个上车位置。双休日 38 张方向图中，34 张与开源历史新 9 版一致，另 4 张与新 8 版完全一致。后者各有 158 个发车分钟，候选各 150 个，交集各 102 个。每张图另有 56 个仅见于图的分钟，不能直接追加成列车。

| 双休日上车点 | 有差异的首尾分钟 | 邻站之间无图示分钟 | 仅一处不同的图示分钟 |
| --- | --- | ---: | ---: |
| 望京西西行 | 10:52 – 21:34 | 16 | 32 |
| 望京西东行 | 11:26 – 22:15 | 16 | 32 |
| 奥林匹克公园西行 | 11:02 – 21:44 | 24 | 24 |
| 奥林匹克公园东行 | 11:16 – 22:05 | 24 | 24 |

区间只表示有差异的首末两个位置。96 条候选交路各经过两个争议站。每条另外 17 个可上车站位的分钟均在对应站图中找到，合计 1,632 个位置。对于每个争议位置，以前后两站分钟为开区间。80 处没有可匹配的图示分钟，112 处只有另一个分钟，无法凭相差一两分钟确认同一车次。无同一服务月份、真实车次和明确到发语义的凭证。原候选保留并显示预警。

例如周日望京西东行，候选在关庄 11:23、望京西 11:26、望京 11:29，望京西站图列 11:25。开启「避开争议上车」会跳过本站这班车。该选项仍允许已上车的乘客通过，可能先向反方向乘车后换回原方向。模拟器中从望京西到望京的这个例子出现了经关庄折返的选项和 12:14 直达选项。折返时的站内步行尚未实测。

[逐站对照](station_checks.jsonl) · [192 个位置](event_evidence.jsonl) · [96 条交路](chain_checks.jsonl) · [历史版本](station_version_history.jsonl) · [上车与过站重放](boarding_checks.json) · [App 示例](../../../docs/screenshots/line15-departure.png)

### 首班和邻站推算

[北京地铁首末班汇总](https://www.bjsubway.com/api/guanwang/v2/getTimeinfos)和[望京西站资料](https://www.bjsubway.com/api/guanwang/v2/getStationDetail?accLocation=150999327)列西行 05:06，站图为 05:07。为工作日和双休日各加一条提醒，仍用 05:07 试算，建议 05:06 前到站台。若避开争议班次，到关庄的下一个候选为工作日 05:13、周末 05:15。[首班证据](first_boundary_checks.jsonl)

另有 4 个双休日西行分钟与邻站推算相差 1 分钟。保留望京西 05:07、05:47 和奥林匹克公园 05:17、05:57。这 4 个位置在 192 处之外，其中望京西 05:07 与首班问题重合。[推算差异](derived_outliers.jsonl)

## 换乘核对

[阎村东运营方说明](https://www.bjmoa.cn/newsInfo_7278.html)与[北京市交通委荣昌东街资料](https://jtw.beijing.gov.cn/xxgk/dtxx/202005/t20200508_1892343.html)用于核实通行方式。另对照[换乘配置](https://github.com/Mick235711/Beijing-Subway-Tools/blob/17a3c350518d4acc848331bf575179cbe836f035/data/beijing/metadata.json5)与[版本记录](transfer_version_history.jsonl)。尚未证明同月步行用时或全部时段的通道开放条件。

| 换乘方向 | 通行方式 | 规划累计差 | 可选估值 |
| --- | --- | ---: | --- |
| 阎村东，房山线 → 燕房线 | 出城转出城，站内同台 | 158 秒 | 无。开源的 0 分钟仅作同台标记 |
| 阎村东，燕房线 → 房山线 | 进城转进城，站内同台 | 68 秒 | 无 |
| 荣昌东街，亦庄线 → 亦庄 T1 线 | 出站经天桥，重新进站 | 300 秒 | 手动开启后，往定海园 210 秒，往屈庄 180 秒 |
| 荣昌东街，亦庄 T1 线 → 亦庄线 | 出站经天桥，重新进站 | 300 秒 | 无。未套用正向估值 |

默认按用户设置的未知步行时间，初始为 5 分钟。估值未证明包含安检。10 种来向和去向组合共核对 60 个换乘查询、72 个单段对照和 32 个临界查询。规划累计差无法分离步行、候车等时间。另有 192 个时刻查询和 64 个对照。共 420 次专项查询均未取得可靠的按时刻可达标识。原始地图查询只用于交叉核对。

[换乘明细](transfer_directions.jsonl) · [官方查询摘要](planner_checks.jsonl) · [步行与候车检验](direction_checks.json) · [换乘队列](../network_transfer_review_queue.jsonl)

## 全网末班核验

440 个站点组组成 193,160 个有向站对。对周一至周四、周五、周六、周日分别核对最晚到站台分钟和下一分钟。四项基础条件及两项独立估值合计 9,271,680 次边界检查，算法间无差异。原五项条件与上一版相比没有变化，[默认条件变更清单](default_cutoff_changes.jsonl)因此为零条记录。结果只适用于所测的常规运行图，未取得运营方逐车实测保证。

| 检查 | 范围 |
| --- | --- |
| [基础矩阵](all_station_cutoffs.json) | 默认、避开争议上车、换乘多留 2 分钟、未知步行 15 分钟，共 6,181,120 次 |
| [分时换乘估值](estimated_cutoffs.json) | 独立启用，1,545,280 次 |
| [荣昌东街方向估值](directional_cutoffs.json) | 独立启用，1,545,280 次 |
| [多目标对照](route_quality.json) | 2,116 个请求在两种条件下比较 4,232 次。另有 [2,240 次换乘条件组合](direction_profiles.jsonl) |

908 个站对在周一至周四、周五共 1,816 个日期组合显示可更晚出发，最大差 19 分钟。全部涉及荣昌东街东北行，可用 240 秒，按 210 秒估算仅余 30 秒。周六、周日未改变。实测前建议按较早方案出发。[逐条重放](trial_change_paths.jsonl) · [与上版比较](impact.json) · [全网交叉验证](network_summary.json)

## 原始资料和许可

[750 条来源回执](receipts.jsonl)记录原始 URL、抓取时间、字节数、SHA-256 及许可状态。12 月取得资料仅证明当时能查到。图片修改日期、Git 提交日期均不能用作运行图生效日。

- [北京地铁站图](https://www.bjsubway.com/station/index.html?type=sk)覆盖本轮 76 张图。[望京西](https://www.bjsubway.com/station/siteinfo.html?loc=150999327&type=sk)及[奥林匹克公园](https://www.bjsubway.com/station/siteinfo.html?loc=150997017&type=sk)的双休日四张图逐张核对共 632 个分钟。图片与完整响应只在本地保存。
- Mick235711 的 Beijing-Subway-Tools 提供[新 8 版](https://github.com/Mick235711/Beijing-Subway-Tools/blob/558971e55b45132ec6b5262afdae917b697e7f9c/data/beijing/line15.json5)、[新 9 版](https://github.com/Mick235711/Beijing-Subway-Tools/blob/4c40d92cf51439bfb0d65cf202b3f391ca534cb0/data/beijing/line15.json5)和[12 月固定提交](https://github.com/Mick235711/Beijing-Subway-Tools/blob/17a3c350518d4acc848331bf575179cbe836f035/data/beijing/line15.json5)。最后一版四列使用邻站偏移。参见 [#33](https://github.com/Mick235711/Beijing-Subway-Tools/issues/33)、[#34](https://github.com/Mick235711/Beijing-Subway-Tools/issues/34)、[#35 的回复](https://github.com/Mick235711/Beijing-Subway-Tools/issues/35#issuecomment-7994572702)。保留 MIT 声明，第三方内容另行核验。
- [MuNingWang 10 月图档](https://github.com/MuNingWang/beijing-subway-timetables/tree/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10)与本轮 72 张图字节相同，包括全部双休日方向图。4 张工作日图不同。仅比对指纹，无再发布许可结论。
- [Andy-transport 的站表](https://github.com/Andy-transport/BJSubway-Station/blob/4bae09d795e43e26ae36fa2f225a770e548c6686/Resources/bj-full.json)有 70 列与站图一致，包括四个争议列。未证实独立来源或再发布许可。
- [BoyInTheSun 图档](https://github.com/BoyInTheSun/beijing-subway-schedule/tree/11aaff22708c2317fa6e07305c30e73ae2d04308)仅作历史比对，项目声明的 CC BY-SA 4.0 不足以确认第三方图片权利。[metro-next](https://github.com/limboking/metro-next/tree/e01c181ece47992895b421019669070fc9965492)引用相同上游。另筛查 [subway-finder](https://github.com/JamesZBL/subway-finder/tree/512d42640e798722f3d3e76834aa9cf97b9d26e3)、[route-planner](https://github.com/HaoOuyang49/beijing-subway-route-planner/tree/b349cebb82622d39b5efa37d164d9db854ec9c9b)、[Route-Navigation-System](https://github.com/RCrobotcat/Beijing-Subway-Route-Navigation-System/tree/916c21226a89f6f369c0976f8fefce27638174a8)。均未引入代码、图片或时刻。

[构建与测试](../../../creativelog/2026-12-31-line15.md) · [许可台账](../licenses.yaml) · [全网审计队列](../network_timetable_review_queue.md)
