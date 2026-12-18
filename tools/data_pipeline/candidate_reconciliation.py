"""Reconcile official line-station candidates with a GitHub JSON5 adapter output.

The reconciliation is deliberately limited to line-station candidate records.  A
station-name match is a comparison key only and never creates a physical-station
identity or a transfer edge.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence


SCHEMA = "metromind.official_github_reconciliation.v1"

# Keys are the stable JSON5 line file names.  Values are the exact official
# categories that may be compared to that file.  Keep this mapping explicit.
DEFAULT_LINE_ALIAS_MAPPING: dict[str, list[str]] = {
    "line1.json5": ["1-八通线"],
    "line2.json5": ["2号线"],
    "line3.json5": ["3号线"],
    "line4.json5": ["4-大兴线"],
    "line5.json5": ["5号线"],
    "line6.json5": ["6号线"],
    "line7.json5": ["7号线"],
    "line8.json5": ["8号线"],
    "line9.json5": ["9号线"],
    "line10.json5": ["10号线"],
    "line11.json5": ["11号线"],
    "line12.json5": ["12号线"],
    "line13.json5": ["13号线"],
    "line14.json5": ["14号线"],
    "line15.json5": ["15号线"],
    "line16.json5": ["16号线"],
    "line17.json5": ["17号线", "17号线北段"],
    "line18.json5": ["18号线"],
    "line19.json5": ["19号线"],
    "line-s1.json5": ["S1线"],
    "changping-line.json5": ["昌平线"],
    "fangshan-line.json5": ["房山线"],
    "xijiao-line.json5": ["西郊线"],
    "yanfang-line.json5": ["燕房线"],
    "yizhuang-line.json5": ["亦庄线"],
    "yizhuang-t1-line.json5": ["亦庄T1线"],
    "capital-airport-express.json5": ["首都机场线"],
    "daxing-airport-express.json5": ["大兴机场线"],
}
# Short alias retained for callers that used the terminology from the design
# document.
LINE_ALIAS_MAPPING = DEFAULT_LINE_ALIAS_MAPPING

_PARENTHETICAL_SUFFIX = re.compile(r"\s*[（(][^（）()]*[）)]\s*$")


InputValue = str | Path | Mapping[str, Any] | Sequence[Any]


def _read_json(value: InputValue) -> tuple[Any, str | None]:
    if isinstance(value, (str, Path)):
        path = Path(value)
        try:
            return json.loads(path.read_text(encoding="utf-8-sig")), str(path)
        except OSError as error:
            raise ValueError(f"无法读取候选输入: {path}: {error}") from error
        except json.JSONDecodeError as error:
            raise ValueError(f"候选输入不是有效 JSON: {path}: {error}") from error
    return value, None


def _source_provenance(document: Any) -> dict[str, Any]:
    if not isinstance(document, Mapping):
        return {}
    source = document.get("source")
    return dict(source) if isinstance(source, Mapping) else {}


def _official_records(document: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if isinstance(document, Mapping):
        records = document.get("lineStationCandidates")
        if records is None:
            records = document.get("records")
    else:
        records = document
    if not isinstance(records, list):
        raise ValueError("官方候选输入缺少 lineStationCandidates 数组")

    warnings: list[dict[str, Any]] = []
    normalized: list[dict[str, Any]] = []
    default_source = _source_provenance(document).get("sourceId")
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            raise ValueError(f"官方候选第 {index + 1} 条必须是对象")
        copy = dict(record)
        name = copy.get("stationName", copy.get("name"))
        line_name = copy.get("lineName")
        if not isinstance(name, str) or not name.strip():
            warnings.append(
                {
                    "code": "official_station_name_missing",
                    "message": f"官方候选第 {index + 1} 条缺少站点名称，未参与名称对账",
                    "index": index,
                }
            )
            continue
        if not isinstance(line_name, str) or not line_name.strip():
            warnings.append(
                {
                    "code": "official_line_name_missing",
                    "message": f"官方候选第 {index + 1} 条缺少线路类别，未参与线路对账",
                    "index": index,
                }
            )
            continue
        copy.setdefault("sourceId", default_source)
        normalized.append(copy)
    return normalized, warnings


def _github_lines(document: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if isinstance(document, Mapping):
        lines = document.get("lines")
        if lines is None and isinstance(document.get("lineStationCandidates"), list):
            lines = _group_github_records(document["lineStationCandidates"])
        if lines is None:
            # Accept adapter output keyed by line file or line name.
            possible_lines: list[dict[str, Any]] = []
            for key, value in document.items():
                if isinstance(value, Mapping) and isinstance(value.get("stations"), list):
                    line = dict(value)
                    line.setdefault("lineFile", str(key))
                    possible_lines.append(line)
            lines = possible_lines
    else:
        lines = document
    if not isinstance(lines, list):
        raise ValueError("GitHub 候选输入缺少 lines 数组")

    warnings: list[dict[str, Any]] = []
    normalized: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        if not isinstance(line, Mapping):
            raise ValueError(f"GitHub 候选第 {index + 1} 条线路必须是对象")
        copy = dict(line)
        line_file = copy.get("lineFile", copy.get("file", copy.get("lineName")))
        line_name = copy.get("lineName", copy.get("name", line_file))
        stations = copy.get("stations")
        if not isinstance(line_file, str) or not line_file.strip():
            warnings.append(
                {
                    "code": "github_line_file_missing",
                    "message": f"GitHub 候选第 {index + 1} 条线路缺少 lineFile",
                    "index": index,
                }
            )
            line_file = f"adapter-line-{index + 1}"
        if not isinstance(line_name, str) or not line_name.strip():
            line_name = line_file
        if not isinstance(stations, list):
            warnings.append(
                {
                    "code": "github_stations_missing",
                    "message": f"GitHub 线路 {line_file} 缺少 stations 数组",
                    "lineFile": line_file,
                }
            )
            stations = []
        copy["lineFile"] = line_file
        copy["lineName"] = line_name
        copy["stations"] = stations
        normalized.append(copy)
    return normalized, warnings


def _group_github_records(records: list[Any]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for index, value in enumerate(records):
        if not isinstance(value, Mapping):
            continue
        line_file = str(value.get("lineFile", value.get("lineName", f"adapter-line-{index + 1}")))
        line = grouped.setdefault(
            line_file,
            {
                "lineFile": line_file,
                "lineName": value.get("lineName", line_file),
                "stations": [],
            },
        )
        station = dict(value)
        station.pop("lineFile", None)
        station.pop("lineName", None)
        station.setdefault("sequenceIndex", len(line["stations"]) + 1)
        line["stations"].append(station)
    return list(grouped.values())


def _normalise_alias_mapping(
    mapping: Mapping[str, Any], lines: list[dict[str, Any]]
) -> dict[str, list[str]]:
    if not isinstance(mapping, Mapping):
        raise ValueError("line alias mapping 必须是对象")
    parsed: dict[str, list[str]] = {}
    for key, raw_values in mapping.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("line alias mapping 的 key 必须是非空字符串")
        values = [raw_values] if isinstance(raw_values, str) else raw_values
        if not isinstance(values, (list, tuple)) or not all(
            isinstance(value, str) and value.strip() for value in values
        ):
            raise ValueError("line alias mapping 的 value 必须是字符串或字符串数组")
        parsed[key] = list(dict.fromkeys(values))

    identities = {
        identity
        for line in lines
        for identity in (line["lineFile"], line["lineName"])
    }
    if not any(key in identities for key in parsed):
        values = {value for aliases in parsed.values() for value in aliases}
        if values & identities:
            inverted: dict[str, list[str]] = defaultdict(list)
            for official_category, targets in parsed.items():
                for target in targets:
                    inverted[target].append(official_category)
            return dict(inverted)
    return parsed


def _comparison_name(name: str) -> str:
    normalized = " ".join(name.replace("　", " ").split())
    while True:
        stripped = _PARENTHETICAL_SUFFIX.sub("", normalized)
        if stripped == normalized:
            return normalized
        normalized = stripped.strip()


def _station_item(name: str, record: dict[str, Any], kind: str, source: dict[str, Any]) -> dict[str, Any]:
    item: dict[str, Any] = {"comparisonName": _comparison_name(name)}
    if kind == "official":
        item["official"] = record
    else:
        item["github"] = record
        item["githubSource"] = source
    return item


def _line_reconciliation(
    line: dict[str, Any],
    official_categories: list[str],
    official_by_category: dict[str, list[dict[str, Any]]],
    github_source: dict[str, Any],
) -> dict[str, Any]:
    official_records = [
        record
        for category in official_categories
        for record in official_by_category.get(category, [])
    ]
    github_records: list[dict[str, Any]] = []
    line_source = {
        **github_source,
        **{
            key: line[key]
            for key in ("lineFile", "lineName", "sourceBlobSha", "dataCutoff")
            if key in line
        },
    }
    line_warnings: list[dict[str, Any]] = []
    for index, station in enumerate(line["stations"]):
        if not isinstance(station, Mapping):
            line_warnings.append(
                {
                    "code": "github_station_record_invalid",
                    "message": f"GitHub 线路 {line['lineFile']} 的第 {index + 1} 个站点不是对象",
                    "lineFile": line["lineFile"],
                }
            )
            continue
        copy = dict(station)
        name = copy.get("name", copy.get("stationName"))
        if not isinstance(name, str) or not name.strip():
            line_warnings.append(
                {
                    "code": "github_station_name_missing",
                    "message": f"GitHub 线路 {line['lineFile']} 的第 {index + 1} 个站点缺少名称",
                    "lineFile": line["lineFile"],
                }
            )
            continue
        copy.setdefault("sequenceIndex", index + 1)
        copy["_comparisonName"] = _comparison_name(name)
        github_records.append(copy)

    official_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    github_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in official_records:
        official_groups[_comparison_name(record["stationName"])].append(record)
    for record in github_records:
        github_groups[record["_comparisonName"]].append(record)

    matched: list[dict[str, Any]] = []
    official_only: list[dict[str, Any]] = []
    github_only: list[dict[str, Any]] = []
    for key in list(dict.fromkeys([*official_groups.keys(), *github_groups.keys()])):
        official_group = official_groups.get(key, [])
        github_group = github_groups.get(key, [])
        pair_count = min(len(official_group), len(github_group))
        for index in range(pair_count):
            matched.append(
                {
                    "comparisonName": key,
                    "official": official_group[index],
                    "github": {
                        key_name: value
                        for key_name, value in github_group[index].items()
                        if key_name != "_comparisonName"
                    },
                    "githubSource": line_source,
                    "physicalStationId": None,
                }
            )
        for record in official_group[pair_count:]:
            official_only.append(
                {
                    **_station_item(record["stationName"], record, "official", {}),
                    "physicalStationId": None,
                }
            )
        for record in github_group[pair_count:]:
            github_only.append(
                {
                    "comparisonName": key,
                    "github": {
                        key_name: value
                        for key_name, value in record.items()
                        if key_name != "_comparisonName"
                    },
                    "githubSource": line_source,
                    "physicalStationId": None,
                }
            )
        if len(official_group) > 1 or len(github_group) > 1:
            line_warnings.append(
                {
                    "code": "ambiguous_station_name",
                    "message": (
                        f"线路 {line['lineFile']} 的候选名称 {key} 出现多条记录，"
                        "仅按候选名称配对，未推断物理站点"
                    ),
                    "lineFile": line["lineFile"],
                    "comparisonName": key,
                    "officialCount": len(official_group),
                    "githubCount": len(github_group),
                }
            )

    count = {
        "official": len(official_records),
        "github": len(github_records),
        "matched": len(matched),
        "officialOnly": len(official_only),
        "githubOnly": len(github_only),
    }
    return {
        "lineFile": line["lineFile"],
        "lineName": line["lineName"],
        "officialCategories": official_categories,
        "count": count,
        "officialCount": count["official"],
        "githubCount": count["github"],
        "matchedCount": count["matched"],
        "officialOnlyCount": count["officialOnly"],
        "githubOnlyCount": count["githubOnly"],
        "matched": matched,
        "officialOnly": official_only,
        "githubOnly": github_only,
        "ambiguousCategories": [],
        "unresolvedWarnings": line_warnings,
        "githubSource": line_source,
    }


def reconcile_candidates(
    official_path: InputValue,
    github_path: InputValue,
    alias_map: Mapping[str, Any] | None = None,
    *,
    line_aliases: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a provenance-preserving candidate reconciliation report.

    ``alias_map`` is keyed by GitHub line file or line name and maps to one or
    more exact official line categories.  An official-to-GitHub mapping is also
    accepted when its values identify GitHub lines.  No line-name fuzzy match is
    performed.
    """

    if alias_map is not None and line_aliases is not None:
        raise ValueError("只可提供一个 line alias mapping")
    mapping_input = line_aliases if line_aliases is not None else alias_map
    if mapping_input is None:
        mapping_input = DEFAULT_LINE_ALIAS_MAPPING

    official_document, official_source_path = _read_json(official_path)
    github_document, github_source_path = _read_json(github_path)
    official_records, official_warnings = _official_records(official_document)
    github_lines, github_warnings = _github_lines(github_document)
    mapping = _normalise_alias_mapping(mapping_input, github_lines)

    official_by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in official_records:
        official_by_category[record["lineName"]].append(record)

    category_to_files: dict[str, list[str]] = defaultdict(list)
    for line in github_lines:
        aliases = mapping.get(line["lineFile"], mapping.get(line["lineName"], []))
        for category in aliases:
            if line["lineFile"] not in category_to_files[category]:
                category_to_files[category].append(line["lineFile"])

    ambiguous_categories = [
        {"category": category, "lineFiles": sorted(files)}
        for category, files in sorted(category_to_files.items())
        if len(files) > 1
    ]
    unresolved_warnings: list[dict[str, Any]] = [*official_warnings, *github_warnings]
    unresolved_warnings.extend(
        {
            "code": "ambiguous_official_category",
            "message": f"官方线路类别 {item['category']} 映射到多个 GitHub 线路文件",
            **item,
        }
        for item in ambiguous_categories
    )

    lines_output: list[dict[str, Any]] = []
    known_categories = set(official_by_category)
    mapped_categories = set(category_to_files)
    unmapped_official_categories = []
    for category in sorted(known_categories - mapped_categories):
        records = official_by_category[category]
        unmapped_official_categories.append(
            {
                "category": category,
                "count": len(records),
                "officialOnly": [
                    {
                        **_station_item(record["stationName"], record, "official", {}),
                        "physicalStationId": None,
                    }
                    for record in records
                ],
            }
        )
        unresolved_warnings.append(
            {
                "code": "official_category_unmapped",
                "message": f"官方线路类别 {category} 没有显式 GitHub 线路映射",
                "category": category,
            }
        )

    github_source = _source_provenance(github_document)
    for line in github_lines:
        aliases = list(mapping.get(line["lineFile"], mapping.get(line["lineName"], [])))
        line_result = _line_reconciliation(
            line,
            aliases,
            official_by_category,
            github_source,
        )
        if not aliases:
            line_result["unresolvedWarnings"].append(
                {
                    "code": "github_line_unmapped",
                    "message": f"GitHub 线路 {line['lineFile']} 没有显式官方线路映射",
                    "lineFile": line["lineFile"],
                }
            )
        for category in aliases:
            if category not in known_categories:
                warning = {
                    "code": "official_category_missing",
                    "message": f"映射的官方线路类别 {category} 在官方候选中不存在",
                    "lineFile": line["lineFile"],
                    "category": category,
                }
                line_result["unresolvedWarnings"].append(warning)
        if line["lineFile"] in {file for item in ambiguous_categories for file in item["lineFiles"]}:
            line_result["ambiguousCategories"] = [
                item
                for item in ambiguous_categories
                if line["lineFile"] in item["lineFiles"]
            ]
        unresolved_warnings.extend(
            {**warning, "lineFile": line["lineFile"]}
            for warning in line_result["unresolvedWarnings"]
            if warning not in unresolved_warnings
        )
        lines_output.append(line_result)

    summary = {
        "lineCount": len(lines_output),
        "officialRecordCount": len(official_records),
        "githubRecordCount": sum(line["count"]["github"] for line in lines_output),
        "matchedCount": sum(line["count"]["matched"] for line in lines_output),
        "officialOnlyCount": sum(line["count"]["officialOnly"] for line in lines_output)
        + sum(item["count"] for item in unmapped_official_categories),
        "githubOnlyCount": sum(line["count"]["githubOnly"] for line in lines_output),
        "unmappedOfficialRecordCount": sum(
            item["count"] for item in unmapped_official_categories
        ),
        "ambiguousCategoryCount": len(ambiguous_categories),
        "unresolvedWarningCount": len(unresolved_warnings),
    }
    source = {
        "official": {
            "path": official_source_path,
            "provenance": _source_provenance(official_document),
        },
        "github": {
            "path": github_source_path,
            "provenance": github_source,
        },
    }
    return {
        "schema": SCHEMA,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source,
        "sources": source,
        "lineAliasMapping": mapping,
        "lines": lines_output,
        "unmappedOfficialCategories": unmapped_official_categories,
        "summary": summary,
        "ambiguousCategories": ambiguous_categories,
        "unresolvedWarnings": unresolved_warnings,
        "limitations": [
            "站点名称匹配仅用于候选对账，不推断物理站点 ID、换乘关系或运营方向。",
            "官方站点编码和 GitHub 原始站点记录均按来源原样保留。",
        ],
    }


