# P0 全网时刻与换乘复核队列

[2027 年 1 月 2 日专项](boundaries_2027-01-02/README.md)按服务日对照 142 项首末班边界。65 项站图与汇总相符但缺可接续证据，37 项站图与汇总有差异，40 项只有汇总。
24 组交路继续暂扣。46 个缺图方向日期组中，西郊线 20 组有官方首末班，亦庄 T1 线 26 组尚无对应官方站表。22 号线另有 38 张节日图单列。
JSONL 中的 boundaryReview.ids 对应专项明细，每个位置仅计一次。

[15 号线与四条换乘方向专项](line15_2026-12-31/README.md)复查 96 条候选链的 192 个上车位置。80 处无相容旧图印次，112 处仅有时间相近的印次。均保留预警，未改时。
望京西西行两种日期组的首班另有 05:06 与 05:07 的冲突。四条换乘实测用时继续留空，荣昌东街仅提供地铁转 T1 的可选估值对照。

2026 年 12 月 31 日复核。原 33 处预警有 27 处得到发车分钟依据，另联动修正天宫院 1 处。13 号线西直门 6 个边界保留预警。
核对 414 个跨线色标后，房山线与 9 号线工作日恢复 3 组贯通试算，双向共 18 组。2 号线 645 条接续保留推定，46 班独立起始未强行接续。
4 号线工作日安河桥北 20:13 仅试算至公益西桥。全网另有 244 个候选上车分钟待核对，开启避开争议可跳过相应站位。
阎村东和荣昌东街共 4 个方向仍缺实测步行时间。另有 5 条开源站外连接单列。跨年夜加车公告不套用到常规日期组。
[查看逐站核验、换乘对照及验收限制](minute_review_2026-12-31/README.md)

13 号线和首都机场线 411 处差异已核对。西直门东行采用 269 个非边界发车分钟，6 个边界仍预警。机场线进城采用 136 个发车分钟，出城终点不变。龙泽西行 05:58 始发色标另列两项。[按站位查看复核依据](line13_airport_2026-12-29/README.md)

10 号线 7 张差异图已复核。十里河双休日内环按 06:11 试算，两张跨行图沿用原值，另五个额外印次暂扣。三处终点色标保留上车提示。按四个方向与日期组合汇总 911 条推定接续，逐条结果见[专项台账](line10_2026-12-29/README.md)。

9 号线双休日已复核 24 个站位，按独立的站图发车分钟试算。事件列保留历史编号，工作日跨线另按站图核验。[逐站结果](line9_weekends_2026-12-27/README.md)

共 254 个复核项。日期编号 1、5、6、7 对应周一至周四、周五、周六、周日。
保留原始事件与来源指纹。站点边界汇总没有单一车次 ID，具体差值见同名 JSONL。规划累计秒差不作为步行秒数。
8 号线 18 组原图均可见同一分钟。服务分钟 1401 对应 23:21。1 号线 38 条完整链恢复，缺派生终点的 4 条仍暂扣。
22 号线 2 条工作日东行链与逐站图冲突，整链暂扣。首末车不同口径或资料缺失另列复核。
燕房线阎村东双休日站图 22:19 与汇总 22:30 不一致。仅在该站上车时提示风险，见[排除争议班次后的末班复算](last_train_reachability_matrix.md)。

站图项按图片计数，可与同站的首末班、直通或暂扣项重叠。事件列给出受影响候选链的首事件编号。原始证据见[逐图指纹](p0_2026-12-27/poster_inventory.jsonl)。

