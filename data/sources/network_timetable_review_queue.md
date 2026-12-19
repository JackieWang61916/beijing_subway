# P0 全网时刻与换乘复核队列

本队列列出 8 号线相同分钟、1 号线八通线短交路，以及四条换乘方向和站内/站外属性记录。
候选来源来自固定提交和官方页面。未取得同月秒级到发或步行测量前，不覆盖产品数值。
四条换乘记录的可编辑来源文件是 `data/sources/network_transfer_review_queue.jsonl`，本表由复核工具生成。

| ID | 线路 | 方向 | 日期组 | 车站 | 问题 | 事件 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| p0-l1-bt-001 | L1-BT | 西行 | 双休日 | 复兴门 → 苹果园 | short_or_partial_route_station_count | 无 | withheld_official_boundary_unresolved_route |
| p0-l1-bt-002 | L1-BT | 西行 | 工作日 | 四惠东 → 苹果园 | short_or_partial_route_station_count | 无 | withheld_official_boundary_unresolved_route |
| p0-l1-bt-003 | L1-BT | 西行 | 工作日 | 四惠 → 苹果园 | short_or_partial_route_station_count | 无 | withheld_official_boundary_unresolved_route |
| p0-l1-bt-004 | L1-BT | 西行 | 工作日 | 复兴门 → 苹果园 | short_or_partial_route_station_count | 无 | withheld_official_boundary_unresolved_route |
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
| p0-l8-021 | L8 | 南行 | 双休日 | 金鱼胡同 → 王府井 | adjacent_station_same_minute | 361313, 357474 | withheld_archive_month_mismatch |
| p0-l8-022 | L8 | 南行 | 工作日 | 木樨园 → 海户屯 | adjacent_station_same_minute | 351102, 355563 | withheld_archive_month_mismatch |
| p0-transfer-023 | FS↔YF | 房山线→燕房线 | 全日期组 | 阎村东 → 阎村东 | transfer_direction_and_type | 无 | verified_topology_withheld_time |
| p0-transfer-024 | YF↔FS | 燕房线→房山线 | 全日期组 | 阎村东 → 阎村东 | transfer_direction_and_type | 无 | verified_topology_withheld_time |
| p0-transfer-025 | YZ↔YZ-T1 | 亦庄线→亦庄T1线 | 全日期组 | 荣昌东街 → 荣昌东街 | transfer_direction_and_type | 无 | verified_topology_withheld_time |
| p0-transfer-026 | YZ-T1↔YZ | 亦庄T1线→亦庄线 | 全日期组 | 荣昌东街 → 荣昌东街 | transfer_direction_and_type | 无 | verified_topology_withheld_time |

## 复核规则

- 先核对原始官方图片和图片 SHA-256。
- 相邻站相同分钟只有在原图或秒级来源明确时才改写。
- 短交路不能补成全程车，必须确认可登乘范围和终点。
- 换乘方向和站内/站外属性可先按官方拓扑确认，步行秒数仍需同月或实测来源。
- 时刻值结论只能写 verified、withheld 或 source_missing。换乘拓扑可单独记录为 verified_topology_withheld_time。
- 未完成复核的记录不设置 routingEligible=true。

候选仓库：https://github.com/MuNingWang/beijing-subway-timetables，提交：974a979d8a522cb657be9c8c17796030d075fd3b。
