"""Normalize an archived Beijing Subway schematic XML into map candidates."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


DEFAULT_XML = Path("data/raw/bjsubway_map/beijing.xml")
DEFAULT_OUTPUT = Path("data/normalized/official_operator_map.json")


def _coordinate(point: ET.Element, axis: str, context: str) -> float:
    try:
        value = float(point.attrib[axis])
        if math.isfinite(value):
            return value
    except (KeyError, ValueError):
        pass
    raise ValueError(f"{context} 的坐标 {axis} 无效")


def _parse_line(element: ET.Element) -> dict[str, Any]:
    name = element.get("lb", "").strip()
    code = element.get("lcode", "")
    if not name or not code.strip():
        raise ValueError("线网图线路缺少名称或编码")

    stations = []
    geometry = []
    for point in element.findall("p"):
        context = f"{name} 第 {len(geometry) + 1} 个图点"
        x = _coordinate(point, "x", context)
        y = _coordinate(point, "y", context)
        attributes = dict(point.attrib)
        geometry_point = {"x": x, "y": y, "stationSequenceIndex": None}

        if point.get("st") == "true":
            station_name = point.get("lb", "").strip()
            station_code = point.get("scode", "")
            if not station_name:
                raise ValueError(f"{context} 缺少站名")
            station_index = len(stations) + 1
            stations.append(
                {
                    "sequenceIndex": station_index,
                    "stationName": station_name,
                    "stationCode": station_code if station_code.strip() else None,
                    "schematicX": x,
                    "schematicY": y,
                    "sourceAttributes": attributes,
                }
            )
            geometry_point["stationSequenceIndex"] = station_index
        else:
            geometry_point["sourceAttributes"] = attributes

        geometry.append(geometry_point)

    if not stations:
        raise ValueError(f"{name} 缺少站点图元")
    return {
        "lineName": name,
        "lineCode": code,
        "sourceAttributes": dict(element.attrib),
        "stations": stations,
        "schematicGeometry": geometry,
    }


def build_operator_map(xml_path: str | Path) -> dict[str, Any]:
    """Read drawing order and source codes without assigning service status or identity."""
    path = Path(xml_path)
    payload = path.read_bytes()
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise ValueError(f"线网图 XML 无法解析: {path}: {error}") from error
    if root.tag != "sw":
        raise ValueError(f"线网图 XML 根元素应为 sw: {path}")

    lines = [_parse_line(element) for element in root.findall("l")]
    if not lines:
        raise ValueError(f"线网图 XML 缺少线路: {path}")
    if len({line["lineCode"] for line in lines}) != len(lines):
        raise ValueError(f"线网图 XML 包含重复线路编码: {path}")

    metadata_path = path.with_name("source.json")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    field_map = {
        "sourceId": "source_id",
        "url": "source_url",
        "provider": "provider",
        "collectedAt": "collected_at",
        "licenseStatus": "license_status",
    }
    if not isinstance(metadata, dict) or any(
        not isinstance(metadata.get(key), str) or not metadata[key].strip()
        for key in field_map.values()
    ):
        raise ValueError(f"线网图来源元数据缺少必需字段: {metadata_path}")

    sha256 = hashlib.sha256(payload).hexdigest()
    if metadata.get("sha256", sha256) != sha256:
        raise ValueError(f"线网图 XML 与来源元数据中的 SHA-256 不符: {path}")

    return {
        "schema": "metromind.operator_map_candidates.v1",
        "source": {
            **{field: metadata[key] for field, key in field_map.items()},
            "rawPath": path.as_posix(),
            "sha256": sha256,
            "sizeBytes": len(payload),
            "lastModified": metadata.get("last_modified"),
            "mapPageUrl": metadata.get("map_page_url"),
            "evidenceLevel": "A",
        },
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "transform": {"tool": "operator_map.py", "version": "1"},
        "coordinateSystem": {
            "type": "operator_schematic",
            "unit": "source_map_unit",
            "xDirection": "right",
            "yDirection": "down",
            "usage": "仅供该版本运营商示意图绘制和核对，无地理坐标系或比例尺。",
        },
        "summary": {
            "lineCount": len(lines),
            "lineStationCount": sum(len(line["stations"]) for line in lines),
            "schematicPointCount": sum(len(line["schematicGeometry"]) for line in lines),
        },
        "lines": lines,
        "limitations": [
            "XML 的图点先后顺序用于站序和画图，不能单独证明运营方向或列车停站序列。",
            "保留 XML 原始 loop、iu 等属性便于对账，运营状态需由运营公告或服务资料核实。",
            "来源站点编码以线路为上下文保留，缺失编码为 null，未推断物理站点或换乘关系。",
        ],
    }


def _write_json(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as temporary:
            temp_path = Path(temporary.name)
            json.dump(document, temporary, ensure_ascii=False, indent=2, allow_nan=False)
            temporary.write("\n")
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", type=Path, default=DEFAULT_XML)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        document = build_operator_map(args.xml)
        _write_json(args.output, document)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    summary = document["summary"]
    print(
        f"线网图候选已生成：{args.output}（{summary['lineCount']} 条线路，"
        f"{summary['lineStationCount']} 个线路站位）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
