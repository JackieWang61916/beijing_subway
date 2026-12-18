"""Build an evidence-backed roster and ordered station candidates for Beijing."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import Any, Mapping

from .candidate_reconciliation import _comparison_name, write_atomic_json


ROSTER_SCHEMA = "metromind.beijing_operating_lines.v1"
SCHEMA = "metromind.beijing_line_coverage.v1"


def _records(value: Any, label: str) -> list[Mapping[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(record, Mapping) for record in value):
        raise ValueError(f"{label} 必须是对象数组")
    return value


def _nonempty_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} 必须是非空字符串")
    return value


def _index(
    records: list[Mapping[str, Any]], field: str, label: str
) -> dict[str, Mapping[str, Any]]:
    by_key = {}
    for record in records:
        key = _nonempty_text(record.get(field), f"{label}.{field}")
        if key in by_key:
            raise ValueError(f"{label}.{field} 重复：{key}")
        by_key[key] = record
    return by_key


def _evidence_source_ids(record: Mapping[str, Any], sources: Mapping[str, Any], label: str) -> None:
    source_ids = record.get("sourceIds")
    if not isinstance(source_ids, list) or not source_ids or any(
        not isinstance(source_id, str) or source_id not in sources for source_id in source_ids
    ):
        raise ValueError(f"{label}.sourceIds 必须引用线路名录中的来源")


def _station_evidence(
    reconciled_line: Mapping[str, Any],
) -> tuple[dict[str, list[Mapping[str, Any]]], dict[str, list[Mapping[str, Any]]]]:
    matched = defaultdict(list)
    exact = defaultdict(list)
    for item in reconciled_line.get("matched", []):
        record = item["official"]
        matched[item["comparisonName"]].append(record)
        exact[record["stationName"]].append(record)
    for item in reconciled_line.get("officialOnly", []):
        record = item["official"]
        name = item["comparisonName"]
        if name in matched:
            matched[name].append(record)
        exact[record["stationName"]].append(record)
    return matched, exact


def _station_events(
    events: list[Mapping[str, Any]],
) -> dict[str, list[Mapping[str, Any]]]:
    by_name = defaultdict(list)
    for event in events:
        if event["entityType"] == "line_station":
            by_name[event["stationName"]].append(event)
        elif event["entityType"] == "line_section":
            event_evidence = {key: value for key, value in event.items() if key != "stationsInSection"}
            for station in event.get("stationsInSection", []):
                if "status" in station:
                    by_name[station["stationName"]].append({**event_evidence, **station})
    return by_name


def _operational_status(events: list[Mapping[str, Any]], as_of: date) -> str:
    dated_statuses = [
        (date.fromisoformat(event["effectiveFrom"]), event["status"]) for event in events
    ]
    current = [(when, status) for when, status in dated_statuses if when <= as_of]
    if not current:
        return "unverified"
    latest = max(when for when, _ in current)
    latest_statuses = {status for when, status in current if when == latest}
    return latest_statuses.pop() if len(latest_statuses) == 1 else "unverified"


def _build_line(
    line: Mapping[str, Any],
    candidate: Mapping[str, Any],
    sources: Mapping[str, Any],
    as_of: date,
    candidate_source: Mapping[str, Any],
    reconciled: Mapping[str, Any],
    events: list[Mapping[str, Any]],
    unresolved: list[Mapping[str, Any]],
) -> dict[str, Any]:
    candidate_file = line["candidateFile"]
    stations = _records(candidate.get("stations"), f"{candidate_file}.stations")
    if len(stations) < 2:
        raise ValueError(f"{candidate_file}.stations 至少需要两个站点名称")
    station_names = [
        _nonempty_text(station.get("name"), f"{candidate_file}.stations[{index}].name")
        for index, station in enumerate(stations)
    ]
    overrides = _index(
        _records(line.get("stationOverrides", []), f"{candidate_file}.stationOverrides"),
        "candidateName",
        f"{candidate_file}.stationOverrides",
    )
    for name, override in overrides.items():
        if station_names.count(name) != 1:
            raise ValueError(f"{candidate_file}.stationOverrides 必须匹配唯一候选站：{name}")
        _nonempty_text(override.get("officialName"), f"{candidate_file}.stationOverrides.officialName")
        _evidence_source_ids(override, sources, f"{candidate_file}.stationOverrides")
    placements = _index(
        _records(line.get("stationNotices", []), f"{candidate_file}.stationNotices"),
        "name",
        f"{candidate_file}.stationNotices",
    )
    for placement in placements.values():
        between = placement.get("between")
        if not isinstance(between, list) or len(between) != 2 or not all(
            isinstance(neighbor, str) and neighbor.strip() for neighbor in between
        ):
            raise ValueError(f"{candidate_file}.stationNotices.between 必须提供两个邻站名称")
        _evidence_source_ids(placement, sources, f"{candidate_file}.stationNotices")

    matched, exact_official_records = _station_evidence(reconciled)
    events_by_name = _station_events(events)
    ordered_candidates = []
    represented_names = set(station_names)
    for station, name in zip(stations, station_names):
        result = dict(station)
        records = list(matched.get(_comparison_name(name), []))
        station_events = list(events_by_name.get(name, []))
        if name in overrides:
            override = overrides[name]
            official_name = override["officialName"]
            represented_names.add(official_name)
            records.extend(record for record in exact_official_records.get(official_name, []) if record not in records)
            if official_name != name:
                station_events.extend(events_by_name.get(official_name, []))
            result.update(officialName=official_name, nameReviewSourceIds=override["sourceIds"])
        if name in placements:
            result["placementEvidence"] = placements[name]
        result.update(
            officialRecords=records,
            operationalStatus=_operational_status(station_events, as_of),
            operationalEvents=station_events,
        )
        ordered_candidates.append(result)

    notices = []
    for name in dict.fromkeys([*events_by_name, *placements]):
        if name not in represented_names:
            station_events = events_by_name.get(name, [])
            notice = {
                "stationName": name,
                "status": _operational_status(station_events, as_of),
                "operationalEvents": station_events,
            }
            if name in placements:
                notice["placementEvidence"] = placements[name]
            notices.append(notice)

    return {
        **line,
        "officialLineEvidence": {
            "sourceIds": line["sourceIds"],
            "officialCategories": reconciled.get("officialCategories", []),
            "officialOnlyRecords": reconciled.get("officialOnly", []),
            "events": events,
            "unresolved": unresolved,
        },
        "candidateSource": {
            **candidate_source,
            **candidate.get("source", {}),
            **{key: candidate[key] for key in ("lineName", "sourceBlobSha", "commitSha", "dataCutoff") if key in candidate},
            "lineFile": candidate_file,
        },
        "stations": ordered_candidates,
        "officialOnlyStationNotices": notices,
    }


def build_line_coverage(
    roster: Mapping[str, Any],
    candidates: Mapping[str, Any],
    reconciliation: Mapping[str, Any],
    overlay: Mapping[str, Any],
) -> dict[str, Any]:
    """Join a verified operating roster to source-order candidates and official evidence."""
    if roster.get("schema") != ROSTER_SCHEMA:
        raise ValueError(f"线路名录 schema 必须为 {ROSTER_SCHEMA}")
    as_of = date.fromisoformat(_nonempty_text(roster.get("asOf"), "线路名录.asOf"))
    sources = _records(roster.get("sources"), "线路名录.sources")
    sources_by_id = _index(sources, "sourceId", "线路名录.sources")
    roster_lines = _records(roster.get("lines"), "线路名录.lines")
    if not roster_lines:
        raise ValueError("线路名录.lines 不能为空")
    _index(roster_lines, "id", "线路名录.lines")
    roster_files = _index(roster_lines, "candidateFile", "线路名录.lines")
    for name in roster_files:
        if PureWindowsPath(name).name != name or name in {".", ".."}:
            raise ValueError(f"candidateFile 必须为文件名：{name}")
    candidate_lines = _index(_records(candidates.get("lines"), "GitHub 候选.lines"), "lineFile", "GitHub 候选.lines")
    missing = sorted(roster_files.keys() - candidate_lines.keys())
    extra = sorted(candidate_lines.keys() - roster_files.keys())
    if missing or extra:
        raise ValueError(f"线路名录与候选文件不一致，缺少：{', '.join(missing) or '无'}，多出：{', '.join(extra) or '无'}")

    reconciled_lines = _index(
        _records(reconciliation.get("lines"), "官方对账.lines"), "lineFile", "官方对账.lines"
    )
    overlay_events = _records(overlay.get("events"), "运营状态.events")
    overlay_unresolved = _records(overlay.get("unresolved", []), "运营状态.unresolved")
    roster_names = _index(roster_lines, "name", "线路名录.lines")
    warnings = list(reconciliation.get("unresolvedWarnings", []))
    unmapped_notices = [entry for entry in [*overlay_events, *overlay_unresolved] if entry["lineName"] not in roster_names]
    for name in sorted({entry["lineName"] for entry in unmapped_notices}):
        warnings.append({"code": "operational_line_unmapped", "lineName": name})
    candidate_source = candidates.get("source", {})

    lines = []
    line_section_count = 0
    for line in roster_lines:
        candidate_file = line["candidateFile"]
        _nonempty_text(line.get("mode"), f"{candidate_file}.mode")
        _evidence_source_ids(line, sources_by_id, candidate_file)
        if "sections" in line:
            sections = _records(line["sections"], f"{candidate_file}.sections")
            if not sections:
                raise ValueError(f"{candidate_file}.sections 不能为空")
            line_section_count += len(sections)
        else:
            line_section_count += 1
        if candidate_file not in reconciled_lines:
            warnings.append({"code": "line_without_reconciliation", "lineFile": candidate_file})
        lines.append(
            _build_line(
                line,
                candidate_lines[candidate_file],
                sources_by_id,
                as_of,
                candidate_source,
                reconciled_lines.get(candidate_file, {}),
                [event for event in overlay_events if event["lineName"] == line["name"]],
                [entry for entry in overlay_unresolved if entry["lineName"] == line["name"]],
            )
        )

    return {
        "schema": SCHEMA,
        "cityId": "beijing",
        "asOf": roster["asOf"],
        "coverageScope": {
            "lineCountBasis": "按运营名录中的线路服务计数，工程分段另计。",
            "stationOrder": "按 GitHub 固定快照保留原名称、站序和候选站距。",
            "officialStationMatching": "官方站点记录按线路及名称关联，保留重复记录与来源。",
            "operationalStatusAsOf": overlay.get("asOf"),
        },
        "sources": {
            "operatingRoster": sources,
            "candidateSnapshot": candidate_source,
            "officialReconciliation": reconciliation.get("source", {}),
            "operationalOverlay": overlay.get("sources", []),
        },
        "summary": {
            "lineCount": len(lines),
            "lineSectionCount": line_section_count,
            "candidateStationInstanceCount": sum(len(line["stations"]) for line in lines),
            "officialOnlyStationNoticeCount": sum(len(line["officialOnlyStationNotices"]) for line in lines),
            "warningCount": len(warnings),
        },
        "warnings": warnings,
        "unmappedOperationalNotices": unmapped_notices,
        "lines": lines,
    }


def _load_document(path: Path) -> Mapping[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(document, Mapping):
        raise ValueError(f"{path} 必须是 JSON 对象")
    return document


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    normalized = Path("data/normalized")
    parser.add_argument("--roster", type=Path, default=Path("data/beijing/operating_lines.json"))
    parser.add_argument("--candidates", type=Path, default=normalized / "github_json5_line_candidates.json")
    parser.add_argument("--reconciliation", type=Path, default=normalized / "official_github_reconciliation.json")
    parser.add_argument("--overlay", type=Path, default=normalized / "official_operational_status_overlay.json")
    parser.add_argument("--output", type=Path, default=normalized / "beijing_line_coverage.json")
    args = parser.parse_args(argv)
    try:
        report = build_line_coverage(
            _load_document(args.roster),
            _load_document(args.candidates),
            _load_document(args.reconciliation),
            _load_document(args.overlay),
        )
        write_atomic_json(report, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    summary = report["summary"]
    print(f"已生成北京线路覆盖：{args.output}（{summary['lineCount']} 条运营线路，{summary['candidateStationInstanceCount']} 条候选线路站点记录）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
