# Source-to-domain field mapping plan

This is a mapping specification, not an assertion that source files have already been imported.

## 2027-01-02 首末班对照

[专项复核](boundaries_2027-01-02/README.md)按站位、方向、日期组和服务日对照。汇总的 `officialFirst/Last`、站图的 `postedFirst/Last` 和参与试算的 `candidateFirst/Last` 三套分钟独立保留，空值表示该来源未覆盖。全程和区间末班另列终点，不将终到时间当作乘客发车时间。

SQLite `station_audit` 的主键是复核条目 ID。按 `kind` 分为边界、暂扣、缺图和节日图，明细放在 `payload_json`。约束 `routing_eligible=0` 防止其被当作服务记录。复核队列的 `boundaryReview.ids` 链接到前 3 类条目。节日图单独按来源键保存，未推导自然日历。

## 15 号线站位证据和换乘估值

[专项复核](line15_2026-12-31/README.md)沿用冻结底表的站位 ID、日期组、方向与首事件 ID。补充表 [platform_evidence](../../contracts/schemas/platform_evidence.schema.json) 单独存入 SQLite 同名表。

| 字段 | 语义 |
| --- | --- |
| `leftMinute / candidate / rightMinute` | 前站、本站、后站的候选发车分钟。只关联上车点，不生成到达事件 |
| `betweenPrinted` | 站图列在前后站候选分钟之间的值，空数组代表未找到。不得据此替换车次 |
| `publishedFirst / minute` | 官网首班汇总和候选值并列，冲突时保留提示 |
| `plannerGapSeconds` | 地图路线的累计差，不能赋给换乘边的实测秒数 |
| `walkTrial.directionEstimates` | 按出发站位、目的站位、后续列车方向选取来源行 219 或 220，仅显式试算可用 |
| `availableSeconds / slackSeconds` | 引擎计算的换乘可用秒数与按当前步行假设剩余秒数，均不证明能赶上车 |

## Official rail station registry

Source: beijing_open_rail_stations

| Source field | Candidate target | Rule |
|---|---|---|
| 站点编码 | station external code / line_station external code | First determine whether code identifies a physical station or a line-specific station instance |
| 车站名 | station.name | Preserve original text; normalize whitespace only |
| 线路名 | line.name / line_station.lineId | Resolve through explicit line alias table; never infer IDs by string slicing |

The source has no published data dictionary. Do not generate stable MetroMind IDs until code semantics and uniqueness are measured.

## Official line registry

Source: beijing_open_rail_lines

| Source field | Candidate target | Rule |
|---|---|---|
| 线路编码 | line.externalCode | Preserve exact source code |
| 线路名称 | line.name | Preserve official name |
| 站点数 | expectedStationCount | Use as a reconciliation constraint, not as an inferred station list |

## Official station distance

Source: beijing_subway_official_station_distances

| Source field | Candidate target | Rule |
|---|---|---|
| 线路 | segment.lineId | Resolve via explicit alias map |
| 起始站名 | segment.fromStation | Match by line context and official station code |
| 目的站名 | segment.toStation | Match by line context and official station code |
| 距离（米） | segment.distanceMeters | Positive integer; preserve source and page timestamp |

A displayed adjacent-station order does not by itself establish service direction. Segment direction and bidirectionality require operating evidence.

## Official station pages

Source: beijing_subway_official_station_pages

Map page fields to station facilities and timetable entities, not directly to one flat station string:
- First/last train times -> direction-specific timetable records.
- Exits -> station_exit records.
- Elevator, accessible toilet, tactile paving, assistance device -> station_facility records with explicit status and update time.
- Toilet and AED -> station_facility records.
- Page update date -> field evidence timestamp.

Do not use page crawl time as a substitute for the published update date.

## Historical accessibility dataset

Source: beijing_accessibility_rail_2024

- Map point code to station only after reconciliation against official station code/name/address.
- Preserve the original coordinate pair and its stated coordinate reference system.
- Preserve element name, element state, corresponding marker, and marker state separately.
- Unknown/missing status remains unknown, never true.
- 2024 records require current revalidation before being presented as current accessible facilities.

设施和出口采集模板位于 `data/sources/official_station_facility_template.csv`。使用
`tools/data_pipeline/official_station_facility_import.py` 生成候选层时，必须保留线路、站名、记录类型、来源 URL、页面更新时间和核验状态。导入结果默认 `routingEligible=false`，直到完成逐站复核。

## GitHub transfer metadata

Source: beijing_subway_tools_github

- from / to line names -> transfer edge line references.
- minutes -> walkSec only after checking whether the field means interchange walking time or a broader transfer allowance.
- distance -> transfer walking distance in meters.
- stairs -> stair count; do not translate to accessibility boolean.
- apply_time / date_group / direction restrictions -> time-dependent transfer availability. The current MetroMind schema may need extension before importing these.
- Keep each source comment and referenced evidence URL attached to the imported edge.

