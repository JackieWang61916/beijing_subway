"""Audit timetable departure events against adjacent-stop operator run-time observations.

This produces candidate temporal alignments only. It does not infer physical
train identity or create production-ready scheduled ride connections.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
import tempfile
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .fastest_route_quality import _percentile, _sha256, _strip_line_qualified_station
from .operator_route_observations import read_archive


BASELINE_VERSION = "2026-12-10-v0"
BASELINE = Path("data/baselines") / BASELINE_VERSION
V6_INDEX = Path("data/staging/fastest_route/2026-12-10-v6/timetable_index.sqlite")
DEFAULT_OUTPUT = Path("data/staging/fastest_route/2026-12-11-v8")
SCHEMA = "metromind.trip_connection_audit.v1"
INDEX_SCHEMA = "metromind.next_departure_index.v1"
EVENT_COUNTS = (
    "originEventCount", "destinationEventCount", "alignedEventCount",
    "originEventsWithoutRouteAssignment", "originEventsWithoutCompatibleDestinationRoute",
    "originEventsWithoutLaterSameRouteDeparture", "uniqueDestinationEventCount",
    "reusedDestinationEventCount", "originsSharingDestinationEvent", "midnightClockToExtendedHourCount",
)


def _gap_summary(gaps: list[int]) -> dict[str, int | float | None]:
    return {
        "min": min(gaps, default=None),
        "median": statistics.median(gaps) if gaps else None,
        "p90": _percentile(gaps, 0.9),
        "max": max(gaps, default=None),
    }


def timetable_directions(payload: dict[str, Any], stops: list[str]) -> list[str]:
    """Find directions consistent with the full observed path in timetable names."""
    if len(stops) < 2:
        return []
    stations = [row["name"] for row in payload["stations"]]
    matches = []
    for name, config in payload["train_routes"].items():
        order = stations[::-1] if config.get("reversed") else stations[:]
        if config.get("end_circle"):
            # At a terminal loop, both routes traverse the terminal tail in the
            # same order. The approach to the junction disambiguates them.
            split = order.index(config["end_circle_start"]) + 1
            order[split:] = reversed(order[split:])
        if payload.get("loop"):
            order += order[:len(stops) - 1]
        if any(order[i:i + len(stops)] == stops for i in range(len(order) - len(stops) + 1)):
            matches.append(name)
    return matches


def _sample_alignments(matches, uses, gaps, run_seconds):
    """Keep the largest gap and the first collision visible within the sample cap."""
    if not matches:
        return []
    selected = {gaps.index(max(gaps))}
    shared = next((key for key, count in uses.items() if count > 1), None)
    if shared is not None:
        selected.update([i for i, match in enumerate(matches) if match[3] == shared][:2])
    for index in range(len(matches)):
        if len(selected) >= 12:
            break
        selected.add(index)
    samples = []
    for index in sorted(selected):
        origin, route, destination, key = matches[index]
        samples.append({
            "originEventId": origin.get("eventId"),
            "destinationEventId": destination.get("eventId"),
            "destinationUseCount": uses[key],
            "originDepartureTime": origin.get("departureTime"),
            "destinationDepartureTime": destination.get("departureTime"),
            "estimatedArrivalServiceSecond": int(origin["departureMinute"]) * 60 + run_seconds,
            "routeName": route,
            "plannerRunSeconds": run_seconds,
            "scheduleAlignmentGapSeconds": gaps[index],
            "originDerivationStatus": origin.get("derivationStatus"),
            "destinationDerivationStatus": destination.get("derivationStatus"),
            "originRouteMappingStatus": origin.get("routeMappingStatus"),
            "destinationRouteMappingStatus": destination.get("routeMappingStatus"),
        })
    return samples


def analyze_departure_pair(
    origin_events: list[dict[str, Any]],
    destination_events: list[dict[str, Any]],
    planner_run_seconds: int,
    *,
    gap_pool: list[int] | None = None,
) -> dict[str, Any]:
    """Find next same-route destination departure after each estimated arrival.

    The resulting gap is only a schedule-alignment residual (possibly dwell,
    timetable rounding, or a different train). It is never proof of same trip.
    """
    if type(planner_run_seconds) is not int or planner_run_seconds <= 0:
        raise ValueError("planner_run_seconds 必须为正整数")

    destination_by_route: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in destination_events:
        for route in set(event.get("routeNames") or []):
            destination_by_route[route].append(event)
    for events in destination_by_route.values():
        events.sort(key=lambda item: (int(item["departureMinute"]), item.get("eventId", "")))

    gaps: list[int] = []
    matches = []
    destination_uses = Counter()
    midnight_crossings = 0
    unassigned = 0
    incompatible = 0
    no_later_departure = 0
    for origin in origin_events:
        routes = sorted(set(origin.get("routeNames") or []))
        if not routes:
            unassigned += 1
            continue
        origin_minute = int(origin["departureMinute"])
        expected_arrival = origin_minute * 60 + planner_run_seconds
        best: tuple[int, str, dict[str, Any]] | None = None
        had_route = False
        for route in routes:
            options = destination_by_route.get(route)
            if not options:
                continue
            had_route = True
            pos = bisect_left(options, expected_arrival, key=lambda row: int(row["departureMinute"]) * 60)
            if pos == len(options):
                continue
            destination = options[pos]
            destination_second = int(destination["departureMinute"]) * 60
            if best is None or destination_second < best[0]:
                best = (destination_second, route, destination)
        if best is None:
            if had_route:
                no_later_departure += 1
            else:
                incompatible += 1
            continue
        destination_second, route, destination = best
        gap = destination_second - expected_arrival
        gaps.append(gap)
        key = destination.get("eventId", id(destination))
        destination_uses[key] += 1
        matches.append((origin, route, destination, key))
        if 0 <= origin_minute < 60 and destination_second >= 24 * 3600:
            midnight_crossings += 1

    if gap_pool is not None:
        gap_pool.extend(gaps)
    shared_counts = [count for count in destination_uses.values() if count > 1]
    return {
        "originEventCount": len(origin_events),
        "destinationEventCount": len(destination_events),
        "alignedEventCount": len(gaps),
        "originEventsWithoutRouteAssignment": unassigned,
        "originEventsWithoutCompatibleDestinationRoute": incompatible,
        "originEventsWithoutLaterSameRouteDeparture": no_later_departure,
        "uniqueDestinationEventCount": len(destination_uses),
        "reusedDestinationEventCount": len(shared_counts),
        "originsSharingDestinationEvent": sum(shared_counts),
        "midnightClockToExtendedHourCount": midnight_crossings,
        "alignmentGapSeconds": _gap_summary(gaps),
        "physicalTripIdentity": "not_proven",
        "samples": _sample_alignments(matches, destination_uses, gaps, planner_run_seconds),
        "status": (
            "schedule_alignment_candidates_not_trip_identity"
            if gaps else "no_route_compatible_schedule_alignment"
        ),
    }


def _load_index_events(index: sqlite3.Connection, line_id: str, station: str,
                       direction: str, date_group: str) -> list[dict[str, Any]]:
    rows = index.execute(
        """
        SELECT event_id, departure_minute, departure_time, route_names_json,
               route_mapping_status, derivation_status, source_commit, license
        FROM departure_events
        WHERE line_id=? AND station=? AND direction=? AND date_group=?
        ORDER BY departure_minute, event_id
        """,
        (line_id, station, direction, date_group),
    )
    return [{
        "eventId": row[0],
        "departureMinute": row[1],
        "departureTime": row[2],
        "routeNames": json.loads(row[3]),
        "routeMappingStatus": row[4],
        "derivationStatus": row[5],
        "sourceCommit": row[6],
        "license": row[7],
    } for row in rows]


def _station_keys(payload: dict[str, Any], aliases: dict[str, str]) -> dict[str, str]:
    """Resolve names locally to one line, retaining the original index key."""
    raw_names = defaultdict(list)
    for station in payload["stations"]:
        raw = station["name"]
        name = _strip_line_qualified_station(raw, payload.get("name"))
        raw_names[aliases.get(raw, name)].append(raw)
    return {name: candidates[0] for name, candidates in raw_names.items() if len(candidates) == 1}


def _audit_observations(database, index, observations):
    line_codes = dict(database.execute("SELECT operator_map_code, line_id FROM lines"))
    line_names = dict(database.execute("SELECT line_id, name FROM lines"))
    station_counts = Counter(database.execute("SELECT line_id, station_name FROM line_stations"))
    roster = json.loads(database.execute(
        "SELECT value_json FROM dataset_metadata WHERE key='roster'"
    ).fetchone()[0])
    overrides = {
        line["id"]: {row["candidateName"]: row["officialName"] for row in line.get("stationOverrides", [])}
        for line in roster["lines"]
    }
    services = {
        line_id: json.loads(payload)
        for line_id, payload in database.execute("SELECT line_id, payload_json FROM service_candidates")
    }
    calendars = defaultdict(list)
    for line_id, group in index.execute(
        "SELECT DISTINCT line_id, date_group FROM departure_events ORDER BY line_id, date_group"
    ):
        calendars[line_id].append(group)

    records = []
    totals = Counter()
    reason_counts = Counter()
    group_totals = defaultdict(Counter)
    gaps = []
    for observation in observations:
        code = observation["expectedLineCode"]
        line_id = line_codes.get(code) or line_codes.get(code.lstrip("0"))
        service = services.get(line_id)
        names = _station_keys(service, overrides.get(line_id, {})) if service else {}
        stops = observation["stops"]
        path = [names.get(stop["stationName"]) for stop in stops if stop["stopping"]]
        directions = timetable_directions(service, path) if service and all(path) else []
        direction = directions[0] if len(directions) == 1 else None
        query_id = observation["id"]
        for edge, start, end in zip(observation["edges"], stops[:-1], stops[1:], strict=True):
            origin, destination = edge["fromStation"], edge["toStation"]
            seconds = edge["plannerDeltaSec"]
            record = {
                "observationId": query_id,
                "lineCode": code,
                "lineId": line_id,
                "lineName": line_names.get(line_id),
                "queryDirection": query_id.rsplit("-", 1)[-1],
                "timetableDirection": direction,
                "fromStation": origin,
                "toStation": destination,
                "fromTimetableStation": names.get(origin),
                "toTimetableStation": names.get(destination),
                "plannerRunSeconds": seconds,
                "physicalTripIdentity": "not_proven",
                "timingSemantics": "operator_planner_elapsed_seconds_difference",
            }
            records.append(record)
            if not line_id:
                record["status"] = "operator_line_code_unmapped"
            elif not start["stopping"] or not end["stopping"]:
                record["status"] = "non_stopping_endpoint"
            elif any(station_counts[line_id, station] != 1 or station not in names
                     for station in (origin, destination)):
                record["status"] = "station_identity_ambiguous"
            elif not direction:
                record["status"] = "timetable_direction_ambiguous" if directions else "timetable_direction_unmapped"
            elif type(seconds) is not int or seconds <= 0:
                record["status"] = "invalid_planner_run_time"
            elif not calendars[line_id]:
                record["status"] = "no_index_date_group"
            else:
                record["status"] = "audited_schedule_alignment_only"
                per_date = {}
                for date_group in calendars[line_id]:
                    origin_events = _load_index_events(index, line_id, names[origin], direction, date_group)
                    destination_events = _load_index_events(index, line_id, names[destination], direction, date_group)
                    report = analyze_departure_pair(origin_events, destination_events, seconds, gap_pool=gaps)
                    per_date[date_group] = report
                    reason_counts[f"{date_group}:{report['status']}"] += 1
                    for key in EVENT_COUNTS:
                        group_totals[date_group][key] += report[key]
                        totals[key] += report[key]
                record["dateGroups"] = per_date
                continue
            reason_counts[record["status"]] += 1

    return records, {
        "auditedAdjacentPairs": len(records),
        "evaluatedSchedulePairRecords": sum("dateGroups" in row for row in records),
        "matchedSchedulePairRecords": sum(
            any(group["alignedEventCount"] for group in record.get("dateGroups", {}).values())
            for record in records
        ),
        "reasonCounts": dict(reason_counts),
        "dateGroups": sorted(group_totals),
        "eventCountsByDateGroup": dict(group_totals),
        "eventCounts": {key: totals[key] for key in EVENT_COUNTS},
        "alignmentGapSeconds": _gap_summary(gaps),
    }


def _report_text(summary, records):
    totals = summary["eventCounts"]
    gap = summary["alignmentGapSeconds"]
    groups = summary["eventCountsByDateGroup"]
    excluded = summary["reasonCounts"].get("non_stopping_endpoint", 0)
    paragraphs = [
        "# V8 列车连接时间对齐审计",
        "",
        "结论：目前无法证明起点和下一站的发车事件属于同一物理列车。"
        "本报告用于研究，禁止将候选直接接入最早到达引擎。",
        "",
        f"从 V0 冻结档案回放 {summary['operatorObservationCount']:,} 条运营商查询，"
        f"提取 {summary['operatorAdjacentRunObservationCount']:,} 条有向区间观测。"
        f"有 {summary['matchedSchedulePairRecords']:,} 条至少找到一个时间对齐候选。"
        f"另有 {excluded:,} 条涉及列车通过不停的站位，保留原始记录，跳过站点发车匹配。",
        "",
        "## 对齐结果",
        "",
        f"V6 索引共 {summary['departureIndexEventCount']:,} 条发车事件。"
        f"本次在可比区间内检查 {totals['originEventCount']:,} 个起点发车事件，"
        f"得到 {totals['alignedEventCount']:,} 个候选。统计单位是有向区间和日期组内的事件，"
        "一条索引记录未必有可供比较的后继区间。",
        "",
        "| 日期组 | 起点发车 | 找到候选 | 起点缺标签 | 终点无对应标签 | 同标签无后续发车 | 共用终点事件的起点发车 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, group in [*sorted(groups.items()), ("合计", totals)]:
        paragraphs.append(
            f"| {name} | {group['originEventCount']:,} | {group['alignedEventCount']:,} | "
            f"{group['originEventsWithoutRouteAssignment']:,} | "
            f"{group['originEventsWithoutCompatibleDestinationRoute']:,} | "
            f"{group['originEventsWithoutLaterSameRouteDeparture']:,} | "
            f"{group['originsSharingDestinationEvent']:,} |"
        )
    paragraphs += [
        "",
        f"同一有向区间和日期组内，共有 {totals['reusedDestinationEventCount']:,} 次下一站发车"
        "被多个起点事件选中。即使时间残差为零，列车身份仍需独立证据。",
        "",
        "## 如何读时间残差",
        "",
        "按完整查询停站顺序比对时刻表的正反向、环线和机场末端环行，"
        "按各线路在 V6 中实际出现的日期组分别处理。只使用同线路、同方向、同日期组且至少共享"
        "一个交路标签的事件。起点发车秒数加运营商相邻查询站累计秒差，得到预计到达时刻。"
        "取下一站不早于该时刻的第一条同标签发车，二者相减得到残差。",
        "",
        "残差可能包含停站、分钟取整、跳过同车发车、选到另一班车或服务日标记问题。"
        "沿用索引的服务日分钟轴，00:xx 与 24:xx 分开处理。",
    ]
    if gap["max"] is not None:
        paragraphs += [
            "",
            f"全部候选的残差中位数为 {gap['median']:,} 秒，P90 为 {gap['p90']:,} 秒，"
            f"最大值为 {gap['max']:,} 秒。其中 {totals['midnightClockToExtendedHourCount']:,} "
            "个候选从 00:xx 对齐到 24:xx 或更晚，应优先核对服务日。",
        ]
    paragraphs += ["", "## 可回查样例", ""]
    for record in records:
        for group_name, report in record.get("dateGroups", {}).items():
            sample = report["samples"]
            if not sample:
                continue
            label = (f"{record['lineName']} {record['fromStation']} → {record['toStation']}"
                     f"（{record['timetableDirection']}，{group_name}）")
            if record["fromStation"] == "沙河" and record["toStation"] == "巩华城":
                paragraphs.append(
                    f"- {label}。{report['originEventCount']} 条起点发车中，"
                    f"{report['alignedEventCount']} 条找到候选，"
                    f"{report['originsSharingDestinationEvent']} 条与其他起点共用下一站发车。"
                )
                reused = next((row for row in sample if row["destinationUseCount"] > 1), None)
                if reused:
                    origins = "、".join(
                        f"{row['originDepartureTime']}（事件 {row['originEventId']}）"
                        for row in sample if row["destinationEventId"] == reused["destinationEventId"]
                    )
                    paragraphs.append(
                        f"  例如 {origins} 均对应 {reused['destinationDepartureTime']}"
                        f"（事件 {reused['destinationEventId']}）。"
                    )
            worst = max(sample, key=lambda row: row["scheduleAlignmentGapSeconds"])
            if worst["scheduleAlignmentGapSeconds"] == gap["max"]:
                paragraphs.append(
                    f"- 最大残差出现在{label}，起点 {worst['originDepartureTime']}"
                    f"（事件 {worst['originEventId']}），下一站 {worst['destinationDepartureTime']}"
                    f"（事件 {worst['destinationEventId']}），运营商区间观测 {record['plannerRunSeconds']} 秒。"
                )
    paragraphs += [
        "",
        "## 复核材料",
        "",
        "- 质量摘要见 [quality_summary.json](quality_summary.json)，含输入哈希、分组统计和准入状态。",
        "- 逐区间结果见 [trip_connection_audit.json](trip_connection_audit.json)。"
        "每个区间和日期组最多保留 12 条样例，优先展示最大残差和首组重复匹配。"
        "事件编号对应 V6 索引的 departure_events.event_id。",
        "- 复跑时请使用新的输出目录。已有报告受到防覆盖保护。",
        "",
    ]
    return "\n".join(paragraphs)


def build_trip_connection_audit(root: Path, output: Path) -> dict[str, Any]:
    root = root.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"V8 审计目录已存在，拒绝覆盖: {output}")
    if root not in output.parents:
        raise ValueError("V8 输出目录必须位于项目根目录内")

    baseline = root / BASELINE
    database_path = baseline / "data/normalized/beijing_rail_dataset.sqlite"
    archive_path = baseline / "data/raw/bjsubway_route_observations/full"
    manifest_path = baseline / "baseline-manifest.json"
    index_path = root / V6_INDEX
    v6_summary_path = index_path.parent / "quality_summary.json"
    for path in (database_path, archive_path / "source.json", manifest_path, index_path, v6_summary_path):
        if not path.is_file():
            raise FileNotFoundError(f"V8 输入缺失: {path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifact_hashes = {
        item["path"]: item["sha256"] for item in manifest.get("artifacts", [])
    }
    for path in (database_path, archive_path / "source.json"):
        relative = path.relative_to(baseline).as_posix()
        if artifact_hashes.get(relative) != _sha256(path):
            raise ValueError(f"V0 基线文件哈希校验失败: {relative}")

    v6_summary = json.loads(v6_summary_path.read_text(encoding="utf-8"))
    frozen_hashes = v6_summary["inputHashes"]
    for key, path in (("baselineManifest", manifest_path), ("sqlite", database_path),
                      ("operatorObservationManifest", archive_path / "source.json")):
        if frozen_hashes.get(key) != _sha256(path):
            raise ValueError(f"V0 与 V6 引用的输入 SHA-256 不一致: {key}")
    if manifest.get("baselineVersion") != BASELINE_VERSION or v6_summary.get("baselineVersion") != BASELINE_VERSION:
        raise ValueError("V0 与 V6 基线版本不一致")
    expected_index = v6_summary["nextDepartureIndex"]
    actual_index_hash = _sha256(index_path)
    if expected_index.get("sha256") != actual_index_hash:
        raise ValueError("V6 SQLite 下一班车索引 SHA-256 与 V6 quality_summary 不一致")
    archive = read_archive(archive_path)
    observations = archive["observations"]
    with closing(sqlite3.connect(database_path.resolve().as_uri() + "?mode=ro", uri=True)) as database, \
         closing(sqlite3.connect(index_path.resolve().as_uri() + "?mode=ro", uri=True)) as index:
        metadata = {
            key: json.loads(value)
            for key, value in index.execute("SELECT key, value FROM index_metadata")
        }
        if metadata.get("schema") != INDEX_SCHEMA or expected_index.get("schema") != INDEX_SCHEMA:
            raise ValueError("V6 下一班车索引 schema 不匹配")
        actual_count = index.execute("SELECT COUNT(*) FROM departure_events").fetchone()[0]
        if actual_count != metadata.get("eventCount") or actual_count != expected_index.get("eventCount"):
            raise ValueError("V6 下一班车索引事件数与 metadata 或质量摘要不一致")

        records, statistics_summary = _audit_observations(database, index, observations)
        summary = {
            "schema": SCHEMA,
            "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "baselineVersion": BASELINE_VERSION,
            "mode": "audit_only_no_trip_identity_no_production_promotion",
            "operatorObservationCount": len(observations),
            "operatorAdjacentRunObservationCount": sum(len(item["edges"]) for item in observations),
            **statistics_summary,
            "departureIndexEventCount": actual_count,
            "departureIndexSha256": actual_index_hash,
            "baselineManifestSha256": frozen_hashes["baselineManifest"],
            "baselineDatabaseSha256": frozen_hashes["sqlite"],
            "sourceArchiveManifestSha256": frozen_hashes["operatorObservationManifest"],
            "operatorSourceLicenseStatus": archive["source"].get("license_status"),
            "directionMappingBasis": "Unique observed stop sequence in timetable order, including reversed, loop and end_circle; candidate only",
            "timeAxis": "Use V6 service minutes as stored. Keep 00:xx and 24:xx distinct.",
            "physicalTripIdentity": "not_proven",
            "productionPromotionAllowed": False,
            "warning": (
                "Route-label overlap and next departure give alignment candidates only. "
                "Gaps can include dwell, minute rounding, another train or missing service events. "
                "Do not create ScheduledRideConnection from this report."
            ),
        }

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".trip-audit-", dir=output.parent))
    try:
        (temporary / "trip_connection_audit.json").write_text(
            json.dumps({"summary": summary, "records": records},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (temporary / "quality_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (temporary / "README.md").write_text(_report_text(summary, records), encoding="utf-8")
        temporary.rename(output)
    except BaseException:
        import shutil
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return summary


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=root / DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        result = build_trip_connection_audit(root, args.output)
    except (OSError, ValueError, KeyError, sqlite3.Error, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
