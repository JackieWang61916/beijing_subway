"""Normalize the official Beijing rail station CSV into a provenance-preserving candidate layer."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import tempfile
import zipfile
import posixpath
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_HEADER_ALIASES = {
    "lineName": ("线路名称", "线路名"),
    "stationCode": ("站点编码", "车站编码"),
    "stationName": ("站点名称", "车站名"),
}


def _decode_csv(path: Path) -> str:
    payload = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"无法识别 CSV 编码（尝试 UTF-8-SIG/GB18030）: {path}")


def parse_station_csv(path: str | Path) -> list[dict[str, Any]]:
    """Parse UTF-8/BOM or GB18030 station CSV, preserving source order and code text."""

    source = Path(path)
    text = _decode_csv(source)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError(f"CSV 缺少表头: {source}")

    headers = {str(name).strip().lstrip("\ufeff"): name for name in reader.fieldnames}
    selected: dict[str, str] = {}
    missing: list[str] = []
    for target, aliases in _HEADER_ALIASES.items():
        source_header = next((headers[name] for name in aliases if name in headers), None)
        if source_header is None:
            missing.append("/".join(aliases))
        else:
            selected[target] = source_header
    if missing:
        raise ValueError(f"CSV 缺少必需字段: {', '.join(missing)}")

    records: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for row_index, row in enumerate(reader, start=2):
        line_name = (row.get(selected["lineName"]) or "").strip()
        station_code = (row.get(selected["stationCode"]) or "").strip()
        station_name = (row.get(selected["stationName"]) or "").strip()
        if not line_name or not station_code or not station_name:
            raise ValueError(f"CSV 第 {row_index} 行存在空的线路名、站点编码或站点名称")
        pair = (line_name, station_code)
        if pair in seen_pairs:
            raise ValueError(f"CSV 第 {row_index} 行出现重复线路-站点编码: {pair}")
        seen_pairs.add(pair)
        records.append(
            {
                "lineName": line_name,
                "stationCode": station_code,
                "stationName": station_name,
                "sourceRowIndex": row_index,
            }
        )
    return records


def _xlsx_column_index(cell_reference: str) -> int:
    letters = "".join(character for character in cell_reference if character.isalpha())
    value = 0
    for character in letters.upper():
        value = value * 26 + ord(character) - ord("A") + 1
    return value - 1


def parse_station_xlsx(path: str | Path) -> list[dict[str, Any]]:
    """Read the first worksheet of an XLSX using only zipfile and ElementTree."""

    source = Path(path)
    main_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    package_rel_ns = "{http://schemas.openxmlformats.org/package/2006/relationships}"

    try:
        with zipfile.ZipFile(source) as archive:
            names = set(archive.namelist())
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in names:
                shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                for item in shared_root.findall(f"{main_ns}si"):
                    shared_strings.append(
                        "".join(node.text or "" for node in item.iter(f"{main_ns}t"))
                    )

            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            first_sheet = workbook.find(f"{main_ns}sheets/{main_ns}sheet")
            if first_sheet is None:
                raise ValueError(f"XLSX 没有工作表: {source}")
            relationship_id = first_sheet.attrib.get(f"{rel_ns}id")
            relationships = ET.fromstring(
                archive.read("xl/_rels/workbook.xml.rels")
            )
            target = None
            for relation in relationships.findall(f"{package_rel_ns}Relationship"):
                if relation.attrib.get("Id") == relationship_id:
                    target = relation.attrib.get("Target")
                    break
            if not target:
                raise ValueError(f"XLSX 首个工作表缺少关系目标: {source}")
            sheet_path = (
                target.lstrip("/")
                if target.startswith("/")
                else posixpath.normpath(posixpath.join("xl", target))
            )
            sheet_root = ET.fromstring(archive.read(sheet_path))
            sheet_data = sheet_root.find(f"{main_ns}sheetData")
            if sheet_data is None:
                raise ValueError(f"XLSX 首个工作表为空: {source}")

            matrix: list[list[str]] = []
            for row in sheet_data.findall(f"{main_ns}row"):
                values: list[str] = []
                for cell in row.findall(f"{main_ns}c"):
                    index = _xlsx_column_index(cell.attrib.get("r", "A1"))
                    while len(values) <= index:
                        values.append("")
                    cell_type = cell.attrib.get("t")
                    if cell_type == "s":
                        value_node = cell.find(f"{main_ns}v")
                        raw_index = value_node.text if value_node is not None else ""
                        value = shared_strings[int(raw_index)] if raw_index else ""
                    elif cell_type == "inlineStr":
                        value = "".join(
                            node.text or "" for node in cell.iter(f"{main_ns}t")
                        )
                    else:
                        value_node = cell.find(f"{main_ns}v")
                        value = value_node.text if value_node is not None else ""
                    values[index] = value
                matrix.append(values)
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError, ValueError) as error:
        if isinstance(error, ValueError) and str(error).startswith("XLSX"):
            raise
        raise ValueError(f"XLSX 文件无法解析: {source}: {error}") from error

    if not matrix:
        raise ValueError(f"XLSX 缺少表头: {source}")
    headers = [value.strip().lstrip("\ufeff") for value in matrix[0]]
    selected: dict[str, int] = {}
    missing: list[str] = []
    for target, aliases in _HEADER_ALIASES.items():
        index = next((headers.index(alias) for alias in aliases if alias in headers), None)
        if index is None:
            missing.append("/".join(aliases))
        else:
            selected[target] = index
    if missing:
        raise ValueError(f"XLSX 缺少必需字段: {', '.join(missing)}")

    records: list[dict[str, Any]] = []
    for row_index, values in enumerate(matrix[1:], start=2):
        def get_value(field: str) -> str:
            index = selected[field]
            return values[index].strip() if index < len(values) else ""

        line_name = get_value("lineName")
        station_code = get_value("stationCode")
        station_name = get_value("stationName")
        if not line_name and not station_code and not station_name:
            continue
        if not line_name or not station_code or not station_name:
            raise ValueError(f"XLSX 第 {row_index} 行存在空的线路名、站点编码或站点名称")
        records.append(
            {
                "lineName": line_name,
                "stationCode": station_code,
                "stationName": station_name,
                "sourceRowIndex": row_index,
            }
        )
    return records


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1]


def parse_station_rdf(path: str | Path) -> list[dict[str, Any]]:
    """Parse the public platform's RDF serialization using the standard library."""

    source = Path(path)
    try:
        root = ET.parse(source).getroot()
    except (OSError, ET.ParseError) as error:
        raise ValueError(f"RDF 文件无法解析: {source}: {error}") from error

    records: list[dict[str, Any]] = []
    for description in root.iter():
        if _local_name(description.tag) != "Description":
            continue
        values: dict[str, str] = {}
        for child in list(description):
            name = _local_name(child.tag)
            if name in {"线路名", "线路名称"}:
                values["lineName"] = (child.text or "").strip()
            elif name in {"站点编码", "车站编码"}:
                values["stationCode"] = (child.text or "").strip()
            elif name in {"车站名", "站点名称"}:
                values["stationName"] = (child.text or "").strip()
        if all(values.get(key) for key in ("lineName", "stationCode", "stationName")):
            records.append(
                {
                    **values,
                    "sourceRowIndex": len(records) + 1,
                }
            )
    return records