## GitHub JSON5 line adapter

`tools/data_pipeline/json5_adapter.py` parses the pinned JSON5 snapshot with a JSON5-aware parser and emits a candidate layer only.

- `name`, `color`, and `aliases` remain line-level candidate attributes.
- `stations` order and `dist` become `sequenceIndex` and `distanceFromPreviousMeters`.
- `train_routes`, `date_groups`, `timetable`, `loop`, and other source semantics remain under `sourceData`.
- The snapshot commit, file blob SHA, repository license, and manifest path remain under `source`.
- The adapter does not infer direction, travel duration, physical station IDs, transfer edges, or production network records.

`tools/data_pipeline/candidate_reconciliation.py` compares the official station candidate layer against this adapter output using an explicit line alias map. Name matches are evidence for review only. They do not establish physical identity or operational equivalence.

## OSM-derived station/exit data

Source: china_transit_osm_odbl_2026_12_03

- Filter by Beijing geographic boundary and transit relation membership.
- Preserve OSM object type and ID, dataset version, WGS84 coordinates, and attribution.
- Convert coordinate systems only in a dedicated transformation step with recorded method; do not overwrite source coordinates.
- Complete ODbL derivative-database review before combining into the distributable MetroMind network.

## Required normalized entities before network.json generation

1. line_registry
2. station_registry (physical station)
3. line_station (station instance on a line)
4. segment (directed edge)
5. transfer_edge (directed, potentially time-dependent)
6. station_exit
7. station_facility
8. timetable
9. fare_rule
10. evidence_record / source_artifact

The current network.schema.json does not yet model all these entities. Any future schema migration must be accompanied by Python and Dart contract tests.

## 2026-12-29 Beijing offline references

| Input | SQLite | Transient engine key | Scope |
| --- | --- | --- | --- |
| `network_timetable.json` | `timetable_package` | original V11 document | Frozen departure candidates. Service minutes after midnight remain above 1439. |
| `line9_weekend_reference.json` | `station_reference` | `stationReference` | Weekend station departures and estimated terminals. |
| `line10_loop_reference.json` | `loop_reference` | `loopReference` | A single checked poster departure, three terminal marker warnings, 27 boundary discrepancies. |
| `line13_airport_reference.json` | `departure_reference` | `departureReference` | 405 checked candidate minutes for Line 13 and Capital Airport Express. Six published boundaries remain flagged. |
| `network_minute_reference.json` | `minute_reference` | `minuteReference` | 28 verified boarding minutes, one restricted Line 4 tail, 3 restored through-service candidates, 244 precise additional warnings. |
| `network_transfer_reference.json` | `transfer_reference` | `transferReference` | Ten time-limited transfer directions and four revised platform directions. Opt-in only. |

Each reference binds the same original V11 bytes. A temporary timetable view can use
station minutes, while the source clock, event ID, ride direction and evidence stay
auditable. Loop suffix copies do not introduce new boarding events. The interval end
for the upstream shortcut is an inclusive minute. Its normalized counterpart is
exclusive. An operator gate restricts both ordinary and optional transfers.
The earlier all-411 comparison remains archived. Only the reviewed 405-minute subset is applied through a supplemental view. See [replay instructions](../../creativelog/2026-12-29-line13-airport.md).

## 31 December minute review

The full direction audit groups passenger boardings by line-station node, direction and date group. Each review entry retains the upstream image key and SHA-256. `firstEventId` identifies a candidate chain. The operator trip ID remains unconfirmed. A single chain can have several station-specific decisions. The key for a warning is `(node, firstEventId)`.

| Field | Semantics |
| --- | --- |
| `previous`, `posted`, `disposition` | Original candidate, independently reviewed station departure, and whether that minute can be used in the candidate view. A retained boundary keeps the earlier value with a warning. |
| `linkedPanels`, `loopCopies` | Supplemental publication panels and repeated ring-suffix positions. They do not create extra boardings. |
| `turnback` | Removes the unsupported Gongyixiqiao–Xingong passenger segment from one weekday chain. Its final clock is not a new boarding or a measured arrival. |
| `additionalCautions` | Exact boarding positions unmatched by the full direction review. These rows never retime a service. |
| `withoutStationCharts` | Lines with no independent station poster. Retain a visible evidence limitation. |
| `plannerGapSeconds`, `estimateSeconds`, `seconds` | Respectively a planning difference, a non-default upstream estimate when directly available, and verified walking seconds. The latter stays null on all four reviewed edges. |
| `serviceDate`, `applied` in the special-service register | A dated exception is not repeated or merged into regular calendars. |

See the [assessment](minute_review_2026-12-31/README.md), [runtime schema](../../contracts/schemas/network_minute_reference.schema.json) and [golden journeys](../../contracts/golden_tests/network_minute_review.json).
