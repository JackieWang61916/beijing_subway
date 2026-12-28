# 北京全网 P0 证据目录

本目录保留订正前的全网统计。9 号线双休日的后续核验、候选上车变化及新全网末班矩阵见[逐站复核](../line9_weekends_2026-12-27/README.md)。两版共用同一份冻结时刻底表。

核验日为 2026-12-27。时刻底表基准日为 2026-12-08。每个来源的采集时间、文件更新时间、适用的运行日期是三个不同概念。原图上的时、分不提供车次号和秒级到发定义。全部产物保持研究资格，未批准作为生产时刻包。

[核验方法和结果](../../../creativelog/2026-12-27-p0-verification.md) · [问题队列](../network_timetable_review_queue.md) · [末班实例](../last_train_reachability_matrix.md) · [许可台账](../licenses.yaml) · [公开文件摘要](../source_manifest_2026-12-27.jsonl)

## 如何追查一条结果

| 想核对的内容 | 先读 | 再按什么字段查 |
| --- | --- | --- |
| 一次官方查询和本地差值 | [路线对照](route_comparison.jsonl) | 用 `sourceKey` 查[主索引](receipts.jsonl)或[追加的 80 份查询](additional_queries.jsonl)。`candidateFirstEventIds` 对应候选乘车段的首事件，`candidateWalkRows` 对应换乘估值来源 |
| 一张站图 | [逐图清单](poster_inventory.jsonl) | 依 `key` 查 URL、SHA-256、线路、方向、日期、比对范围和异常样本。各线数量见[站图统计](poster_summary.json) |
| 某一站上车有风险 | [上车预警](boarding_gaps.jsonl)、[运营方内部口径冲突](boarding_disputes.jsonl) | 以 `node` 和 `firstEventId` 联合定位，不扩散到同一车次的所有车站。批量预警用 `firstEventIds` 表示 |
| 1 号线八通线的四条残缺交路 | [61 条原始事件索引](short_turn_events.jsonl) | 通过首事件、站点事件、站图键与图片哈希核对。终点缺失，`operatorTripId` 和 `passengerBoarding` 保持空值 |
| 8 号线的相邻站同分钟 | [旧图指纹](prior_images.jsonl)、[复核明细](../network_timetable_review_queue.jsonl) | 通过图像指纹关联两个车站。18 组均有结论，未补一分钟 |
| 房山线和 9 号线的跨线车 | [跨线标记](through_charts.jsonl) | 46 张图，每方向 23 个发车站位。起点、接续站和相邻站人工核对，其余标记按颜色与数字筛查，差异单独核看 |
| 14 号线红庙及 22 号线新增资料 | [补充图表](chart_checks.jsonl) | 时间与交路标记合并比对。冲突单列，两个有分歧的东行候选链均暂扣 |
| 首末班范围 | [差异明细](boundary_exceptions.jsonl) | 分别核对首车、全程末车、区间末车。日期 1、5、6、7 分别代表周一至周四、周五、周六、周日 |
| 换乘方向和耗时 | [有向边](transfers.jsonl)、[通道时段](transfer_windows.json)、[四个未取得步行时间的方向](../network_transfer_review_queue.jsonl) | `observedGapsSec` 是查询器分段累计秒差，`walkEstimateSec` 是参考估值，`measuredWalkSec` 才代表现场实测。未发布的时间保留空值 |
| 结果复算和版本变化 | [路线统计](summary.json)、[全站对末班](all_station_cutoffs.json)、[版本差异](diff.json) | 对照[本机包指纹](../local_package_manifest_2026-12-27.jsonl)。末班完整矩阵和 APK 仅保存在本地 |

主索引有 1,434 条记录，包含 506 份站点详情、86 份全线站序观测及 120 份分时段查询。另有 80 份分时段查询，合计 200 份。逐图清单与主索引有交集，不能相加作为独立样本数量。方向和站位用线路 ID 区分，同名站点不会自动获得双向换乘权限。

## 运营资料