| ID | 线路 | 方向 | 日期组 | 车站 | 问题 | 事件 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| p0-l1-bt-001 | L1-BT | 西行 | 双休日 | 复兴门 → 苹果园 | short_or_partial_route_station_count | 47123 … 42072（10 项） | withheld_missing_terminal_event |
| p0-l1-bt-002 | L1-BT | 西行 | 工作日 | 四惠东 → 苹果园 | short_or_partial_route_station_count | 44342 … 42252（21 项） | withheld_missing_terminal_event |
| p0-l1-bt-003 | L1-BT | 西行 | 工作日 | 四惠 → 苹果园 | short_or_partial_route_station_count | 43316 … 42251（20 项） | withheld_missing_terminal_event |
| p0-l1-bt-004 | L1-BT | 西行 | 工作日 | 复兴门 → 苹果园 | short_or_partial_route_station_count | 47337 … 42250（10 项） | withheld_missing_terminal_event |
| p0-l8-005 | L8 | 北行 | 工作日 | 海户屯 → 木樨园 | adjacent_station_same_minute | 355069, 350608 | withheld_confirmed_minute_no_seconds |
| p0-l8-006 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361183, 357344 | withheld_confirmed_minute_no_seconds |
| p0-l8-007 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361187, 357348 | withheld_confirmed_minute_no_seconds |
| p0-l8-008 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361191, 357352 | withheld_confirmed_minute_no_seconds |
| p0-l8-009 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361195, 357356 | withheld_confirmed_minute_no_seconds |
| p0-l8-010 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361199, 357360 | withheld_confirmed_minute_no_seconds |
| p0-l8-011 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361203, 357364 | withheld_confirmed_minute_no_seconds |
| p0-l8-012 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361207, 357368 | withheld_confirmed_minute_no_seconds |
| p0-l8-013 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361211, 357372 | withheld_confirmed_minute_no_seconds |
| p0-l8-014 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361215, 357376 | withheld_confirmed_minute_no_seconds |
| p0-l8-015 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361219, 357380 | withheld_confirmed_minute_no_seconds |
| p0-l8-016 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361223, 357384 | withheld_confirmed_minute_no_seconds |
| p0-l8-017 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361227, 357388 | withheld_confirmed_minute_no_seconds |
| p0-l8-018 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361231, 357392 | withheld_confirmed_minute_no_seconds |
| p0-l8-019 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361235, 357396 | withheld_confirmed_minute_no_seconds |
| p0-l8-020 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361239, 357400 | withheld_confirmed_minute_no_seconds |
| p0-l8-021 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361313, 357474 | withheld_confirmed_minute_no_seconds |
| p0-l8-022 | L8 | 南行 | 工作日 | 木樨园 → 海户屯 | adjacent_station_same_minute | 351102, 355563 | withheld_confirmed_minute_no_seconds |
| p0-transfer-023 | FS↔YF | 房山线→燕房线 | 全日期组 | 阎村东 → 阎村东 | transfer_direction_and_type | — | verified_topology_withheld_time |
| p0-transfer-024 | YF↔FS | 燕房线→房山线 | 全日期组 | 阎村东 → 阎村东 | transfer_direction_and_type | — | verified_topology_withheld_time |
| p0-transfer-025 | YZ↔YZ-T1 | 亦庄线→亦庄T1线 | 全日期组 | 荣昌东街 → 荣昌东街 | transfer_direction_and_type | — | verified_topology_withheld_time |
| p0-transfer-026 | YZ-T1↔YZ | 亦庄T1线→亦庄线 | 全日期组 | 荣昌东街 → 荣昌东街 | transfer_direction_and_type | — | verified_topology_withheld_time |
| p0-l22-027 | L22 | 东行 | 工作日 | 红庙 → 平谷 | official_chart_conflict | 2000096 … 2008915（20 项） | withheld_official_image_disagreement |
| p0-l22-028 | L22 | 东行 | 工作日 | 红庙 → 平谷 | official_chart_conflict | 2000132 … 2008932（20 项） | withheld_official_image_disagreement |
| p0-through-364550 | L9→FS | 南行→出城 | 工作日 | 丰台东大街 → 阎村东 | through_station_minute_conflict | 369912 … 27309（3 项） | restored_poster_through_candidate |
| p0-through-370684 | L9→FS | 南行→出城 | 工作日 | 白堆子 → 阎村东 | through_station_minute_conflict | 369918 … 27317（3 项） | restored_poster_through_candidate |
| p0-through-366092 | L9→FS | 南行→出城 | 工作日 | 丰台科技园 → 阎村东 | through_station_minute_conflict | 369922 … 27322（3 项） | restored_poster_through_candidate |
| p0-boarding-383976 | YF | 出城 | 双休日 | 阎村东 → 燕山 | official_boarding_dispute | 383976 | warning_candidate_only |
| p0-boundary-001 | CP | 进城 | 1,5,6,7 | 昌平西山口 → 蓟门桥 | station_boundary_discrepancy | 8924 … 8768（4 项） | confirmed_station_boundary |
| p0-boundary-002 | CP | 出城 | 1,5,6,7 | 清河站 → 昌平西山口 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-003 | DAE | 进城 | 1,5,6,7 | 大兴机场 → 草桥 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-004 | FS | 进城 | 1,5,6,7 | 阎村东 → 东管头南 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-005 | L1-BT | 西行 | 1,5,6,7 | 万寿路 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-006 | L1-BT | 西行 | 1,5 | 东单 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-007 | L1-BT | 西行 | 1,5,6,7 | 五棵松 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-008 | L1-BT | 西行 | 1,5,6,7 | 八宝山 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-009 | L1-BT | 西行 | 1,5,6,7 | 公主坟 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-010 | L1-BT | 西行 | 1,5,6,7 | 军事博物馆 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-011 | L1-BT | 西行 | 1,5,6,7 | 南礼士路 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-012 | L1-BT | 西行 | 1,5,6,7 | 古城 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-013 | L1-BT | 西行 | 1,5 | 四惠 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-014 | L1-BT | 西行 | 1,5 | 四惠东 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-015 | L1-BT | 西行 | 1,5 | 国贸 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-016 | L1-BT | 西行 | 1,5,6,7 | 复兴门 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-017 | L1-BT | 西行 | 1,5 | 大望路 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-018 | L1-BT | 西行 | 1,5 | 天安门东 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-019 | L1-BT | 西行 | 1,5 | 天安门西 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-020 | L1-BT | 西行 | 1,5 | 建国门 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-021 | L1-BT | 西行 | 1,5,6,7 | 木樨地 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-022 | L1-BT | 西行 | 1,5 | 永安里 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-023 | L1-BT | 西行 | 1,5,6,7 | 玉泉路 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-024 | L1-BT | 西行 | 1,5 | 王府井 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-025 | L1-BT | 西行 | 1,5 | 西单 → 苹果园 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-026 | L10 | 外环 | 工作日 | 火器营 → 车道沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-027 | L10 | 内环 | 工作日 | 首经贸 → 巴沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-028 | L10 | 外环 | 工作日 | 首经贸 → 车道沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-029 | L15 | 西行 | 1,5,6,7 | 望京西 → 清华东路西口 | station_boundary_discrepancy | 171185, 171026 | warn_earlier_first_summary |
| p0-boundary-030 | L2 | 内环 | 1,5 | 北京站 → 积水潭 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-031 | L2 | 内环 | 1,5 | 西直门 → 积水潭 | station_boundary_discrepancy | 213022 | confirmed_station_boundary |
| p0-boundary-032 | L7 | 东行 | 1,5,6,7 | 群芳 → 环球度假区 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-033 | L8 | 北行 | 1,5,6,7 | 中国美术馆 → 朱辛庄 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-034 | XJ | 出城 | 1,5,6,7 | 万安 → 香山 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-035 | XJ | 进城 | 1,5,6,7 | 万安 → 巴沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-036 | XJ | 出城 | 1,5,6,7 | 国家植物园 → 香山 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-037 | XJ | 进城 | 1,5,6,7 | 国家植物园 → 巴沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-038 | XJ | 出城 | 1,5,6,7 | 巴沟 → 香山 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-039 | XJ | 出城 | 1,5,6,7 | 茶棚 → 香山 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-040 | XJ | 进城 | 1,5,6,7 | 茶棚 → 巴沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-041 | XJ | 出城 | 1,5,6,7 | 颐和园西门 → 香山 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-042 | XJ | 进城 | 1,5,6,7 | 颐和园西门 → 巴沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-043 | XJ | 进城 | 1,5,6,7 | 香山 → 巴沟 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-044 | YZ | 进城 | 1,5 | 万源街 → 宋家庄 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-045 | YZ | 进城 | 1,5 | 旧宫 → 宋家庄 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-046 | YZ | 进城 | 1,5 | 次渠 → 宋家庄 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-047 | YZ | 进城 | 1,5 | 荣京东街 → 宋家庄 | station_boundary_discrepancy | — | withheld_boundary_difference |
| p0-boundary-048 | YZ-T1 | 东北行 | 1,5,6,7 | 九号村 → 九号村 | missing_public_boundary | — | source_missing |
| p0-boundary-049 | YZ-T1 | 西南行 | 1,5,6,7 | 九号村 → 九号村 | missing_public_boundary | — | source_missing |
| p0-boundary-050 | YZ-T1 | 东北行 | 1,5,6,7 | 亦创会展中心 → 亦创会展中心 | missing_public_boundary | — | source_missing |
| p0-boundary-051 | YZ-T1 | 西南行 | 1,5,6,7 | 亦创会展中心 → 亦创会展中心 | missing_public_boundary | — | source_missing |
| p0-boundary-052 | YZ-T1 | 东北行 | 1,5,6,7 | 亦庄同仁 → 亦庄同仁 | missing_public_boundary | — | source_missing |
| p0-boundary-053 | YZ-T1 | 西南行 | 1,5,6,7 | 亦庄同仁 → 亦庄同仁 | missing_public_boundary | — | source_missing |
| p0-boundary-054 | YZ-T1 | 东北行 | 1,5,6,7 | 四海庄 → 四海庄 | missing_public_boundary | — | source_missing |
| p0-boundary-055 | YZ-T1 | 西南行 | 1,5,6,7 | 四海庄 → 四海庄 | missing_public_boundary | — | source_missing |
| p0-boundary-056 | YZ-T1 | 东北行 | 1,5,6,7 | 太和桥北 → 太和桥北 | missing_public_boundary | — | source_missing |
| p0-boundary-057 | YZ-T1 | 西南行 | 1,5,6,7 | 太和桥北 → 太和桥北 | missing_public_boundary | — | source_missing |
| p0-boundary-058 | YZ-T1 | 西南行 | 1,5,6,7 | 定海园 → 定海园 | missing_public_boundary | — | source_missing |
| p0-boundary-059 | YZ-T1 | 东北行 | 1,5,6,7 | 定海园西 → 定海园西 | missing_public_boundary | — | source_missing |
| p0-boundary-060 | YZ-T1 | 西南行 | 1,5,6,7 | 定海园西 → 定海园西 | missing_public_boundary | — | source_missing |
| p0-boundary-061 | YZ-T1 | 东北行 | 1,5,6,7 | 屈庄 → 屈庄 | missing_public_boundary | — | source_missing |
| p0-boundary-062 | YZ-T1 | 东北行 | 1,5,6,7 | 泰河路 → 泰河路 | missing_public_boundary | — | source_missing |
| p0-boundary-063 | YZ-T1 | 西南行 | 1,5,6,7 | 泰河路 → 泰河路 | missing_public_boundary | — | source_missing |
| p0-boundary-064 | YZ-T1 | 东北行 | 1,5,6,7 | 瑞合庄 → 瑞合庄 | missing_public_boundary | — | source_missing |
| p0-boundary-065 | YZ-T1 | 西南行 | 1,5,6,7 | 瑞合庄 → 瑞合庄 | missing_public_boundary | — | source_missing |
| p0-boundary-066 | YZ-T1 | 东北行 | 1,5,6,7 | 经海一路 → 经海一路 | missing_public_boundary | — | source_missing |
| p0-boundary-067 | YZ-T1 | 西南行 | 1,5,6,7 | 经海一路 → 经海一路 | missing_public_boundary | — | source_missing |
| p0-boundary-068 | YZ-T1 | 东北行 | 1,5,6,7 | 荣昌东街 → 荣昌东街 | missing_public_boundary | — | source_missing |
| p0-boundary-069 | YZ-T1 | 西南行 | 1,5,6,7 | 荣昌东街 → 荣昌东街 | missing_public_boundary | — | source_missing |
| p0-boundary-070 | YZ-T1 | 东北行 | 1,5,6,7 | 融兴街 → 融兴街 | missing_public_boundary | — | source_missing |
| p0-boundary-071 | YZ-T1 | 西南行 | 1,5,6,7 | 融兴街 → 融兴街 | missing_public_boundary | — | source_missing |
| p0-boundary-072 | YZ-T1 | 东北行 | 1,5,6,7 | 鹿圈东 → 鹿圈东 | missing_public_boundary | — | source_missing |
| p0-boundary-073 | YZ-T1 | 西南行 | 1,5,6,7 | 鹿圈东 → 鹿圈东 | missing_public_boundary | — | source_missing |
| p0-poster-1150 | L7 | 东行 | 双休日 | 郎辛庄 → 郎辛庄 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1155 | L7 | 东行 | 双休日 | 双合 → 双合 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1158 | L7 | 东行 | 双休日 | 湾子 → 湾子 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1165 | L10 | 内环 | 工作日 | 火器营 → 火器营 | poster_sequence_difference | — | extra_print_withheld |
| p0-poster-1206 | L2 | 内环 | 双休日 | 北京站 → 北京站 | poster_sequence_difference | 212878 | reviewed_departure_minutes |
| p0-poster-1270 | L9 | 南行 | 双休日 | 白堆子 → 白堆子 | poster_sequence_difference | 369617 … 369749（8 项） | verified_weekend_station_minutes |
| p0-poster-1271 | L9 | 南行 | 双休日 | 白石桥南 → 白石桥南 | poster_sequence_difference | 369613 … 369754（11 项） | verified_weekend_station_minutes |
| p0-poster-1272 | L9 | 南行 | 双休日 | 北京西站 → 北京西站 | poster_sequence_difference | 369613 … 369752（7 项） | verified_weekend_station_minutes |
| p0-poster-1273 | L9 | 南行 | 双休日 | 丰台东大街 → 丰台东大街 | poster_sequence_difference | 369609 … 369756（16 项） | verified_weekend_station_minutes |
| p0-poster-1274 | L9 | 南行 | 双休日 | 丰台科技园 → 丰台科技园 | poster_sequence_difference | 369609 … 369756（16 项） | verified_weekend_station_minutes |
| p0-poster-1275 | L9 | 南行 | 双休日 | 丰台南路 → 丰台南路 | poster_sequence_difference | 369608 … 369754（134 项） | verified_weekend_station_minutes |
| p0-poster-1276 | L9 | 北行 | 双休日 | 丰台南路 → 丰台南路 | poster_sequence_difference | 372295 … 372426（8 项） | verified_weekend_station_minutes |
| p0-poster-1277 | L9 | 南行 | 双休日 | 国家图书馆 → 国家图书馆 | poster_sequence_difference | 369613 … 369754（5 项） | verified_weekend_station_minutes |
| p0-poster-1278 | L9 | 南行 | 双休日 | 军事博物馆 → 军事博物馆 | poster_sequence_difference | 369613 … 369754（11 项） | verified_weekend_station_minutes |
| p0-poster-1279 | L9 | 北行 | 双休日 | 军事博物馆 → 军事博物馆 | poster_sequence_difference | 372289 … 372437（148 项） | verified_weekend_station_minutes |
| p0-poster-1280 | L9 | 南行 | 双休日 | 科怡路 → 科怡路 | poster_sequence_difference | 369608 … 369756（138 项） | verified_weekend_station_minutes |
| p0-poster-1281 | L9 | 南行 | 双休日 | 六里桥东 → 六里桥东 | poster_sequence_difference | 369608 … 369756（115 项） | verified_weekend_station_minutes |
| p0-poster-1282 | L9 | 南行 | 双休日 | 六里桥 → 六里桥 | poster_sequence_difference | 369608 … 369754（134 项） | verified_weekend_station_minutes |
| p0-poster-1283 | L9 | 南行 | 双休日 | 七里庄 → 七里庄 | poster_sequence_difference | 369608 … 369754（135 项） | verified_weekend_station_minutes |
| p0-poster-1364 | CP | 出城 | 工作日 | 朱辛庄 → 朱辛庄 | poster_sequence_difference | 14833 | reviewed_departure_minutes |
| p0-poster-1389 | L10 | 内环 | 工作日 | 双井 → 双井 | poster_sequence_difference | — | extra_print_withheld |
| p0-poster-1399 | L8 | 南行 | 双休日 | 朱辛庄 → 朱辛庄 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1527 | CP | 进城 | 工作日 | 昌平西山口 → 昌平西山口 | poster_sequence_difference | 8811 … 8929（3 项） | reviewed_departure_minutes |
| p0-poster-1528 | CP | 进城 | 双休日 | 昌平西山口 → 昌平西山口 | poster_sequence_difference | 8763, 8768 | reviewed_departure_minutes |
| p0-poster-1530 | CP | 进城 | 工作日 | 昌平东关 → 昌平东关 | poster_sequence_difference | 8811 | reviewed_departure_minutes |
| p0-poster-1550 | CP | 进城 | 双休日 | 十三陵景区 → 十三陵景区 | poster_sequence_difference | 8679 | reviewed_departure_minutes |
| p0-poster-1557 | CP | 进城 | 工作日 | 学知园 → 学知园 | poster_sequence_difference | 8784 | reviewed_departure_minutes |
| p0-poster-1566 | L10 | 外环 | 工作日 | 丰台站 → 丰台站 | poster_sequence_difference | — | row_wrap_confirmed |
| p0-poster-1690 | L8 | 南行 | 工作日 | 大红门 → 大红门 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1691 | L8 | 北行 | 工作日 | 大红门 → 大红门 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1692 | L8 | 南行 | 双休日 | 大红门 → 大红门 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1693 | L8 | 北行 | 双休日 | 大红门 → 大红门 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1715 | L6 | 西行 | 工作日 | 常营 → 常营 | dwell_supplement_scope | 303086 … 303845（15 项） | warn_unmatched_boarding |
| p0-poster-1717 | L6 | 东行 | 工作日 | 常营 → 常营 | dwell_supplement_scope | 315737 … 315825（6 项） | warn_unmatched_boarding |
| p0-poster-1721 | L6 | 西行 | 工作日 | 朝阳门 → 朝阳门 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1726 | L6 | 西行 | 工作日 | 车公庄 → 车公庄 | poster_sequence_difference | 303838, 303839 | reviewed_departure_minutes |
| p0-poster-1744 | L6 | 东行 | 双休日 | 东大桥 → 东大桥 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-1863 | L15 | 西行 | 双休日 | 望京西 → 望京西 | poster_sequence_difference | 157537 … 157627（48 项） | warn_unmatched_boarding |
| p0-poster-1864 | L15 | 西行 | 双休日 | 奥林匹克公园 → 奥林匹克公园 | poster_sequence_difference | 157537 … 157627（48 项） | warn_unmatched_boarding |
| p0-poster-2018 | CAE | 进城 | 星期五 | 三元桥 → 三元桥 | poster_sequence_difference | 629 … 693（36 项） | adopted_station_minutes |
| p0-poster-2019 | CAE | 进城 | 星期五 | 2号航站楼 → 2号航站楼 | poster_sequence_difference | 629 … 693（36 项） | adopted_station_minutes |
| p0-poster-2060 | L10 | 内环 | 双休日 | 十里河 → 十里河 | poster_sequence_difference | 102445 | candidate_minute |
| p0-poster-2073 | CAE | 进城 | 平常日 | 2号航站楼 → 2号航站楼 | poster_sequence_difference | 541 … 602（32 项） | adopted_station_minutes |
| p0-poster-2074 | CAE | 进城 | 平常日 | 三元桥 → 三元桥 | poster_sequence_difference | 541 … 602（32 项） | adopted_station_minutes |
| p0-poster-2182 | L1-BT | 西行 | 双休日 | 管庄 → 管庄 | poster_sequence_difference | 53581 | reviewed_departure_minutes |
| p0-poster-2212 | L1-BT | 西行 | 双休日 | 通州北苑 → 通州北苑 | poster_sequence_difference | 53617 | reviewed_departure_minutes |
| p0-poster-2222 | L6 | 东行 | 工作日 | 通运门 → 通运门 | dwell_supplement_scope | 315742 … 315748（3 项） | warn_unmatched_boarding |
| p0-poster-288 | L9 | 北行 | 双休日 | 郭公庄 → 郭公庄 | poster_sequence_difference | 372296 … 372431（21 项） | verified_weekend_station_minutes |
| p0-poster-321 | L9 | 北行 | 双休日 | 科怡路 → 科怡路 | poster_sequence_difference | 372295 … 372435（9 项） | verified_weekend_station_minutes |
| p0-poster-339 | L10 | 外环 | 工作日 | 长春桥 → 长春桥 | poster_sequence_difference | — | extra_print_withheld |
| p0-poster-343 | L15 | 东行 | 工作日 | 崔各庄 → 崔各庄 | poster_sequence_difference | 168090 | reviewed_departure_minutes |
| p0-poster-436 | L9 | 北行 | 双休日 | 白堆子 → 白堆子 | poster_sequence_difference | 372289 … 372437（146 项） | verified_weekend_station_minutes |
| p0-poster-477 | L9 | 北行 | 双休日 | 白石桥南 → 白石桥南 | poster_sequence_difference | 372289 … 372437（148 项） | verified_weekend_station_minutes |
| p0-poster-481 | YZ | 出城 | 工作日 | 宋家庄 → 宋家庄 | poster_sequence_difference | 388403 | reviewed_departure_minutes |
| p0-poster-486 | L15 | 东行 | 双休日 | 奥林匹克公园 → 奥林匹克公园 | poster_sequence_difference | 167841 … 167930（48 项） | warn_unmatched_boarding |
| p0-poster-490 | L9 | 北行 | 双休日 | 六里桥 → 六里桥 | poster_sequence_difference | 372295 … 372431（18 项） | verified_weekend_station_minutes |
| p0-poster-494 | L10 | 外环 | 工作日 | 团结湖 → 团结湖 | poster_sequence_difference | — | row_wrap_confirmed |
| p0-poster-497 | L2 | 外环 | 双休日 | 北京站 → 北京站 | poster_sequence_difference | 213229 | reviewed_departure_minutes |
| p0-poster-514 | L13 | 东行 | 工作日 | 西直门 → 西直门 | poster_sequence_difference | 131323 … 131536（144 项） | held_published_boundaries |
| p0-poster-535 | L15 | 东行 | 双休日 | 望京西 → 望京西 | poster_sequence_difference | 167841 … 167930（48 项） | warn_unmatched_boarding |
| p0-poster-545 | L2 | 外环 | 双休日 | 崇文门 → 崇文门 | poster_sequence_difference | 219617, 219618 | reviewed_departure_minutes |
| p0-poster-580 | L7 | 西行 | 双休日 | 菜市口 → 菜市口 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-586 | L9 | 北行 | 双休日 | 六里桥东 → 六里桥东 | poster_sequence_difference | 372295 … 372435（10 项） | verified_weekend_station_minutes |
| p0-poster-587 | L9 | 北行 | 双休日 | 丰台科技园 → 丰台科技园 | poster_sequence_difference | 372295 … 372435（19 项） | verified_weekend_station_minutes |
| p0-poster-59 | L7 | 西行 | 双休日 | 万盛东 → 万盛东 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-595 | L7 | 西行 | 双休日 | 南楼梓庄 → 南楼梓庄 | poster_sequence_difference | 329547 | warn_unmatched_boarding |
| p0-poster-620 | L10 | 内环 | 工作日 | 惠新西街南口 → 惠新西街南口 | poster_sequence_difference | — | extra_print_withheld |
| p0-poster-659 | L9 | 北行 | 双休日 | 七里庄 → 七里庄 | poster_sequence_difference | 372296 … 372431（17 项） | verified_weekend_station_minutes |
| p0-poster-675 | L9 | 北行 | 双休日 | 丰台东大街 → 丰台东大街 | poster_sequence_difference | 372295 … 372435（19 项） | verified_weekend_station_minutes |
| p0-poster-732 | L9 | 北行 | 双休日 | 北京西站 → 北京西站 | poster_sequence_difference | 372289 … 372436（121 项） | verified_weekend_station_minutes |
| p0-poster-80 | L13 | 东行 | 双休日 | 西直门 → 西直门 | poster_sequence_difference | 131186 … 131322（131 项） | held_published_boundaries |
| p0-poster-800 | L9 | 南行 | 工作日 | 白堆子 → 白堆子 | poster_sequence_difference | 369918 | reviewed_departure_minutes |
| p0-poster-836 | L9 | 南行 | 工作日 | 丰台东大街 → 丰台东大街 | poster_sequence_difference | 369912 | reviewed_departure_minutes |
| p0-poster-844 | L2 | 内环 | 工作日 | 西直门 → 西直门 | poster_sequence_difference | 213022 | reviewed_departure_minutes |
| p0-poster-856 | L9 | 南行 | 工作日 | 丰台科技园 → 丰台科技园 | poster_sequence_difference | 369922 | reviewed_departure_minutes |
| p0-poster-86 | L2 | 外环 | 双休日 | 东四十条 → 东四十条 | poster_sequence_difference | 219617 | reviewed_departure_minutes |
| p0-poster-m24-31 | YF | 出城 | 双休日 | 阎村东 → 阎村东 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m26-6 | DAE | 进城 | 双休日及周日加开 | 大兴机场 → 大兴机场 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m26-7 | DAE | 进城 | 工作日 | 大兴机场 → 大兴机场 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-42 | L22 | 东行 | 工作日 | 燕郊 → 燕郊 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-46 | L22 | 东行 | 工作日 | 神威大街 → 神威大街 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-50 | L22 | 东行 | 工作日 | 潮白大街 → 潮白大街 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-54 | L22 | 东行 | 工作日 | 高楼 → 高楼 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-58 | L22 | 东行 | 工作日 | 齐心庄 → 齐心庄 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-62 | L22 | 东行 | 工作日 | 马坊物流港 → 马坊物流港 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-66 | L22 | 东行 | 工作日 | 马昌营 → 马昌营 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-m31-70 | L22 | 东行 | 工作日 | 国农港 → 国农港 | poster_sequence_difference | — | withheld_clock_update |
| p0-poster-mtr-84EiBnxj-4JoEPGiE9sWo | L4-DX | 南行 | 工作日 | 西直门 → 西直门 | poster_sequence_difference | 242902 | reviewed_departure_minutes |
| p0-poster-mtr-DQHo_KMJQeU9bONV9Savp | L4-DX | 南行 | 工作日 | 角门西 → 角门西 | poster_sequence_difference | 242939 | warn_unmatched_boarding |
| p0-poster-mtr-DQfomBJO_6AOKJpdVneH6 | L4-DX | 南行 | 工作日 | 安河桥北 → 安河桥北 | poster_sequence_difference | 242917 | warn_unmatched_boarding |
| p0-poster-mtr-EubpZkd_ZTziea-wJ7sDQ | L4-DX | 南行 | 工作日 | 公益西桥 → 公益西桥 | poster_sequence_difference | 243119 | restrict_unproven_tail |
| p0-poster-mtr-RQhzrhGj71EhNzq4kynhG | L4-DX | 南行 | 工作日 | 中关村 → 中关村 | poster_sequence_difference | 230895 … 230933（20 项） | warn_unmatched_boarding |
| p0-poster-mtr-mKWVBbOfsNxPpM8muubfb | L4-DX | 北行 | 工作日 | 黄村西大街 → 黄村西大街 | poster_sequence_difference | 266896 … 266918（4 项） | warn_unmatched_boarding |
| p0-poster-mtr-plP9w_WUlcxgHOtL-jAt2 | L16 | 北行 | 工作日 | 国家图书馆 → 国家图书馆 | poster_sequence_difference | 177035 | reviewed_departure_minutes |
| p0-poster-mtr-qV1rkh61sMzJUgB7dJGHb | L14 | 西南行 | 工作日 | 园博园 → 园博园 | poster_sequence_difference | 140371 | warn_unmatched_boarding |
| p0-poster-mtr-z_wxKWFnl5u4_RJEBE1Pd | L4-DX | 北行 | 工作日 | 天宫院 → 天宫院 | poster_sequence_difference | 241528, 241529 | reviewed_departure_minutes |
| p0-l10-full-1163 | L10 | 内环 | 工作日 | 潘家园 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1171 | L10 | 内环 | 工作日 | 角门东 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1389 | L10 | 内环 | 工作日 | 双井 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1572 | L10 | 内环 | 工作日 | 国贸 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1573 | L10 | 内环 | 工作日 | 金台夕照 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1574 | L10 | 内环 | 工作日 | 劲松 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-short-1584 | L10 | 内环 | 工作日 | 宋家庄 → 成寿寺 | published_short_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1586 | L10 | 内环 | 工作日 | 安贞门 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1602 | L10 | 内环 | 工作日 | 呼家楼 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1603 | L10 | 内环 | 工作日 | 亮马桥 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1604 | L10 | 内环 | 工作日 | 农业展览馆 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1605 | L10 | 内环 | 工作日 | 芍药居 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1606 | L10 | 内环 | 工作日 | 太阳宫 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-1607 | L10 | 内环 | 工作日 | 团结湖 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-204 | L10 | 外环 | 双休日 | 公主坟 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-2054 | L10 | 外环 | 双休日 | 泥洼 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-349 | L10 | 外环 | 双休日 | 慈寿寺 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-417 | L10 | 外环 | 双休日 | 莲花桥 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-441 | L10 | 外环 | 双休日 | 西局 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-491 | L10 | 外环 | 双休日 | 丰台站 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-564 | L10 | 外环 | 双休日 | 六里桥 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-620 | L10 | 内环 | 工作日 | 惠新西街南口 → 车道沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-654 | L10 | 外环 | 双休日 | 首经贸 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-full-78 | L10 | 外环 | 双休日 | 西钓鱼台 → 巴沟 | published_full_minute_absent | — | withheld_boundary_difference |
| p0-l10-terminal-65769 | L10 | 内环 | 工作日 | 三元桥 → 成寿寺 | terminal_marker_conflict | 65769 | warning_terminal_only |
| p0-l10-terminal-106359 | L10 | 外环 | 工作日 | 三元桥 → 巴沟 | terminal_marker_conflict | 106359 | warning_terminal_only |
| p0-l10-terminal-106283 | L10 | 外环 | 工作日 | 长春桥 → 宋家庄 | terminal_marker_conflict | 106283 | warning_terminal_only |
| p0-l10-seam-1 | L10 | 内环 | 双休日 | 首经贸 → 丰台站 | loop_seam_inference | 81068 … 65544（171 项） | inferred_ordered_seam |
| p0-l10-seam-2 | L10 | 内环 | 工作日 | 首经贸 → 丰台站 | loop_seam_inference | 81239 … 65824（280 项） | inferred_ordered_seam |
| p0-l10-seam-3 | L10 | 外环 | 双休日 | 丰台站 → 首经贸 | loop_seam_inference | 82497 … 106072（182 项） | inferred_ordered_seam |
| p0-l10-seam-4 | L10 | 外环 | 工作日 | 丰台站 → 首经贸 | loop_seam_inference | 82695 … 106348（278 项） | inferred_ordered_seam |
| p0-l10-first-75310 | L10 | 外环 | 工作日 | 双井 → 双井 | passenger_start | 75310 | restricted_origin |
| p0-l13-origin-132258 | L13 | 西行 | 双休日 | 龙泽 → 西直门 | missing_train_origin_marker | 132258 | inferred_origin_no_time_change |
| p0-l13-origin-132402 | L13 | 西行 | 工作日 | 龙泽 → 西直门 | missing_train_origin_marker | 132402 | inferred_origin_no_time_change |
| p0-l2-seam-01 | L2 | 内环 | 双休日 | 西直门 → 积水潭 | loop_seam_inference | 212877 … 218578（139 项） | inferred_ordered_seam |
| p0-l2-seam-02 | L2 | 内环 | 工作日 | 西直门 → 积水潭 | loop_seam_inference | 213022 … 218782（185 项） | inferred_ordered_seam |
| p0-l2-seam-03 | L2 | 外环 | 双休日 | 积水潭 → 西直门 | loop_seam_inference | 213228 … 219623（138 项） | inferred_ordered_seam |
| p0-l2-seam-04 | L2 | 外环 | 工作日 | 积水潭 → 西直门 | loop_seam_inference | 213372 … 219825（183 项） | inferred_ordered_seam |
| p0-coverage-yz-t1 | YZ-T1 | 双向 | 全日期组 | 全线 → 全线 | no_operator_station_chart | — | source_missing |
| p0-coverage-xj | XJ | 双向 | 全日期组 | 全线 → 全线 | no_operator_station_chart | — | source_missing |
| p0-special-l1-bt | L1-BT | 按公告 | 2026-12-31 | 苹果园、环球度假区 → 按公告 | temporary_service | — | excluded_regular_schedule |
| p0-special-l4-dx | L4-DX | 按公告 | 2026-12-31 | 国家图书馆、西红门 → 按公告 | temporary_service | — | excluded_regular_schedule |
| p0-special-l6 | L6 | 按公告 | 2026-12-31 | 金安桥、潞阳 → 按公告 | temporary_service | — | excluded_regular_schedule |
| p0-special-l12 | L12 | 按公告 | 2026-12-31 | 驼房营、高家园 → 按公告 | temporary_service | — | excluded_regular_schedule |
| p0-virtual-01 | L1-BT→L16 | L1-BT→L16 | 全日期组 | 木樨地 → 木樨地 | candidate_walk_link | — | candidate_only |
| p0-virtual-02 | L1-BT→L19 | L1-BT→L19 | 全日期组 | 复兴门 → 太平桥 | candidate_walk_link | — | candidate_only |
| p0-virtual-03 | L12→L13 | L12→L13 | 全日期组 | 大钟寺 → 大钟寺 | candidate_walk_link | — | candidate_only |
| p0-virtual-04 | L2→L19 | L2→L19 | 全日期组 | 复兴门 → 太平桥 | candidate_walk_link | — | candidate_only |
| p0-virtual-05 | L7→L19 | L7→L19 | 全日期组 | 广安门内 → 牛街 | candidate_walk_link | — | candidate_only |
| p0-l15-derived-171026-307 | L15 | 西行 | 双休日 | 望京西 → 望京 | derived_clock_disagreement | 171026 | preserve_station_over_offset |
| p0-l15-derived-171031-347 | L15 | 西行 | 双休日 | 望京西 → 望京 | derived_clock_disagreement | 171031 | preserve_station_over_offset |
| p0-l15-derived-171026-317 | L15 | 西行 | 双休日 | 奥林匹克公园 → 北沙滩 | derived_clock_disagreement | 171026 | preserve_station_over_offset |
| p0-l15-derived-171031-357 | L15 | 西行 | 双休日 | 奥林匹克公园 → 北沙滩 | derived_clock_disagreement | 171031 | preserve_station_over_offset |

## 复核规则

- 先核对原始官方图片和图片 SHA-256。
- 改写已有分钟必须同时取得相同服务月份、可追溯来源及秒级到发语义。分钟相同不自动加一。
- 短交路不能补成全程车，必须确认可登乘范围和终点。
- 换乘方向和站内/站外属性可先按官方拓扑确认，步行秒数仍需同月或实测来源。
- 图示与较新参考表一致时仅对受影响的上车事件提示风险。任何站图差异均不自动写入发车分钟。
- 未完成复核的记录不设置 routingEligible=true。

历史指纹对照见 [MuNingWang 的十月归档](https://github.com/MuNingWang/beijing-subway-timetables/tree/974a979d8a522cb657be9c8c17796030d075fd3b)。
