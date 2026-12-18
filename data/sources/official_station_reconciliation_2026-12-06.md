# Official rail station dataset reconciliation

Audit date: 2026-12-06  
Primary file: data/raw/beijing_open_data/市交通委-轨道站点信息（出行）.csv  
Cross-check source: Beijing-Subway-Tools commit 629ce448f5b749e6d7e318af3cb57ec705a4402e

## Primary CSV profile

- Parsed records: 555 (header excluded).
- Distinct line/service categories: 33.
- Distinct station codes: 555.
- Distinct exact station-name strings: 437.
- Exact station names appearing under more than one line category: 103. These are candidate interchange/name matches, not a validated transfer graph.
- Duplicate station names within a line category:
  - 1-八通线: 四惠, 四惠东 (each appears under two different station codes, consistent with the merged line representation).
  - 4-大兴线: 公益西桥 (appears under two different station codes, likely separate line-section station instances).
- No repeated (line name, station code) pairs were found in the primary CSV.
- The CSV groups rows by line category and appears ordered, but the dataset dictionary does not define row order as operational direction. Do not use row order alone to construct directed edges.

## CSV and RDF cross-check

The second CSV file 市交通委-轨道站点信息（出行）.csv and RDF file 北京市交通委员会-轨道站点信息（出行）.rdf both contain 555 parseable records.

After normalizing numeric station-code padding (e.g. 0103 vs 103), the two files have identical sets of (line name, station code, station name) records. 209 of the 555 records use different zero-padding between CSV and RDF; all original code strings are preserved.

This confirms that the CSV and RDF are two serializations of the same station dataset. It does not establish that the dataset is complete or current. The first CSV variant is displayed as mojibake by the text reader and needs explicit GB18030 decoding in the local parser. The XLSX files have not yet been parsed in this environment.

## Cross-check against GitHub line station lists

Counts below compare official records with station entries in the pinned GitHub line files. Parenthetical suffixes such as (1号线) are normalized only for the name comparison. These are name-set comparisons, not full ordered sequence validation.

| Official category | GitHub file | Official rows | GitHub station entries | Initial difference |
|---|---|---:|---:|---|
| 1-八通线 | line1.json5 | 38 | 35 | Official unique name set has 八角游乐园 not found in GitHub; 四惠 and 四惠东 each duplicate in official records |
| 4-大兴线 | line4.json5 | 36 | 35 | Unique name sets match; 公益西桥 duplicates in official records |
| 2号线 | line2.json5 | 18 | 18 | Name sets match |
| 3号线 | line3.json5 | 10 | 10 | Name sets match |
| 5号线 | line5.json5 | 23 | 23 | Name sets match |
| 6号线 | line6.json5 | 34 | 36 | GitHub-only names: 通运门、潞阳 |
| 7号线 | line7.json5 | 30 | 30 | Name sets match |
| 8号线 | line8.json5 | 34 | 35 | GitHub-only name: 大红门 |
| 9号线 | line9.json5 | 13 | 13 | Name sets match |
| 10号线 | line10.json5 | 45 | 45 | Name sets match |
| 11号线 | line11.json5 | 4 | 4 | Name sets match |
| 12号线 | line12.json5 | 20 | 20 | Name sets match |
| 13号线 | line13.json5 | 17 | 17 | Name sets match |
| 14号线 | line14.json5 | 33 | 33 | Name sets match |
| 15号线 | line15.json5 | 20 | 20 | Name sets match |
| 16号线 | line16.json5 | 29 | 30 | GitHub-only name: 丽泽商务区 |
| 17号线 + 17号线北段 | line17.json5 | 16 | 20 | GitHub-only names: 望京西、东大桥、永安里、潘家园西 |
| 18号线 | line18.json5 | 0 | 11 | No 18号线 category in the official station CSV; all 11 GitHub entries require strong independent verification |

### Interpretation and caution

- A GitHub-only station is not automatically a false record; it may represent a planned, newly opened, renamed, or stale record. It must be checked against current official service notices and station pages.
- An official-only station is not automatically proof the GitHub file is wrong; naming conventions and merged-line modelling may differ.
- 17号线 is split into 17号线 and 17号线北段 in the official dataset; combine only for a comparison view, not by overwriting source categories.
- The official dataset contains 33 rail/service categories, including S2, Northeast Ring, City Sub-center, Tongmi and Huairou-Miyun services. These should not automatically be classified as urban metro. Add a reviewed serviceMode field before deciding product scope.
- The current official dataset has no 18号线 category, while GitHub contains an 18号线 file. This is a high-priority unresolved discrepancy.
- Station code values must remain strings. The RDF serializes some codes with leading zero padding while the CSV does not. Preserve original code and store a separate normalized comparison key; never overwrite source code.
- Same station names across lines may indicate interchange, but must not directly generate transfer edges. Confirm physical station identity and actual transfer availability separately.

## Import decision

The 555 source records are suitable for a raw, provenance-preserving line-station candidate layer. They are not yet suitable for a production physical-station registry, directed segment graph, or transfer graph.

## Additional GitHub candidate coverage

A static station/distance extraction was also prepared from all 28 line JSON5 files in the pinned snapshot:
- 19 main-line files: 445 line-station instances.
- 9 branch/airport/light-rail files: 95 line-station instances.
- Total: 540 candidate line-station instances across 28 files.
- Artifact: data/normalized/github_line_station_candidates.json.

The official CSV's 33 line/service categories can be associated with 28 GitHub line-file categories, with these five official categories not represented by dedicated files in this snapshot: 东北环线、城市副中心线、S2线、通密线、怀柔-密云线. The snapshot contains an 18号线 file, but the official CSV has no 18号线 category.

Additional mismatches:
- 6号线 GitHub-only: 通运门、潞阳.
- 8号线 GitHub-only: 大红门.
- 16号线 GitHub-only: 丽泽商务区.
- 17号线 GitHub-only after combining official 17号线 and 17号线北段 for comparison: 望京西、东大桥、永安里、潘家园西.
- 1号线/八通线 official-only: 八角游乐园; official source also repeats 四惠 and 四惠东 with distinct station codes.
- 亦庄T1: official source has 泰河路 while GitHub snapshot has 泰和路; this is a station-name discrepancy requiring authoritative resolution.
- 4号线/大兴线 unique name sets match, but 公益西桥 appears twice in official records under different codes.

The candidate artifact preserves station sequence and source-provided distance-to-previous values. It intentionally has zero inferred travel durations and does not assign physical station IDs or transfer edges. The original JSON5 files retain train routes, dates, timetable and transfer semantics.

## Importer implementation

- tests/test_official_station_import.py adds tests for UTF-8 BOM and GB18030 CSV decoding, leading-zero code preservation, RDF parsing and code-padding comparison, XLSX shared-string/inline-string parsing, missing-column rejection, and not inferring physical station identity.
- tools/data_pipeline/official_station_import.py implements a standard-library CSV/RDF/XLSX reader and atomic candidate JSON writer. The CLI accepts optional XLSX paths for serialization comparisons.
- Runtime execution remains blocked by the local command runner; these tests have not been run.

The generated candidate artifact is:
- data/normalized/official_station_candidates.json

No production network or release database was modified.