def _normalized_code(value: str) -> str:
    return value.lstrip("0") or "0" if value.isdigit() else value


def _record_key(record: dict[str, Any], *, normalize_code: bool) -> tuple[str, str, str]:
    code = record["stationCode"]
    if normalize_code:
        code = _normalized_code(code)
    return record["lineName"], code, record["stationName"]


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compare_record_sets(
    csv_records: list[dict[str, Any]],
    rdf_records: list[dict[str, Any]],
) -> dict[str, Any]:
    csv_exact = {_record_key(row, normalize_code=False) for row in csv_records}
    rdf_exact = {_record_key(row, normalize_code=False) for row in rdf_records}
    csv_normalized = {_record_key(row, normalize_code=True) for row in csv_records}
    rdf_normalized = {_record_key(row, normalize_code=True) for row in rdf_records}
    csv_codes = {
        _record_key(row, normalize_code=True): row["stationCode"]
        for row in csv_records
    }
    rdf_codes = {
        _record_key(row, normalize_code=True): row["stationCode"]
        for row in rdf_records
    }
    shared_keys = csv_normalized & rdf_normalized
    padding_differences = sum(
        csv_codes[key] != rdf_codes[key] for key in shared_keys
    )

    return {
        "csvRecordCount": len(csv_records),
        "rdfRecordCount": len(rdf_records),
        "identical": csv_normalized == rdf_normalized,
        "exactIdenticalIncludingCodePadding": csv_exact == rdf_exact,
        "codePaddingOnlyDifferences": padding_differences,
        "csvOnly": sorted(csv_normalized - rdf_normalized),
        "rdfOnly": sorted(rdf_normalized - csv_normalized),
    }


