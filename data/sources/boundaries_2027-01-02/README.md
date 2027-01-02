# 首末班与缺图复核 · 2027-01-02

以 2026 年 12 月的资料为基准，复查了 **142 个站位方向与日期组合、24 组暂扣交路、46 个缺图方向日期组**。三类问题的计数单位不同，部分站位重叠。修订了离线查询页的边界展示。候选车次时刻未改，24 组仍暂扣。

## 142 项首末班差异

按站位、方向和 4 个常规日期组拆分，涉及 45 个站位方向。前后两轮 168 张常规图的文件摘要一致。与北京地铁[首末车汇总](https://www.bjsubway.com/api/guanwang/v2/getTimeinfos)、[站点查询](https://www.bjsubway.com/station/index.html?type=sk)及相关线路运营方核对。查询日期和运行图的生效月份分开记录。

| 证据 | 数量 | 当前展示 |
| --- | ---: | --- |
| 站图和官方汇总一致，候选链缺对应上车位置 | 65 | 1 号线八通线 62 项，大兴机场线 3 项。列出公布时间和可试算时间 |
| 站图与候选一致，官方汇总另有时间 | 37 | 亦庄线 8 项、10 号线 6 项，昌平线、房山线、7、8、15 号线各 4 项，2 号线 2 项，大兴机场线 1 项。保留两种记录 |
| 有首末班汇总，未取得逐班站图 | 40 | 西郊线 10 个站位方向各 4 项，可对照官方首末班，不能据首末班推算中间车辆 |

复兴门西行工作日首班为 05:08，首个有可用交路的候选为 05:36。到苹果园的全程末班为 23:34，23:55 的区间车到古城。大兴机场进城周日的汇总为 23:30，站图与当前候选均止于 23:27。大兴新城当日往草桥的汇总为 23:42。[大兴机场线运营方说明](https://www.bjmoa.cn/stationList_346.html?sline=26)还说明了停止售检票时间。

[逐项边界证据](boundaries.jsonl) · [首末班页面示例](https://github.com/JackieWang61916/beijing_subway/blob/main/docs/screenshots/boundary-first-last.png)

## 暂扣的 24 组交路

| 线路 | 数量 | 复核结论 |
| --- | ---: | --- |
| 1 号线八通线 | 4 | 工作日四惠、四惠东出库车和两种日期组的复兴门始发记录，在起始站和古城有对应分钟。仍缺苹果园终点事件及乘客登乘范围 |
| 8 号线 | 18 | 海户屯与木樨园两组、金鱼胡同至王府井 16 组，均在两张对应站图找到相同分钟。没有秒级到发证明，不自动加时 |
| 22 号线 | 2 | 红庙工作日东行 16:16、19:25 的候选在燕郊等站仍缺对应分钟。节日图不能证明工作日时刻 |

[暂扣交路与事件 ID](withheld.jsonl) · [上游差异记录](https://github.com/Mick235711/Beijing-Subway-Tools/blob/705569eab08256541c5c5f72aeaadbcea949438c/docs/TODO.md)

[22 号线官方页面](https://www.bjmoa.cn/trainTimeList_363.html?sline=31)由 76 张增至 114 张，既有 76 张常规图 URL 和 SHA-256 一致。新增 38 张覆盖 20 站，与 [GitHub #41](https://github.com/Mick235711/Beijing-Subway-Tools/pull/41) 的节日增补核对，抽看红庙、潞源东、平谷的图头。只登记[节日图索引](holiday_panels.jsonl)，未把节日图直接套到周六、周日或指定自然日。

## 缺图的 46 个方向日期组

- 西郊线 20 组。站点详情和线路汇总两条官方路径均有首末班，已核对方向与数值。巴沟出城公布首班 05:25，候选为 05:30。
- 亦庄 T1 线 26 组。核对 14 站的公开详情及[北京市政府线路介绍](https://www.beijing.gov.cn/renwen/rwzyd/qxdw/lsychmqdd/jkqT1x/202309/t20230927_3268022.html)。荣昌东街的 96 号线路记录属于地铁亦庄线，不能移用。当前未获得 T1 逐班图或对应首末车表。

两线共 5,109 个候选上车位置。按 [缺图明细](missing_panels.jsonl) 分开标注来源，未用开源时刻冒充运营方发布的逐站时刻表。

## 末班回归与来源

同一批 440 个站点组共 193,160 个有向站对，按周一至周四、周五、周六和周日分别验证。默认、避开争议、每次多留两分钟、未知步行 15 分钟、分时估值、方向估值共 6 种条件。每种条件分别核对最晚可接续分钟和下一分钟，共 9,271,680 次。两种算法对照一致，切点和上版逐项相同。此结果不能保证实际运营可达。

- [338 条来源记录](receipts.jsonl)列出 URL、核对时间、文件 SHA-256 和使用限制。沿用[12 月站图指纹](https://github.com/JackieWang61916/beijing_subway/blob/main/data/sources/minute_review_2026-12-31/network_revalidation.jsonl)及[此前图档](https://github.com/JackieWang61916/beijing_subway/blob/main/data/sources/line15_2026-12-31/README.md)。
- [13 份逐线对照](revisions.jsonl)基于 Mick235711/Beijing-Subway-Tools 的[12 月提交](https://github.com/Mick235711/Beijing-Subway-Tools/tree/17a3c350518d4acc848331bf575179cbe836f035/data/beijing)和[1 月提交](https://github.com/Mick235711/Beijing-Subway-Tools/tree/705569eab08256541c5c5f72aeaadbcea949438c/data/beijing)。常规时刻列未变。上游日历表达有更新，22 号线新增独立节日组。保留 MIT 署名和许可，第三方数据许可另核。
- 另查 [MuNingWang 档案](https://github.com/MuNingWang/beijing-subway-timetables) 与 [Andy-transport 站表](https://github.com/Andy-transport/BJSubway-Station) 的最新提交，两者与上次固定提交相同。仅核对版本，不分发其数据。
- [验收摘要](summary.json) · [末班对照](checks.json) · [复核队列](https://github.com/JackieWang61916/beijing_subway/blob/main/data/sources/network_timetable_review_queue.md) · [复现说明](https://github.com/JackieWang61916/beijing_subway/blob/main/creativelog/2027-01-02-boundaries.md)

公开仓库只保留程序、摘要、截图及复核明细。原图、完整时刻包、接口响应与安装包限本地核查。
