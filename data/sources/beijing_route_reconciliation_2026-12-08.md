# 北京轨道交通区间核对（2026-12-08）

以 `data/normalized/beijing_rail_dataset.sqlite` 中的 `station_distance_links` 和 `distance_disagreements` 为基线。16 条端点未关联记录对应西郊线的 4 条站名别名记录和 14 号线的 12 条非客运点位记录。四惠相邻区间的 2 个有向分歧中，运营方单独确认了四惠至四惠东的 1714 米。以下核对结果录入同名 JSON，原始记录用于追溯。

## 14 号线非客运点位

京港地铁的上、下行首末班车时刻表均直接相邻列出十里河与北工大西门、大望路与金台路、将台与望京南。其站间距表另外保留各对相邻客运站之间的工程点位和两个方向的分段距离。 [京港地铁 14 号线时刻表](https://www.mtr.bj.cn/service/line/timetable/line-14.html) · [京港地铁 14 号线站间距表](https://www.mtr.bj.cn/service/line/distable/line-14.html)

| 点位 | 相邻客运站及原始分段距离（双向） | 原始行 | 客运状态依据 |
| --- | --- | --- | --- |
| 南八里庄 | 十里河—南八里庄 1147 米，南八里庄—北工大西门 1276 米 | 14号线 37–40 | 市交通委 2014 年工程通报为「拟取消」，现行 14 号线时刻表无该站。 [市交通委工程进展](https://jtw.beijing.gov.cn/xxgk/ndzdgz/201912/t20191210_1017760.html) |
| 红庙 | 大望路—红庙 708 米，红庙—金台路 894 米 | 14号线 47–50 | 2026 年建设计划推进 14 号线红庙站开通准备，12 月 7 日市重大项目办通报关联的 22 号线正在空载试运行，现行 14 号线客运时刻表无该站。 [北京市发改委建设计划](https://fgw.beijing.gov.cn/gzdt/fgzs/mtbdx/bzwlxw/202602/t20260204_4491224.htm) · [市重大项目办 12 月 7 日通报](https://zdb.beijing.gov.cn/dgxx/djgz/202612/t20261207_4973883.html) |
| 高家园 | 将台—高家园 1171 米，高家园—望京南 676 米 | 14号线 59–62 | 京港地铁将 14 号线高家园列为暂缓开通，该状态仅适用于 14 号线实例。 [京港地铁常见问题](https://www-uat.mtr.bj.cn/service/faq) |

按各方向原始行相加，三个乘客站间跨度分别为十里河—北工大西门 2423 米、大望路—金台路 1602 米、将台—望京南 1847 米。它们是同一张站间距表分段值之和。上下客和换乘节点沿用现行 14 号线运营站序。 [京港地铁 14 号线时刻表](https://www.mtr.bj.cn/service/line/timetable/line-14.html) · [京港地铁 14 号线站间距表](https://www.mtr.bj.cn/service/line/distable/line-14.html)

## 西郊线植物园站名

市交通委开通资料和京港地铁区间表使用「植物园」，位于香山与万安之间。北京市国资委发布的公交集团运营资料在标题使用「植物园站」，正文将同一项免刷出站安排明确用于「国家植物园站」。归一化到西郊线 `XJ:code:8923`（国家植物园）。 [市交通委开通资料](https://jtw.beijing.gov.cn/xxgk/xwfbh/201912/t20191209_1007565.html) · [京港地铁西郊线站间距表](https://www.mtr.bj.cn/service/line/distable/line-xijiao.html) · [北京市国资委公交集团运营资料](https://gzw.beijing.gov.cn/yggq/qydt/202503/t20250318_4036903.html)

| 原始行 | 对应有向区间 | 距离（米） |
| --- | --- | ---: |
| 西郊线 1 | 香山 → 国家植物园 | 983 |
| 西郊线 2 | 国家植物园 → 香山 | 1167 |
| 西郊线 3 | 国家植物园 → 万安 | 1917 |
| 西郊线 4 | 万安 → 国家植物园 | 1733 |

## 四惠与四惠东

京港地铁的分线表对同一站名组合各给两条有向记录。1 号线表第 43、44 行均为 1714 米，八通线表第 1、2 行均为 1715 米。市交通委确认两线贯通后采用新的跨线运营和站台安排。 [京港地铁 1 号线站间距表](https://www.mtr.bj.cn/service/line/distable/line-1.html) · [京港地铁八通线站间距表](https://www.mtr.bj.cn/service/line/distable/line-batong.html) · [市交通委贯通运营公告](https://jtw.beijing.gov.cn/xxgk/dtxx/202108/t20210826_2477439.html)

北京地铁运营方的合并站间距表按相邻站序刊列距离，四惠 → 四惠东明确列 1714 米，项目采用该方向的发布值。四惠东 → 四惠的 1714/1715 米仍待核验。合并表没有单列该方向，市重大项目办转载的工程报道还说明贯通后两个方向使用不同的道岔组合。 [北京地铁运营方合并站间距表](https://wenjuan.bjsubway.com/station/zjgls/) · [贯通工程报道](https://zdb.beijing.gov.cn/zdxmjs/kjyy/202503/t20250325_4043555.html)

## 昌平线补充区间

西土城与蓟门桥是昌平线相邻站，市发改委确认该段于 2024 年 12 月 15 日开通。北京地铁运营方明确发布西土城 → 蓟门桥 808 米。京港地铁站间距表止于西土城，已核对的运营方表未单列反向，因此反向区间仅登记运营相邻关系，距离留空。仓库 GitHub 快照中的 808 米可与前述正向官方事实交叉核对。 [北京市发改委通车资料](https://fgw.beijing.gov.cn/gzdt/fgzs/gzdt/202412/t20241218_3968202.htm) · [北京地铁昌平线站序](https://bjsubway.com/station/fwss/linecp/2023-02-02/605.html) · [北京地铁站间距表](https://wenjuan.bjsubway.com/station/zjgls/) · [京港地铁站间距表](https://www.mtr.bj.cn/service/line/distable/line-cangping.html)

## 环线与机场线回程

2 号线和 10 号线的原表明列站序首尾之间的两个方向。首都机场线原表按三元桥 → 3 号航站楼 → 2 号航站楼 → 三元桥列出机场段，回程仅使用已公布方向。

| 线路 | 有向区间 | 原始行 | 距离和来源 |
| --- | --- | --- | --- |
| 2 号线 | 车公庄 ↔ 西直门 | 2号线 1–2 | 双向各 909 米。 [京港地铁 2 号线站间距表](https://www.mtr.bj.cn/service/line/distable/line-2.html) |
| 10 号线 | 丰台站 ↔ 首经贸 | 10号线 67–68 | 双向各 1717 米。 [京港地铁 10 号线站间距表](https://www.mtr.bj.cn/service/line/distable/line-10.html) |
| 首都机场线 | 2 号航站楼 → 三元桥 | 首都机场线 7 | 20738 米。 [京港地铁首都机场线站间距表](https://www.mtr.bj.cn/service/line/distable/line-jichang.html) · [北京地铁站间距表](https://wenjuan.bjsubway.com/station/zjgls/) |

## 补充换乘

- 巴沟，10 号线 ↔ 西郊线。市交通委开通资料明确为非付费区出站换乘。 [市交通委开通资料](https://jtw.beijing.gov.cn/xxgk/xwfbh/201912/t20191209_1007565.html)
- 荣昌东街，亦庄线 ↔ 亦庄 T1 线。市交通委记录了过街天桥接驳，开通报道同时确认 T1 从站外刷卡进站及在荣昌东街与亦庄线换乘。 [市交通委工程资料](https://jtw.beijing.gov.cn/xxgk/dtxx/202005/t20200508_1892343.html) · [市重大项目办开通资料](https://zdb.beijing.gov.cn/zdxmjs/gdjtjs/202503/t20250328_4048602.html)
- 阎村东，燕房线 ↔ 房山线。市交通委开通资料确认同台换乘，市交管局转载工程报道记录该站按两个方向均可同台换乘设计。工程阶段报道使用「阎村北站」，开通资料使用「阎村东站」。 [市交通委开通资料](https://jtw.beijing.gov.cn/xxgk/xwfbh/201912/t20191209_1007565.html) · [市交管局转载工程报道](https://jtgl.beijing.gov.cn/jgj/jgxx/94246/mtlj/463145/index.html)

这些证据用于确认换乘拓扑。步行时间、跨付费区计费细节与来源再利用许可仍待核验。

## 2026-12 P0 换乘复核结论

本轮将四条边逐向登记到 `data/sources/network_timetable_review_queue.jsonl`。阎村东的房山线→燕房线和燕房线→房山线均有官方“同台换乘”描述，属性确认是 `in_station`。荣昌东街的亦庄线→亦庄 T1 线和反向边均有官方换乘描述，T1 站台位于地面道路隔离带并通过过街设施连接地铁，属性确认是 `out_of_station`。

这些资料确认方向与拓扑，不提供 2026 年 12 月的步行秒数。四条边继续保留 `unknown_assumption` 的时间状态，产品试算仍使用可调整的默认值，未把 3、3.5 或 5 分钟写入正式时刻包。