def build_candidate(
    records: list[dict[str, Any]],
    source_file: str,
) -> dict[str, Any]:
    source_path = Path(source_file)
    by_line: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_name: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in records:
        by_line[row["lineName"]].append(row)
        by_name[row["stationName"]].append(
            {"lineName": row["lineName"], "stationCode": row["stationCode"]}
        )

    name_groups = []
    for station_name, matches in sorted(by_name.items()):
        line_names = sorted({item["lineName"] for item in matches})
        if len(line_names) > 1:
            name_groups.append(
                {
                    "stationName": station_name,
                    "records": matches,
                    "physicalIdentityStatus": (
                        "unresolved_same_name_is_not_proof_of_same_physical_station"
                    ),
                }
            )

    return {
        "schema": "metromind.official_station_candidates.v1",
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
        "source": {
            "sourceId": "beijing_open_rail_stations",
            "sourceFile": source_file,
            "rawFile": source_path.as_posix(),
            "rawSha256": _sha256_file(source_path),
            "datasetUpdatedAt": "2026-08-06",
            "evidenceLevel": "A",
            "licenseStatus": (
                "open_with_attribution_registration_and_application_filing_requirements"
            ),
        },
        "transform": {
            "tool": "official_station_import.py",
            "version": "1",
            "fieldMapping": "data/sources/field_mapping.md",
            "reviewStatus": "candidate_unreviewed",
        },
        "summary": {
            "recordCount": len(records),
            "lineCategoryCount": len(by_line),
            "uniqueStationCodes": len({row["stationCode"] for row in records}),
            "exactStationNameCount": len(by_name),
            "sameNameAcrossMultipleLinesCount": len(name_groups),
            "physicalStationCount": None,
        },
        "lineStationCandidates": [
            {
                **row,
                "sourceId": "beijing_open_rail_stations",
                "evidenceLevel": "A",
                "reviewStatus": "unreviewed",
            }
            for row in records
        ],
        "stationNameGroups": name_groups,
    }


def _atomic_json_write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary:
            json.dump(value, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)
    except BaseException:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path("data/raw/beijing_open_data/市交通委-轨道站点信息（出行）.csv"),
    )
    parser.add_argument(
        "--rdf",
        type=Path,
        default=Path("data/raw/beijing_open_data/北京市交通委员会-轨道站点信息（出行）.rdf"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/normalized/official_station_candidates.json"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/normalized/official_station_serialization_check.json"),
    )
    parser.add_argument(
        "--xlsx",
        type=Path,
        nargs="*",
        default=[],
        help="Optional XLSX exports to compare with the primary CSV",
    )
    args = parser.parse_args(argv)

    try:
        csv_records = parse_station_csv(args.csv)
        candidate = build_candidate(csv_records, args.csv.as_posix())
        rdf_records = parse_station_rdf(args.rdf) if args.rdf.is_file() else []
        comparisons: dict[str, Any] = {}
        if rdf_records:
            comparisons["rdf"] = compare_record_sets(csv_records, rdf_records)
        for xlsx_path in args.xlsx:
            xlsx_records = parse_station_xlsx(xlsx_path)
            comparisons[xlsx_path.name] = compare_record_sets(
                csv_records, xlsx_records
            )
        if comparisons:
            candidate["source"]["serializationCrossChecks"] = comparisons
            _atomic_json_write(args.report, comparisons)
        _atomic_json_write(args.output, candidate)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(
        f"候选站点记录已生成：{args.output} "
        f"（{candidate['summary']['recordCount']} 条记录，"
        f"{candidate['summary']['lineCategoryCount']} 个线路/服务类别）"
    )
    if comparisons:
        for name, result in comparisons.items():
            print(f"{name} 与 CSV 记录一致：{result['identical']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