def write_reconciliation_atomic(payload: Mapping[str, Any], output_path: str | Path) -> None:
    """Write a JSON report through a same-directory temporary file and replace."""

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=f".{output.name}.",
            suffix=".tmp",
            dir=output.parent,
            delete=False,
        ) as temporary:
            json.dump(payload, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, output)
    except BaseException:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


write_atomic_json = write_reconciliation_atomic


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--official",
        "--official-input",
        "--official-path",
        dest="official",
        type=Path,
        default=Path("data/normalized/official_station_candidates.json"),
    )
    parser.add_argument(
        "--github",
        "--github-input",
        "--github-path",
        dest="github",
        type=Path,
        default=Path("data/normalized/github_line_station_candidates.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/normalized/official_github_reconciliation.json"),
    )
    parser.add_argument(
        "--line-aliases",
        "--alias-map",
        type=Path,
        help="可选的显式线路映射 JSON 文件",
    )
    args = parser.parse_args(argv)
    alias_map: Mapping[str, Any] | None = None
    if args.line_aliases is not None:
        try:
            alias_map = json.loads(args.line_aliases.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as error:
            parser.error(f"线路映射无法读取: {error}")
    try:
        report = reconcile_candidates(args.official, args.github, alias_map)
        write_reconciliation_atomic(report, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(
        f"已生成候选对账：{args.output} "
        f"（{report['summary']['lineCount']} 条线路，"
        f"{report['summary']['matchedCount']} 条匹配）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