- [北京地铁官方地图及路线规划](https://map.bjsubway.com/)、[站序](https://map.bjsubway.com/subwaymap/beijing.xml)、[首末车](https://www.bjsubway.com/station/smcsj/)、[首末车汇总接口](https://www.bjsubway.com/api/guanwang/v2/getTimeinfos)及[线路车站目录](https://www.bjsubway.com/api/guanwang/v2/lineStations)。方向、日期组及各站原图地址保留在索引中。旧[换乘参数表](https://map.bjsubway.com/subwaymap/interchange.xml?v=20261225)使用历史线路编号，剔除一八贯通前的 4 个方向，余下 116 个方向中仅 5 个与当前规划秒差相符。只保留比对结论。
- [22 号线开通与换乘](https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202612/t20261225_5016693.html)、[运河商务区更名](https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202612/t20261227_5021049.html)、[京港地铁红庙站](https://www.mtr.bj.cn/service/line/station/6b2e908493f3ea559525d4a0.html)和[22 号线逐站图](https://www.bjmoa.cn/trainTimeList_363.html?sline=31)是此次增量的依据。
- 北京轨道运营的[19 号线](https://www.bjmoa.cn/stationList_346.html?sline=16)、[燕房线](https://www.bjmoa.cn/stationList_346.html?sline=24)、[大兴机场线](https://www.bjmoa.cn/stationList_346.html?sline=26)及[22 号线](https://www.bjmoa.cn/stationList_346.html?sline=31)分别用于核对入闸提示、换乘开放方向和周日延时。阎村东双休日须同时查看[本站图](https://www.bii.com.cn/file/2026/10/16/1792125881252.jpg)和[紫草坞图](https://www.bii.com.cn/file/2026/09/15/1789442802113.jpg)。大兴机场站另见[工作日图](https://www.bii.com.cn/file/2026/10/12/1791795712580.jpg)和[双休日图](https://www.bii.com.cn/file/2026/10/12/1791795697303.jpg)。
- [工作日跨线运行说明](https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202301/t20230118_2903203.html)用于解释郭公庄直通规则。历史公告中的班次数没有直接套用到本月。当前按图中的交路标记、原始事件及衔接站分钟复核。
- [苹果园换乘](https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202605/t20260516_4653696.html)、[环球度假区共用站厅](https://gzw.beijing.gov.cn/yggq/qydt/202107/t20210726_2448862.html)、[北新桥](https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202112/t20211231_2579335.html)、[木樨地的站内换乘限制](https://www.mtr.bj.cn/service/line/station/63af74f69088860a952a7952.html)、[阎村东同台换乘](https://www.bjmoa.cn/newsInfo_7278.html)及[荣昌东街天桥](https://kfqgw.beijing.gov.cn/zwgkkfq/ztzl/cxfbqdkfq/xwfbt/wqxwhg/202104/t20210425_2370752.html)分别用于核对站内、出站及站厅条件。历史距离或耗时说明不作当月逐方向实测。
- [亦庄 T1 线建设与换乘资料](https://jtw.beijing.gov.cn/xxgk/dtxx/202005/t20200508_1892343.html)用于确认换乘关系。当前北京地铁首末车接口缺少其 26 个发车方向，未用第三方首末班补为官方值。

## 开源版本及限制

- [Mick235711/Beijing-Subway-Tools 底表版本](https://github.com/Mick235711/Beijing-Subway-Tools/tree/629ce448f5b749e6d7e318af3cb57ec705a4402e)与[12 月 26 日对照版本](https://github.com/Mick235711/Beijing-Subway-Tools/tree/2094b51c96880e24ba1ceaca97dad3a79d23bb65)。[逐线文件指纹](peer_versions.jsonl)记录各文件自行声明的日期。[版本汇总](peer_summary.json)与[差异指纹](peer_differences.jsonl)只比直接列出的分钟序列，不把派生终点视作独立证据。项目采用 [MIT 许可](https://github.com/Mick235711/Beijing-Subway-Tools/blob/2094b51c96880e24ba1ceaca97dad3a79d23bb65/LICENSE)，版权声明随[应用署名文件](../../../apps/mobile/assets/credits.txt)保留。上游引用的第三方资料单独审查。
- [MuNingWang/beijing-subway-timetables 十月快照](https://github.com/MuNingWang/beijing-subway-timetables/tree/974a979d8a522cb657be9c8c17796030d075fd3b)。处理文件 SHA-256 为 `10bf450374a3801ef8740079cbbc29911247124781b42982090680aa1c2f94aa`。1,440 张北京地铁站图中，1,254 张同地址同指纹，181 张同地址不同指纹，5 张未匹配到原地址。只对照图片指纹，未用旧 OCR 修改时刻。再发布许可待核验。

站图比对采用数字提取、交路标记识别、分栏合并和差异抽读。图表识别时使用候选表辅助确定小时范围和版面，有些方向利用序列匹配定位。序列一致仅说明在该口径下对齐。原图人工核对集中在差异行、跨线交接和首末边界。图表清单作为冻结复核输入，脚本可重验原文件、摘要、版本和关联关系，不会自动重新识别全部图片。

运营方原文、完整逐站表和实验数据库未随源码分发。许可状态见 [licenses.yaml](../licenses.yaml)。即便多份页面内容相同，也不视为独立的车次身份或实测记录。
