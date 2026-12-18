# Beijing-Subway-Tools 固定快照初审

- Repository: https://github.com/Mick235711/Beijing-Subway-Tools
- Commit: 629ce448f5b749e6d7e318af3cb57ec705a4402e
- Commit date: 2026-12-06T04:06:11Z
- Commit URL: https://github.com/Mick235711/Beijing-Subway-Tools/commit/629ce448f5b749e6d7e318af3cb57ec705a4402e
- Local archive: data/raw/github/Beijing-Subway-Tools/629ce448f5b749e6d7e318af3cb57ec705a4402e/
- Snapshot file list and Git blob IDs: github_snapshot_manifest.json
- Scope: raw reference snapshot only; not imported into data/beijing/network.json.

## 19 main-line JSON5 files: static station-entry count

The following count is the number of station objects in each file's stations array, counted by a lightweight static text scan. It counts line-station instances, not unique physical stations, and is not a full JSON5 semantic parse.

| File | Line name | Station entries | File-declared data cutoff |
|---|---|---:|---|
| line1.json5 | 1号线（含八通线合并描述） | 35 | 2026-05-19 |
| line2.json5 | 2号线 | 18 | 2026-07-23 |
| line3.json5 | 3号线 | 10 | 2026-07-22 |
| line4.json5 | 4号线（含大兴线合并描述） | 35 | 2025-01-10 |
| line5.json5 | 5号线 | 23 | 2026-07-23 |
| line6.json5 | 6号线 | 36 | 2026-07-01 |
| line7.json5 | 7号线 | 30 | 2026-05-24 |
| line8.json5 | 8号线 | 35 | 2025-11-14 |
| line9.json5 | 9号线（含房山线时刻表说明） | 13 | 2026-06-30 |
| line10.json5 | 10号线 | 45 | 2026-11-28 |
| line11.json5 | 11号线 | 4 | 2025-01-19 |
| line12.json5 | 12号线 | 20 | 2026-07-22 |
| line13.json5 | 13号线 | 17 | 2026-05-30 |
| line14.json5 | 14号线 | 33 | 2026-10-13 |
| line15.json5 | 15号线 | 20 | 2026-04-16 |
| line16.json5 | 16号线 | 30 | 2025-01-19 |
| line17.json5 | 17号线 | 20 | 2026-05-23 |
| line18.json5 | 18号线 | 11 | 2026-04-16 |
| line19.json5 | 19号线 | 10 | 2026-10-27 |
| **Total** | **19 main-line files** | **445** | **Mixed dates** |

## Additional archived line datasets

- line-s1.json5
- changping-line.json5
- fangshan-line.json5
- xijiao-line.json5
- yanfang-line.json5
- yizhuang-line.json5
- yizhuang-t1-line.json5
- capital-airport-express.json5
- daxing-airport-express.json5

These additional files are separate service datasets and should not be blindly counted as additional independent metro lines. The 1号线/八通线 and 4号线/大兴线 comments explicitly describe merged operating/timetable representations.

## Initial quality findings

1. Freshness is uneven. 4号线 and 16号线 data comments are from January 2025; 8号线 from November 2025; 11号线 from January 2025; 18号线 from April 2026. Capital Airport Express file comment is 2026-01-07. Each line needs its own freshness review against official information.
2. Newer files also need official validation. A recent file header is not proof that every station, service pattern, timetable, transfer or fare value is correct.
3. 1号线/八通线 and 4号线/大兴线 are described as merged line data. Do not infer that fare rules or station identities should also be merged. Keep physical station, line-station instance, through-running edge and fare network as separate concepts.
4. metadata.json5 includes directional transfer edges, walking time/distance, stairs and time-window conditions. MetroMind's current transfer schema does not express all these fields.
5. fare_rules.json5 includes derived rules and low-peak discount groups; the current MetroMind fare model only represents a simple distance tier. Do not copy this file into production without a fare-model design review.
6. capital-airport-express.json5 is explicitly dated 2026-01-07. Its fares and timetable need current official validation.
7. maps/official.json5 contains schematic map pixel coordinates, not geographic longitude/latitude. maps/real_distance.json5 is a separate map coordinate representation; neither should be written into geographic coordinate fields.
8. The repository README says the author uses public official sources and warns data may contain mistakes. Treat this snapshot as a rich candidate/reference dataset, not an authoritative source.

## Recommended next step

Build a JSON5-aware parser/import adapter that preserves:
- ordered station lists and line-station identity;
- directed segment distances;
- train_routes, short-turn/branch services, loop behavior and skip stations;
- date_groups and timetable departures;
- transfer direction, direction filters, apply_time restrictions, walking time/distance and stairs;
- fare rule groups and effective date/provenance.

Before mapping to MetroMind entities, compare every line's station sequence and count with official line/stop datasets and produce a diff report. Do not generate guessed travel durations from design speed or station distance.
