# 9 号线双休日按方向逐站复核

**2026 年 12 月 27 日，官网公布的双休日表与 12 月 19 日 GitHub 修订版在 24 个发车站位上逐项吻合。** 两个方向各有 151 班候选，每个方向只比较能上车的 12 站。共 3,624 个发车分钟，相比冻结表有 1,414 处变化。其中 69 处提前，1,345 处推迟，单个站点差值为 1 或 2 分钟。所有站位的首末发车分钟都未改变。

本轮独立核验了双休日，适用于常规周六、周日的站图试算。工作日和房山线跨线规则保持原状。官网在本月提供这些图片，未明确每张表的运行图生效月。图上只有发车分钟，不能证明实际列车编号及秒级到发。因此原 V6 事件、全网 V11 时刻文件原样保留，新增的参考表只用于离线候选。未提升生产资格。

## 证据和排除项

1. 从[北京地铁车站目录](https://www.bjsubway.com/api/guanwang/v2/lineStations)重新定位 13 座车站，通过各站详情取得 25 张标有双休日的图片，并核对[官方首末车汇总](https://www.bjsubway.com/api/guanwang/v2/getTimeinfos)。同一站换乘线路的站码和地图站码可能不同，详见[本轮采集回执](receipts.jsonl)。
2. 逐项转读 24 张单向图的小时与分钟，再和第一轮图像识别摘要、GitHub 同向同日组的时刻逐列比对。当前图片与 [MuNingWang 十月原图归档](https://github.com/MuNingWang/beijing-subway-timetables/tree/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images)的 25 份原始文件逐字节一致，另核验了归档 Git 对象号。这只能说明文件相同，不能把十月归档算成十二月的第二份独立运行图。未使用归档 OCR 结果填表。
3. 军事博物馆有一张双向旧合图 `153.jpg`，文件修改时间为 2023 年 9 月 8 日，两个方向各 181 班。24 张单向图的修改时间均为 2026 年 4 月 29 日。合图与全线 151 班的站序不相容，保留其两个分栏的摘要并排除。见[排除及变化统计](summary.json)。
4. 在 [Mick235711 的冻结版本](https://github.com/Mick235711/Beijing-Subway-Tools/blob/629ce448f5b749e6d7e318af3cb57ec705a4402e/data/beijing/line9.json5)基础上，对照 [PR #31](https://github.com/Mick235711/Beijing-Subway-Tools/pull/31) 的[双休日修订](https://github.com/Mick235711/Beijing-Subway-Tools/commit/c043ddcd7b38ca5345a59cd98065c258086f21ce)、[12 月 20 日](https://github.com/Mick235711/Beijing-Subway-Tools/commit/ee0ec08b3f0dee1e114b5bdf022d8ace46140f0c)、[12 月 23 日](https://github.com/Mick235711/Beijing-Subway-Tools/commit/a5b7676323a418f44796f2171e5b8693e811a2de)和[12 月 27 日](https://github.com/Mick235711/Beijing-Subway-Tools/blob/4a2dcec6f3a7f74e781a26691f22a65d3e1ede1f/data/beijing/line9.json5)的原始文件。后四版双休日序列一致。文件自述资料截止日仍是 2026 年 6 月 30 日。工作日三处跨线差异不在本轮放行范围。

## 逐站结果

表中“提前”和“推迟”指该站发车分钟相对旧表的变化。每个站名链接到核验时的官方原图。“归档”链接到 GitHub 原始文件。每张站表的指纹、日期组、逐列比对摘要和差值计数见 [station_checks.jsonl](station_checks.jsonl)。

### 北行 · 往国家图书馆

| 站图 | 首班 | 末班 | 提前 | 推迟 | 合计变化 | 历史图 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [郭公庄](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 04:59 | 22:39 | 6 | 15 | 21 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-郭公庄站-国家图书馆站方向-双休日.jpg) |
| [丰台科技园](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%B0%E5%8F%B0%E7%A7%91%E6%8A%80%E5%9B%AD%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:01 | 22:41 | 9 | 10 | 19 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-丰台科技园站-国家图书馆站方向-双休日.jpg) |
| [科怡路](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E7%A7%91%E6%80%A1%E8%B7%AF%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:03 | 22:43 | 4 | 5 | 9 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-科怡路站-国家图书馆站方向-双休日.jpg) |
| [丰台南路](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%B0%E5%8F%B0%E5%8D%97%E8%B7%AF%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:05 | 22:45 | 3 | 5 | 8 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-丰台南路站-国家图书馆站方向-双休日.jpg) |
| [丰台东大街](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%B0%E5%8F%B0%E4%B8%9C%E5%A4%A7%E8%A1%97%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:07 | 22:47 | 8 | 11 | 19 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-丰台东大街站-国家图书馆站方向-双休日.jpg) |
| [七里庄](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%83%E9%87%8C%E5%BA%84%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:10 | 22:50 | 6 | 11 | 17 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-七里庄站-国家图书馆站方向-双休日.jpg) |
| [六里桥](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%85%AD%E9%87%8C%E6%A1%A5%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:13 | 22:53 | 7 | 11 | 18 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-六里桥站-国家图书馆站方向-双休日.jpg) |
| [六里桥东](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%85%AD%E9%87%8C%E6%A1%A5%E4%B8%9C%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:15 | 22:55 | 6 | 4 | 10 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-六里桥东站-国家图书馆站方向-双休日.jpg) |
| [北京西站](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%8C%97%E4%BA%AC%E8%A5%BF%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:19 | 22:59 | 0 | 121 | 121 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-北京西站-国家图书馆站方向-双休日.jpg) |
| [军事博物馆](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%86%9B%E4%BA%8B%E5%8D%9A%E7%89%A9%E9%A6%86%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:23 | 23:03 | 0 | 148 | 148 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-军事博物馆站-国家图书馆站方向-双休日.jpg) |
| [白堆子](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E7%99%BD%E5%A0%86%E5%AD%90%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:26 | 23:06 | 0 | 146 | 146 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-白堆子站-国家图书馆站方向-双休日.jpg) |
| [白石桥南](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E7%99%BD%E7%9F%B3%E6%A1%A5%E5%8D%97%E7%AB%99-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:29 | 23:09 | 0 | 148 | 148 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-白石桥南站-国家图书馆站方向-双休日.jpg) |

### 南行 · 往郭公庄

| 站图 | 首班 | 末班 | 提前 | 推迟 | 合计变化 | 历史图 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [国家图书馆](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%9B%BD%E5%AE%B6%E5%9B%BE%E4%B9%A6%E9%A6%86%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:38 | 23:18 | 1 | 4 | 5 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-国家图书馆站-郭公庄站方向-双休日.jpg) |
| [白石桥南](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E7%99%BD%E7%9F%B3%E6%A1%A5%E5%8D%97%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:40 | 23:20 | 6 | 5 | 11 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-白石桥南站-郭公庄站方向-双休日.jpg) |
| [白堆子](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E7%99%BD%E5%A0%86%E5%AD%90%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:43 | 23:23 | 4 | 4 | 8 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-白堆子站-郭公庄站方向-双休日.jpg) |
| [军事博物馆](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%86%9B%E4%BA%8B%E5%8D%9A%E7%89%A9%E9%A6%86%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:46 | 23:26 | 6 | 5 | 11 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-军事博物馆站-郭公庄站方向-双休日.jpg) |
| [北京西站](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%8C%97%E4%BA%AC%E8%A5%BF%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:50 | 23:30 | 3 | 4 | 7 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-北京西站-郭公庄站方向-双休日.jpg) |
| [六里桥东](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%85%AD%E9%87%8C%E6%A1%A5%E4%B8%9C%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:54 | 23:34 | 0 | 115 | 115 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-六里桥东站-郭公庄站方向-双休日.jpg) |
| [六里桥](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E5%85%AD%E9%87%8C%E6%A1%A5%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:56 | 23:36 | 0 | 134 | 134 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-六里桥站-郭公庄站方向-双休日.jpg) |
| [七里庄](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%83%E9%87%8C%E5%BA%84%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 05:59 | 23:39 | 0 | 135 | 135 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-七里庄站-郭公庄站方向-双休日.jpg) |
| [丰台东大街](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%B0%E5%8F%B0%E4%B8%9C%E5%A4%A7%E8%A1%97%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 06:02 | 23:42 | 0 | 16 | 16 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-丰台东大街站-郭公庄站方向-双休日.jpg) |
| [丰台南路](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%B0%E5%8F%B0%E5%8D%97%E8%B7%AF%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 06:04 | 23:44 | 0 | 134 | 134 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-丰台南路站-郭公庄站方向-双休日.jpg) |
| [科怡路](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E7%A7%91%E6%80%A1%E8%B7%AF%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 06:06 | 23:46 | 0 | 138 | 138 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-科怡路站-郭公庄站方向-双休日.jpg) |
| [丰台科技园](https://eos-beijing-2.cmecloud.cn/app-dtstatic/9%E5%8F%B7%E7%BA%BF-%E4%B8%B0%E5%8F%B0%E7%A7%91%E6%8A%80%E5%9B%AD%E7%AB%99-%E9%83%AD%E5%85%AC%E5%BA%84%E7%AB%99%E6%96%B9%E5%90%91-%E5%8F%8C%E4%BC%91%E6%97%A5.jpg) | 06:08 | 23:48 | 0 | 16 | 16 | [归档](https://github.com/MuNingWang/beijing-subway-timetables/blob/974a979d8a522cb657be9c8c17796030d075fd3b/data/2026/2026-10/raw/bjsubway/images/9号线-丰台科技园站-郭公庄站方向-双休日.jpg) |


### 发车与到达分开

- 北行郭公庄 04:59 首班、22:39 末班。白石桥南之后的国家图书馆仅作终点，参照上游的 2 分钟偏移估算。
- 南行国家图书馆 05:38 首班、23:18 末班。郭公庄不允许继续按 9 号线南行登乘，逐列核对上游终点列后按丰台科技园加 3 分钟估算。
- 两端合计 302 个终点估算，其中 164 个与旧估算不同。它们不计入前述 1,414 个发车差异。所有中间站与下一站的候选分钟严格递增，按相同停车模式、相同顺序衔接，不假定物理车号。
- 对照的 24 个历史队列条目现标为 `verified_weekend_station_minutes`。关联 1,414 个旧上车事件的预警只在加载新版参考时退出，旧表本身依然带有原来的预警。其余 439 个分组预警事件及燕房线独立争议保留。当前应用在参考文件不可用时可退回冻结表并提示。

## 最晚出发的影响

对比相同底表、同站序和相同换乘假设下的前后版本。正数表示可推迟出发，负数表示需要提前。每行是**单个双休日**的结果，周六、周日的统计相同。周一至周四、周五每个条件下均无变化。

| 条件 | 提前的站对 | 推迟的站对 | 不变的站对 | 最多提前 | 最多推迟 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 默认 | 264 | 959 | 191,937 | 8 分钟 | 9 分钟 |
| 避开其余已标记的争议上车 | 68 | 1,296 | 191,796 | 8 分钟 | 36 分钟 |
| 每次换乘预留 2 分钟 | 352 | 495 | 192,313 | 10 分钟 | 2 分钟 |
| 缺少资料的步行按 15 分钟 | 259 | 963 | 191,938 | 8 分钟 | 9 分钟 |

“避开争议上车”一栏同时受移除旧表预警影响，不能把 36 分钟解读成单趟列车的时刻调整。以下例子均为到达出发站台的最晚时间，均不含进站和安检。

| 周六、周日 | 原默认 | 新默认 | 每次预留 2 分钟 |
| --- | ---: | ---: | ---: |
| 六里桥东 → 潞源 | 22:12 | 22:04 | 21:57 |
| 龙泽 → 阎村东 | 22:03 | 22:12 | 21:54 |
| 国家图书馆 → 阎村东 | 22:49 | 22:50 | 22:47 |

从龙泽出发的 22:12 方案，在国家图书馆和郭公庄各只有一分钟换乘，刚好等于步行估值，应用会提示无余量。错过本站 9 号线直达末班后，其他线路仍可能有路可走。例如郭公庄到国家图书馆，22:40 还能试算经房山线和 16 号线换乘的方案。

## 验证范围和资料边界

- [全站对复算](all_station_cutoffs.json)涵盖 440 × 439 个有向站对，4 种日期、4 种条件。每个最晚分钟与下一分钟由 Dart 正向引擎、Python 逆序扫描交叉验证，6,181,120 个判断无分歧。另按 7 个晚间和跨午夜时点比较 5,408,480 个可达性判断。
- 全部 3,624 个站图分钟分别按周六、周日向 Dart 发起上车回归，共 7,248 次。逐站核验两个方向各自直达末班及下一分钟。另有 800 个常规案例及 112 个本轮边界案例的最早到达复算。[边界对照](official_route_checks.jsonl) · [全线样本摘要](sample_summary.json) · [全线样本明细](route_comparison.jsonl)
- [北京地铁路线规划](https://map.bjsubway.com/)本轮追加 28 个站对共 56 次查询。24 个直达站对的 9 号线站序吻合。每对站的相邻两分钟都返回相同方案，`reach` 均为空。运营方没有据此确认实际末班可达性。[查询回执](route_receipts.jsonl) · [前后版本影响](impact.json)
- 公开仓库只登记来源、摘要、有限样本和方法。完整图片、分钟表、数据库、全网 CSV 和可安装包在本机保留。开源对照采用 [MIT 上游许可](https://github.com/Mick235711/Beijing-Subway-Tools/blob/4a2dcec6f3a7f74e781a26691f22a65d3e1ede1f/LICENSE)，其他图片与归档另行核实再发布条件。Dart 使用 [crypto](https://pub.dev/packages/crypto) 校验 SHA-256。

## 复现

公开摘要可用 `python -m pytest -q tests/test_line9_weekend.py tests/test_line9_impact.py` 核对。完整复算需要上一轮的三份冻结资产、[来源清单](receipts.jsonl)对应的本地原件、单独的人工转读文件，以及旧版末班 CSV。每张图的转读文件按图号保存，字段包括站点、方向、日期组、图片摘要和按图示顺序读取的分钟数组。脚本不自动推断缺失时刻。

```powershell
$work = 'data/staging/p0-line9-2026-12-27'
python -m tools.data_pipeline.line9_weekend --output "$work/rebuild"
python -m tools.data_pipeline.p0_report --assets "$work/rebuild/assets" --output "$work/reports" --work "$work/engine"
python -m tools.data_pipeline.p0_all_pairs --assets "$work/rebuild/assets" --work "$work/all-pairs"
python -m tools.data_pipeline.line9_impact --assets "$work/rebuild/assets"
python -m tools.data_pipeline.line9_review --assets "$work/rebuild/assets" --output "$work/all-pairs"
python -m tools.data_pipeline.p0_matrix_report "$work/all-pairs"
python -m tools.data_pipeline.network_timetable_review_queue --timetable "$work/rebuild/assets/network_timetable.json" --jsonl "$work/queue.jsonl" --markdown "$work/queue.md"
```

`line9_weekend_reference.json` 与底表摘要绑定。SQLite 单独保存 `station_reference`，`timetable_package` 继续保存原表。可在 `packages/metro_data` 将 `METROMIND_P0_SQLITE` 设为新版 sqlite 目录的绝对路径后执行 `dart test`。Android 客户端使用配套的四份 JSON。设备截图见[项目首页](../../../README.md)。