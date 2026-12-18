"""Second-stage quality analysis for fastest-route data fusion.

Reads only the frozen v0 baseline and v0 fusion staging. Writes a new v1
analysis directory. It never modifies baseline, raw, normalized, production,
or release data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import statistics
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .operator_route_observations import read_archive


BASELINE_VERSION = "2026-12-10-v0"
SOURCE_STAGING = Path("data/staging/fastest_route") / BASELINE_VERSION
DEFAULT_OUTPUT = Path("data/staging/fastest_route/2026-12-10-v6")
FUSION_SCHEMA = "metromind.fastest_route_quality.v6"
MAX_DECODED_DEPARTURES_PER_SCHEDULE = 100_000


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return round(ordered[lower], 2)
    return round(ordered[lower] * (upper - position) + ordered[upper] * (position - lower), 2)


def _metrics(differences: list[float]) -> dict[str, Any]:
    absolute = [abs(value) for value in differences]
    return {
        "sampleCount": len(differences),
        "meanSignedDifferenceSec": round(statistics.fmean(differences), 2) if differences else None,
        "meanAbsoluteDifferenceSec": round(statistics.fmean(absolute), 2) if absolute else None,
        "medianAbsoluteDifferenceSec": round(statistics.median(absolute), 2) if absolute else None,
        "p90AbsoluteDifferenceSec": _percentile(absolute, 0.9),
        "within15Sec": sum(value <= 15 for value in absolute),
        "within30Sec": sum(value <= 30 for value in absolute),
        "within60Sec": sum(value <= 60 for value in absolute),
    }


def analyze_xml_directions(xml_path: Path, archive: dict[str, Any]) -> dict[str, Any]:
    """Compare ut/dt to planner observations grouped by line and query direction."""
    root = ET.parse(xml_path).getroot()
    lines = {line.get("lcode"): line for line in root.findall("l")}
    groups: dict[tuple[str, str], dict[str, list[float]]] = defaultdict(
        lambda: {"ut": [], "dt": []}
    )
    unmatched = []
    for observation in archive["observations"]:
        line_code = observation["expectedLineCode"]
        query_id = observation["id"]
        direction = "reverse" if query_id.endswith("-reverse") else "forward"
        line = lines.get(line_code)
        if line is None:
            unmatched.append({"queryId": query_id, "reason": "line_missing"})
            continue
        points = [point for point in line.findall("p") if point.get("st") == "true"]
        index: dict[str, list[tuple[int, Any]]] = defaultdict(list)
        for i, point in enumerate(points):
            if point.get("lb"):
                index[point.get("lb")].append((i, point))
        for edge in observation["edges"]:
            origins = index.get(edge["fromStation"], [])
            destinations = index.get(edge["toStation"], [])
            if len(origins) != 1 or len(destinations) != 1:
                unmatched.append({
                    "queryId": query_id, "lineCode": line_code, **edge,
                    "reason": "station_missing_or_ambiguous",
                })
                continue
            origin_index, origin = origins[0]
            destination_index, _ = destinations[0]
            if abs(destination_index - origin_index) != 1:
                unmatched.append({
                    "queryId": query_id, "lineCode": line_code, **edge,
                    "reason": "not_adjacent_in_xml_passenger_sequence",
                })
                continue
            bucket = groups[(line_code, direction)]
            for field in ("ut", "dt"):
                try:
                    candidate = float(origin.get(field, ""))
                except (TypeError, ValueError):
                    continue
                if candidate > 0:
                    bucket[field].append(candidate - edge["plannerDeltaSec"])

    per_line_direction = []
    totals = {"ut": [], "dt": []}
    for (line_code, direction), fields in sorted(groups.items()):
        record = {
            "lineCode": line_code,
            "queryDirection": direction,
            "ut": _metrics(fields["ut"]),
            "dt": _metrics(fields["dt"]),
            "directionMapping": "unresolved",
        }
        per_line_direction.append(record)
        totals["ut"].extend(fields["ut"])
        totals["dt"].extend(fields["dt"])

    # Compare candidate attribute preference per observed direction without
    # interpreting it as semantic proof. Similar scores remain ambiguous.
    by_direction = {}
    for direction in ("forward", "reverse"):
        records = [item for item in per_line_direction if item["queryDirection"] == direction]
        ut_mae = [item["ut"]["meanAbsoluteDifferenceSec"] for item in records
                  if item["ut"]["meanAbsoluteDifferenceSec"] is not None]
        dt_mae = [item["dt"]["meanAbsoluteDifferenceSec"] for item in records
                  if item["dt"]["meanAbsoluteDifferenceSec"] is not None]
        ut_avg = statistics.fmean(ut_mae) if ut_mae else None
        dt_avg = statistics.fmean(dt_mae) if dt_mae else None
        preferred = None
        if ut_avg is not None and dt_avg is not None and abs(ut_avg - dt_avg) >= 10:
            preferred = "ut" if ut_avg < dt_avg else "dt"
        by_direction[direction] = {
            "lineCount": len(records),
            "meanOfLineMaeUtSec": round(ut_avg, 2) if ut_avg is not None else None,
            "meanOfLineMaeDtSec": round(dt_avg, 2) if dt_avg is not None else None,
            "lowerErrorCandidateOnly": preferred,
            "semanticStatus": "unverified; lower residual is not direction-field proof",
        }

    return {
        "method": "planner elapsed deltas grouped by query case forward/reverse; XML candidate read from origin station",
        "overallUt": _metrics(totals["ut"]),
        "overallDt": _metrics(totals["dt"]),
        "byObservedDirection": by_direction,
        "byLineAndDirection": per_line_direction,
        "unmatchedCount": len(unmatched),
        "unmatched": unmatched,
        "warning": "This is a residual analysis, not a field-semantics proof. ut/dt must not be promoted to production weights from these correlations alone.",
    }


def _strip_line_qualified_station(name: str | None, line_name: str | None) -> str | None:
    """Remove only an exact trailing line qualifier; keep original evidence."""
    if not isinstance(name, str) or not isinstance(line_name, str):
        return name
    for suffix in (f"({line_name})", f"（{line_name}）"):
        if name.endswith(suffix):
            return name[:-len(suffix)].strip()
    return name


def _condition_signature(record: dict[str, Any]) -> str:
    condition = {
        "fromDirection": record.get("fromDirection"),
        "toDirection": record.get("toDirection"),
        "dateGroup": record.get("dateGroup"),
        "applyTime": record.get("applyTime"),
    }
    return json.dumps(condition, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def match_transfer_candidates(
    database: sqlite3.Connection,
    graph: dict[str, Any],
    transfer_bundle: dict[str, Any],
) -> dict[str, Any]:
    lines = dict(database.execute("SELECT line_id, name FROM lines"))
    line_id_by_name = {name: line_id for line_id, name in lines.items()}
    line_id_by_name.update(dict(database.execute(
        "SELECT section_name, line_id FROM line_sections"
    )))
    nodes = {(node["lineId"], node["name"]): node["id"] for node in graph["nodes"]}
    node_by_id = {node["id"]: node for node in graph["nodes"]}
    topology = {(edge["from"], edge["to"]) for edge in graph["transferEdges"]}
    matched = []
    unmatched = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in transfer_bundle["records"]:
        from_line_name = item.get("fromLine")
        to_line_name = item.get("toLine")
        from_line = line_id_by_name.get(from_line_name)
        to_line = line_id_by_name.get(to_line_name)
        normalized_from_station = _strip_line_qualified_station(
            item.get("fromStation"), from_line_name
        )
        normalized_to_station = _strip_line_qualified_station(
            item.get("toStation"), to_line_name
        )
        origin = nodes.get((from_line, normalized_from_station))
        destination = nodes.get((to_line, normalized_to_station))
        if not origin or not destination:
            unmatched.append({
                "candidateId": item["candidateId"],
                "fromLine": item.get("fromLine"), "toLine": item.get("toLine"),
                "fromStation": item.get("fromStation"), "toStation": item.get("toStation"),
                "reason": "line_or_station_identity_unresolved",
            })
            continue
        key = (origin, destination)
        record = {
            "candidateId": item["candidateId"],
            "fromStation": item.get("fromStation"),
            "toStation": item.get("toStation"),
            "normalizedFromStation": normalized_from_station,
            "normalizedToStation": normalized_to_station,
            "fromLine": item.get("fromLine"),
            "toLine": item.get("toLine"),
            "fromNodeId": origin,
            "toNodeId": destination,
            "topologyMatch": key in topology,
            "walkTimeSeconds": item.get("walkTimeSeconds"),
            "walkTimeMinutes": item.get("walkTimeMinutes"),
            "distanceMeters": item.get("distanceMeters"),
            "stairsCount": item.get("stairsCount"),
            "fromDirection": item.get("fromDirection"),
            "toDirection": item.get("toDirection"),
            "applyTime": item.get("applyTime"),
            "dateGroup": item.get("dateGroup"),
            "zeroOrMissingTime": item.get("walkTimeSeconds") is None or item.get("walkTimeSeconds") <= 0,
            "licenseStatus": item.get("licenseStatus"),
            "sourcePrecision": item.get("sourcePrecision"),
        }
        if key not in topology:
            unmatched.append({**record, "reason": "candidate_pair_not_in_routing_topology"})
            continue
        matched.append(record)
        grouped[key].append(record)

    def _topology_pair_detail(origin: str, destination: str) -> dict[str, Any]:
        from_node = node_by_id.get(origin, {})
        to_node = node_by_id.get(destination, {})
        return {
            "from": origin,
            "to": destination,
            "fromLineId": from_node.get("lineId"),
            "fromLine": lines.get(from_node.get("lineId")),
            "fromStation": from_node.get("name"),
            "toLineId": to_node.get("lineId"),
            "toLine": lines.get(to_node.get("lineId")),
            "toStation": to_node.get("name"),
        }

    topology_without_candidate = []
    topology_without_positive_time = []
    candidate_pairs = set(grouped)
    for origin, destination in sorted(topology):
        if (origin, destination) not in candidate_pairs:
            topology_without_candidate.append(_topology_pair_detail(origin, destination))
        elif not any(
            item["walkTimeSeconds"] is not None and item["walkTimeSeconds"] > 0
            for item in grouped[(origin, destination)]
        ):
            topology_without_positive_time.append(_topology_pair_detail(origin, destination))

    candidate_records_without_positive_time = [
        {
            "candidateId": item["candidateId"],
            "fromLine": item["fromLine"],
            "toLine": item["toLine"],
            "fromStation": item["fromStation"],
            "toStation": item["toStation"],
            "fromDirection": item["fromDirection"],
            "toDirection": item["toDirection"],
            "dateGroup": item["dateGroup"],
            "applyTime": item["applyTime"],
            "distanceMeters": item["distanceMeters"],
            "stairsCount": item["stairsCount"],
            "reason": "missing_or_non_positive_walk_time",
        }
        for item in matched if item["walkTimeSeconds"] is None or item["walkTimeSeconds"] <= 0
    ]

    duplicate_pairs = []
    conditional_alternatives = []
    conflicting_pairs = []
    for key, records in grouped.items():
        if len(records) > 1:
            values = sorted({item["walkTimeSeconds"] for item in records
                             if item["walkTimeSeconds"] is not None})
            by_condition: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for item in records:
                by_condition[_condition_signature(item)].append(item)
            conflict_conditions = []
            for signature, condition_records in by_condition.items():
                condition_values = sorted({
                    item["walkTimeSeconds"] for item in condition_records
                    if item["walkTimeSeconds"] is not None
                })
                if len(condition_values) > 1:
                    conflict_conditions.append({
                        "condition": json.loads(signature),
                        "candidateIds": [item["candidateId"] for item in condition_records],
                        "timeValuesSeconds": condition_values,
                    })
            duplicate = {
                "from": key[0], "to": key[1],
                "candidateIds": [item["candidateId"] for item in records],
                "timeValuesSeconds": values,
                "conditionGroups": [
                    {
                        "condition": json.loads(signature),
                        "candidateIds": [item["candidateId"] for item in condition_records],
                        "timeValuesSeconds": sorted({
                            item["walkTimeSeconds"] for item in condition_records
                            if item["walkTimeSeconds"] is not None
                        }),
                    }
                    for signature, condition_records in by_condition.items()
                ],
            }
            duplicate_pairs.append(duplicate)
            if len(by_condition) > 1 and len(values) > 1:
                conditional_alternatives.append(duplicate)
            if conflict_conditions:
                conflicting_pairs.append({**duplicate, "conflictConditions": conflict_conditions})

    jls = []
    for item in matched:
        if item["fromStation"] == "九龙山" and item["toStation"] == "九龙山":
            jls.append(item)

    return {
        "summary": {
            "topologyTransferEdges": len(topology),
            "candidateRecords": len(transfer_bundle["records"]),
            "matchedCandidateRecords": len(matched),
            "unmatchedCandidateRecords": len(unmatched),
            "uniqueMatchedTopologyPairs": len(candidate_pairs),
            "topologyPairsWithoutCandidate": len(topology_without_candidate),
            "topologyPairsWithoutPositiveTime": len(topology_without_positive_time),
            "candidateRecordsWithoutPositiveTime": len(candidate_records_without_positive_time),
            "duplicateTopologyPairs": len(duplicate_pairs),
            "conditionalAlternativePairs": len(conditional_alternatives),
            "conflictingTimePairsWithinSameConditions": len(conflicting_pairs),
            "matchedRecordsWithTime": sum(item["walkTimeSeconds"] is not None for item in matched),
            "matchedRecordsWithoutPositiveTime": sum(item["zeroOrMissingTime"] for item in matched),
        },
        "matched": matched,
        "unmatched": unmatched,
        "topologyPairsWithoutCandidate": topology_without_candidate,
        "topologyPairsWithoutPositiveTime": topology_without_positive_time,
        "candidateRecordsWithoutPositiveTime": candidate_records_without_positive_time,
        "duplicatePairs": duplicate_pairs,
        "conditionalAlternatives": conditional_alternatives,
        "conflictingPairs": conflicting_pairs,
        "jiulongshan": jls,
        "warning": "A topology match proves station/line pair identity only. It does not verify transfer path, time applicability, direction semantics or reuse rights.",
    }


def _parse_clock(value: str) -> int:
    if not isinstance(value, str) or ":" not in value:
        raise ValueError(f"无效时刻: {value!r}")
    hour_text, minute_text = value.split(":", 1)
    if not hour_text.isdigit() or not minute_text.isdigit():
        raise ValueError(f"无效时刻: {value!r}")
    hour, minute = int(hour_text), int(minute_text)
    if not 0 <= hour <= 47 or not 0 <= minute <= 59:
        raise ValueError(f"时刻超出允许范围: {value!r}")
    return hour * 60 + minute


def _format_clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def expand_delta(delta: list[Any], *, limit: int = MAX_DECODED_DEPARTURES_PER_SCHEDULE) -> list[int]:
    """Expand upstream delta arrays, including a repeat expression at the root.

    The upstream examples use both a sequence of specs, e.g. [2, 3, [4, [2]]],
    and a root repeat expression, e.g. [3, [2, 3, 4]]. Nested repeat
    expressions are [repeat_count, nested_delta_array].
    """
    output: list[int] = []

    def is_repeat_expression(item: Any) -> bool:
        return (
            isinstance(item, list)
            and len(item) == 2
            and isinstance(item[0], int)
            and not isinstance(item[0], bool)
            and isinstance(item[1], list)
        )

    def append_checked(value: int) -> None:
        if value < 0:
            raise ValueError(f"delta 不允许负数: {value}")
        output.append(value)
        if len(output) > limit:
            raise ValueError("delta 展开超过安全上限")

    def visit_array(items: list[Any]) -> None:
        for item in items:
            if isinstance(item, bool):
                raise ValueError("delta 不允许布尔值")
            if isinstance(item, int):
                append_checked(item)
            elif is_repeat_expression(item):
                repeat = item[0]
                if repeat < 0:
                    raise ValueError(f"delta 重复次数不能为负数: {repeat}")
                for _ in range(repeat):
                    visit_array(item[1])
            else:
                raise ValueError(f"不符合 delta 语法的元素: {item!r}")

    if not isinstance(delta, list):
        raise ValueError("delta 必须是数组")
    # The root is a delta_array, but the upstream shorthand also permits
    # [repeat_count, [plain integer sequence]] as a root-level repeat.
    # Disambiguate it from a two-item delta_array [single_spec, multi_spec]:
    # when the second item is itself a valid multi_spec, the root is a
    # sequence, not a repeat expression.
    root_is_sequence_with_multi_spec = (
        is_repeat_expression(delta)
        and is_repeat_expression(delta[1])
    )
    if is_repeat_expression(delta) and not root_is_sequence_with_multi_spec:
        repeat = delta[0]
        if repeat < 0:
            raise ValueError(f"delta 重复次数不能为负数: {repeat}")
        for _ in range(repeat):
            visit_array(delta[1])
    else:
        visit_array(delta)
    return output


def _schedule_departures(schedule: dict[str, Any]) -> list[int]:
    if "trains" in schedule:
        trains = schedule["trains"]
        if not isinstance(trains, list):
            raise ValueError("trains 必须是数组")
        return sorted(_parse_clock(value) for value in trains)
    first = _parse_clock(schedule.get("first_train"))
    intervals = expand_delta(schedule.get("delta", []))
    if any(interval <= 0 for interval in intervals):
        raise ValueError("delta 发车间隔必须大于 0 分钟")
    times = [first]
    for interval in intervals:
        times.append(times[-1] + interval)
    return times


def _route_names(direction_payload: dict[str, Any]) -> set[str]:
    metadata = {"aliases", "icon", "reversed", "end_circle", "end_circle_split_dist",
                "end_circle_start"}
    return {key for key, value in direction_payload.items()
            if key not in metadata and isinstance(value, dict)}


def _filter_times(
    departures: list[int],
    filters: list[dict[str, Any]],
    valid_routes: set[str],
    *,
    time_aliases: list[dict[str, Any]] | None = None,
) -> tuple[dict[int, list[str]], list[dict[str, Any]]]:
    assignments: dict[int, list[str]] = defaultdict(list)
    issues = []
    for filter_item in filters:
        plan = filter_item.get("plan")
        if plan not in valid_routes:
            issues.append({"filter": filter_item, "reason": "unknown_train_route"})
            continue
        if isinstance(filter_item.get("trains"), list):
            selected = sorted({_parse_clock(value) for value in filter_item["trains"]})
            matched_set: set[int] = set()
            missing = []
            ambiguous = []
            for filter_time in selected:
                exact = [time for time in departures if time == filter_time]
                # Explicit service-day notation (24:xx–47:xx) is already
                # unambiguous and must take precedence over a 00:xx alias.
                if filter_time >= 1440:
                    if len(exact) == 1:
                        matched_set.add(exact[0])
                    elif len(exact) > 1:
                        ambiguous.append({
                            "filterTime": _format_clock(filter_time),
                            "candidateScheduleTimes": [_format_clock(value) for value in exact],
                            "matchMode": "exact",
                        })
                    else:
                        missing.append(filter_time)
                    continue

                # For 00:xx filters, inspect the full service-day axis first.
                # If both 00:xx and 24:xx exist, the source filter is ambiguous.
                same_clock = [time for time in departures if time % 1440 == filter_time]
                if len(same_clock) > 1:
                    ambiguous.append({
                        "filterTime": _format_clock(filter_time),
                        "candidateScheduleTimes": [_format_clock(value) for value in same_clock],
                        "matchMode": "minute_of_day_ambiguous",
                    })
                    continue
                if len(exact) == 1:
                    matched_set.add(exact[0])
                    continue
                # Some source filters use 00:xx while the expanded schedule
                # correctly represents the following service day as 24:xx.
                if len(same_clock) == 1:
                    matched_set.add(same_clock[0])
                    if time_aliases is not None:
                        time_aliases.append({
                            "plan": plan,
                            "filterTime": _format_clock(filter_time),
                            "scheduleTime": _format_clock(same_clock[0]),
                            "matchMode": "unique_next_day_clock_alias",
                        })
                else:
                    missing.append(filter_time)
            matched = sorted(matched_set)
            if missing:
                issues.append({
                    "plan": plan, "reason": "filter_train_time_not_in_schedule",
                    "times": [_format_clock(value) for value in missing],
                })
            if ambiguous:
                issues.append({
                    "plan": plan, "reason": "filter_train_time_ambiguous",
                    "matches": ambiguous,
                })
        else:
            first = _parse_clock(filter_item["first_train"]) if filter_item.get("first_train") else (
                departures[0] if departures else 0
            )
            candidates = [time for time in departures if time >= first]
            step = int(filter_item.get("skip_trains", 0)) + 1
            if step < 1:
                issues.append({"plan": plan, "reason": "invalid_skip_trains"})
                continue
            matched = candidates[::step]
            # Upstream specification requires parsing/validating until even
            # when count takes precedence over its limiting effect.
            until = _parse_clock(filter_item["until"]) if filter_item.get("until") is not None else None
            if filter_item.get("count") is not None:
                count = int(filter_item["count"])
                if count < 0:
                    issues.append({"plan": plan, "reason": "negative_filter_count"})
                    continue
                matched = matched[:count]
            elif until is not None:
                matched = [time for time in matched if time <= until]
        for time in matched:
            assignments[time].append(plan)
    return assignments, issues


def decode_timetable_candidates(database: sqlite3.Connection, output_jsonl: Path) -> dict[str, Any]:
    """Decode explicit timetable blocks; preserve and report unresolved derivations."""
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    line_reports = []
    totals = Counter()
    errors = []
    derived = []
    filter_time_aliases = []
    temporary = output_jsonl.with_name("." + output_jsonl.name + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            for line_id, source_json, payload_json in database.execute(
                "SELECT line_id, source_json, payload_json FROM service_candidates ORDER BY line_id"
            ):
                source = json.loads(source_json)
                payload = json.loads(payload_json)
                timetable = payload.get("timetable", {})
                routes_by_direction = payload.get("train_routes", {})
                line_total = Counter()
                line_station_reports = []
                for station_name, station_payload in timetable.items():
                    if not isinstance(station_payload, dict):
                        continue
                    station_derived = station_payload.get("derive_from")
                    for direction_name, direction_payload in station_payload.items():
                        if direction_name == "derive_from" or not isinstance(direction_payload, dict):
                            continue
                        direction_derived = direction_payload.get("derive_from")
                        valid_routes = _route_names(routes_by_direction.get(direction_name, {}))
                        for date_group, group_payload in direction_payload.items():
                            if date_group == "derive_from" or not isinstance(group_payload, dict):
                                continue
                            group_derived = group_payload.get("derive_from")
                            derivation = group_derived or direction_derived or station_derived
                            if derivation:
                                derived.append({
                                    "lineId": line_id, "station": station_name,
                                    "direction": direction_name, "dateGroup": date_group,
                                    "deriveFrom": derivation,
                                    "reason": "inheritance_not_materialized_in_this_pass",
                                })
                            schedules = group_payload.get("schedule") or []
                            filters = group_payload.get("filters") or []
                            if not schedules:
                                if derivation:
                                    line_total["derivedGroups"] += 1
                                continue
                            all_departures = []
                            schedule_errors = []
                            for block_index, block in enumerate(schedules):
                                try:
                                    all_departures.extend(_schedule_departures(block))
                                except (KeyError, TypeError, ValueError) as error:
                                    schedule_errors.append({
                                        "station": station_name, "direction": direction_name,
                                        "dateGroup": date_group, "blockIndex": block_index,
                                        "error": str(error),
                                    })
                            all_departures.sort()
                            duplicates = [time for time, count in Counter(all_departures).items()
                                          if count > 1]
                            if duplicates:
                                schedule_errors.append({
                                    "station": station_name, "direction": direction_name,
                                    "dateGroup": date_group, "error": "duplicate_departure_times",
                                    "times": [_format_clock(value) for value in sorted(duplicates)],
                                })
                            try:
                                aliases_for_group = []
                                assignments, filter_issues = _filter_times(
                                    all_departures, filters, valid_routes,
                                    time_aliases=aliases_for_group,
                                )
                                for alias in aliases_for_group:
                                    filter_time_aliases.append({
                                        "lineId": line_id,
                                        "station": station_name,
                                        "direction": direction_name,
                                        "dateGroup": date_group,
                                        **alias,
                                    })
                            except (TypeError, ValueError) as error:
                                assignments = {}
                                filter_issues = [{
                                    "station": station_name,
                                    "direction": direction_name,
                                    "dateGroup": date_group,
                                    "reason": "invalid_schedule_filter",
                                    "error": str(error),
                                }]
                            schedule_errors.extend(filter_issues)
                            intervals = [b - a for a, b in zip(all_departures, all_departures[1:])]
                            schedule_status = "partial_invalid_block" if any(
                                "blockIndex" in issue or issue.get("error") == "duplicate_departure_times"
                                for issue in schedule_errors
                            ) else "decoded"
                            filter_status = "has_issues" if filter_issues else "clean"
                            for time in all_departures:
                                record = {
                                    "lineId": line_id,
                                    "station": station_name,
                                    "direction": direction_name,
                                    "dateGroup": date_group,
                                    "departureMinute": time,
                                    "departureTime": _format_clock(time),
                                    "routeNames": assignments.get(time, []),
                                    "scheduleStatus": schedule_status,
                                    "filterStatus": filter_status,
                                    "sourceRepository": source.get("repository"),
                                    "sourceCommit": source.get("commitSha") or source.get("commit"),
                                    "license": source.get("license"),
                                    "derivationStatus": (
                                        "local_plus_inherited_unresolved" if derivation else "explicit"
                                    ),
                                }
                                stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                            line_total["explicitScheduleGroups"] += 1
                            line_total["departureEvents"] += len(all_departures)
                            line_total["filterIssues"] += len(filter_issues)
                            line_total["scheduleErrors"] += len(schedule_errors) - len(filter_issues)
                            line_total["partialInvalidScheduleGroups"] += int(
                                schedule_status == "partial_invalid_block"
                            )
                            line_total["groupsWithFilterIssues"] += int(filter_status == "has_issues")
                            line_total["derivedScheduleGroups"] += int(bool(derivation))
                            if intervals:
                                line_station_reports.append({
                                    "station": station_name,
                                    "direction": direction_name,
                                    "dateGroup": date_group,
                                    "departureCount": len(all_departures),
                                    "firstDeparture": _format_clock(all_departures[0]),
                                    "lastDeparture": _format_clock(all_departures[-1]),
                                    "headwayMin": min(intervals),
                                    "headwayMedian": statistics.median(intervals),
                                    "headwayMax": max(intervals),
                                    "headwayP90": _percentile(intervals, 0.9),
                                    "scheduleStatus": schedule_status,
                                    "filterStatus": filter_status,
                                    "derivationStatus": (
                                        "local_plus_inherited_unresolved" if derivation else "explicit"
                                    ),
                                })
                            errors.extend({
                                "lineId": line_id, **item
                            } for item in schedule_errors)
                totals.update(line_total)
                line_reports.append({
                    "lineId": line_id,
                    "source": source,
                    "summary": dict(line_total),
                    "stationGroups": line_station_reports,
                })
        temporary.replace(output_jsonl)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    filter_issue_reasons = Counter(
        item.get("reason", "unclassified") for item in errors if "reason" in item
    )
    schedule_error_reasons = Counter(
        item["error"] for item in errors if "error" in item
    )
    return {
        "summary": dict(totals),
        "lineCount": len(line_reports),
        "derivedGroupCount": len(derived),
        "errorCount": len(errors),
        "filterIssueReasonCounts": dict(filter_issue_reasons),
        "scheduleErrorReasonCounts": dict(schedule_error_reasons),
        "filterTimeAliasCount": len(filter_time_aliases),
        "filterTimeAliases": filter_time_aliases,
        "errorSamples": errors[:30],
        "lines": line_reports,
        "derivedGroups": derived,
        "errors": errors,
        "departureEventsPath": output_jsonl.name,
        "warning": "Only explicit schedule blocks were expanded. Derived schedules are retained as unresolved references and are not emitted as authoritative departure events.",
    }


def resolve_derived_timetable_candidates(
    database: sqlite3.Connection,
    output_jsonl: Path,
) -> dict[str, Any]:
    """Materialize station/direction/date-group derive_from chains.

    Only explicit source events are expanded. Every inherited event retains its
    source, offset chain and route assignment. Invalid references, cycles,
    ambiguous midnight filters, invalid offsets and incompatible route names
    are reported and are never silently promoted.
    """
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    line_reports = []
    all_errors = []
    total_events = 0
    total_explicit_events = 0
    total_inherited_events = 0
    total_groups = 0
    total_derived_groups = 0
    temporary = output_jsonl.with_name("." + output_jsonl.name + ".tmp")

    def is_mapping(value: Any) -> bool:
        return isinstance(value, dict)

    def _derive_ref(payload: Any) -> dict[str, Any] | None:
        if not is_mapping(payload):
            return None
        value = payload.get("derive_from")
        return value if is_mapping(value) else None

    def _local_keys(payload: Any, excluded: set[str]) -> set[str]:
        if not is_mapping(payload):
            return set()
        return {
            key for key, value in payload.items()
            if key not in excluded and isinstance(value, dict)
        }

    def _apply_offset(
        events: list[dict[str, Any]],
        ref: dict[str, Any],
        context: dict[str, str],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        offset = ref.get("offset", 0)
        if isinstance(offset, bool) or not isinstance(offset, int):
            return [], [{**context, "reason": "invalid_derive_offset", "offset": offset}]
        exclude = ref.get("exclude", [])
        if not isinstance(exclude, list) or not all(isinstance(item, str) for item in exclude):
            return [], [{**context, "reason": "invalid_derive_exclude", "exclude": exclude}]
        result = []
        issues = []
        for event in events:
            routes = set(event.get("routeNames", []))
            if routes.intersection(exclude):
                continue
            shifted = int(event["departureMinute"]) + offset
            if shifted < 0 or shifted > 47 * 60 + 59:
                issues.append({
                    **context,
                    "reason": "derived_departure_outside_service_day",
                    "sourceTime": event["departureTime"],
                    "offsetMinutes": offset,
                })
                continue
            copied = dict(event)
            copied["inheritedFrom"] = {
                "station": event.get("station"),
                "direction": event.get("direction"),
                "dateGroup": event.get("dateGroup"),
            }
            copied["station"] = context["station"]
            copied["direction"] = context["direction"]
            copied["dateGroup"] = context["dateGroup"]
            copied["departureMinute"] = shifted
            copied["departureTime"] = _format_clock(shifted)
            copied["derivationStatus"] = "inherited"
            copied["derivationChain"] = list(event.get("derivationChain", [])) + [{
                **context,
                "offsetMinutes": offset,
                "exclude": exclude,
            }]
            result.append(copied)
        return result, issues

    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            for line_id, source_json, payload_json in database.execute(
                "SELECT line_id, source_json, payload_json FROM service_candidates ORDER BY line_id"
            ):
                source = json.loads(source_json)
                payload = json.loads(payload_json)
                timetable = payload.get("timetable", {})
                routes_by_direction = payload.get("train_routes", {})
                cache: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
                active: set[tuple[str, str, str]] = set()
                line_errors: list[dict[str, Any]] = []
                line_aliases: list[dict[str, Any]] = []
                group_count = 0
                derived_count = 0
                line_event_count = 0
                line_explicit_event_count = 0
                line_inherited_event_count = 0

                def effective_directions(station: str, stack: tuple[str, ...] = ()) -> set[str]:
                    if station in stack:
                        line_errors.append({
                            "lineId": line_id, "station": station,
                            "reason": "derive_cycle_at_station_level",
                        })
                        return set()
                    station_payload = timetable.get(station)
                    if not is_mapping(station_payload):
                        return set()
                    directions = _local_keys(station_payload, {"derive_from"})
                    ref = _derive_ref(station_payload)
                    if ref:
                        directions.update(effective_directions(str(ref.get("name", "")), stack + (station,)))
                    return directions

                def effective_dates(
                    station: str, direction: str, stack: tuple[tuple[str, str], ...] = ()
                ) -> set[str]:
                    key = (station, direction)
                    if key in stack:
                        line_errors.append({
                            "lineId": line_id, "station": station, "direction": direction,
                            "reason": "derive_cycle_at_direction_level",
                        })
                        return set()
                    station_payload = timetable.get(station)
                    if not is_mapping(station_payload):
                        return set()
                    direction_payload = station_payload.get(direction, {})
                    if not is_mapping(direction_payload):
                        direction_payload = {}
                    dates = _local_keys(direction_payload, {"derive_from"})
                    direction_ref = _derive_ref(direction_payload)
                    station_ref = _derive_ref(station_payload)
                    if direction_ref:
                        source_station = str(direction_ref.get("station", station))
                        source_direction = str(direction_ref.get("name", ""))
                        dates.update(effective_dates(
                            source_station, source_direction, stack + (key,)
                        ))
                    if station_ref:
                        source_station = str(station_ref.get("name", ""))
                        dates.update(effective_dates(
                            source_station, direction, stack + (key,)
                        ))
                    return dates

                def resolve_group(
                    station: str,
                    direction: str,
                    date_group: str,
                    stack: tuple[tuple[str, str, str], ...] = (),
                ) -> list[dict[str, Any]]:
                    nonlocal group_count, derived_count
                    key = (station, direction, date_group)
                    if key in cache:
                        return [dict(event) for event in cache[key]]
                    if key in stack or key in active:
                        line_errors.append({
                            "lineId": line_id, "station": station,
                            "direction": direction, "dateGroup": date_group,
                            "reason": "derive_cycle",
                        })
                        return []
                    active.add(key)
                    group_count += 1
                    station_payload = timetable.get(station, {})
                    direction_payload = station_payload.get(direction, {}) if is_mapping(station_payload) else {}
                    group_payload = direction_payload.get(date_group, {}) if is_mapping(direction_payload) else {}
                    if not is_mapping(group_payload):
                        group_payload = {}
                    station_ref = _derive_ref(station_payload)
                    direction_ref = _derive_ref(direction_payload)
                    group_ref = _derive_ref(group_payload)
                    station_ref_applies = False
                    if station_ref:
                        station_source = str(station_ref.get("name", ""))
                        if station_source not in timetable:
                            line_errors.append({
                                "lineId": line_id, "station": station,
                                "direction": direction, "dateGroup": date_group,
                                "reason": "derive_source_station_missing",
                                "sourceStation": station_source,
                            })
                        else:
                            station_ref_applies = date_group in effective_dates(
                                station_source, direction
                            )
                    direction_ref_applies = False
                    if direction_ref:
                        direction_source_station = str(direction_ref.get("station", station))
                        direction_source_name = str(direction_ref.get("name", ""))
                        if (
                            direction_source_station not in timetable
                            or direction_source_name not in effective_directions(direction_source_station)
                        ):
                            line_errors.append({
                                "lineId": line_id, "station": station,
                                "direction": direction, "dateGroup": date_group,
                                "reason": "derive_source_direction_missing",
                                "sourceStation": direction_source_station,
                                "sourceDirection": direction_source_name,
                            })
                        else:
                            direction_ref_applies = date_group in effective_dates(
                                direction_source_station, direction_source_name
                            )
                    applicable_refs = [
                        ref for applies, ref in (
                            (station_ref_applies, station_ref),
                            (direction_ref_applies, direction_ref),
                            (bool(group_ref), group_ref),
                        ) if applies and ref
                    ]
                    inherited_events: list[dict[str, Any]] = []

                    if len(applicable_refs) > 1:
                        line_errors.append({
                            "lineId": line_id, "station": station,
                            "direction": direction, "dateGroup": date_group,
                            "reason": "conflicting_derive_levels",
                            "levels": [
                                level for level, applies, ref in (
                                    ("station", station_ref_applies, station_ref),
                                    ("direction", direction_ref_applies, direction_ref),
                                    ("date_group", bool(group_ref), group_ref),
                                ) if applies and ref
                            ],
                        })
                    elif applicable_refs:
                        ref = applicable_refs[0]
                        if group_ref and ref is group_ref:
                            source_station, source_direction = station, direction
                            source_date = str(group_ref.get("name", ""))
                            level = "date_group"
                        elif direction_ref and ref is direction_ref:
                            source_station = str(direction_ref.get("station", station))
                            source_direction = str(direction_ref.get("name", ""))
                            source_date = date_group
                            level = "direction"
                        else:
                            source_station = str(station_ref.get("name", ""))
                            source_direction = direction
                            source_date = date_group
                            level = "station"
                        context = {
                            "lineId": line_id, "station": station,
                            "direction": direction, "dateGroup": date_group,
                            "level": level, "sourceStation": source_station,
                            "sourceDirection": source_direction, "sourceDateGroup": source_date,
                        }
                        source_directions = effective_directions(source_station)
                        source_dates = effective_dates(source_station, source_direction)
                        if source_direction not in source_directions or source_date not in source_dates:
                            line_errors.append({
                                **context, "reason": "derive_source_missing",
                            })
                        else:
                            source_events = resolve_group(
                                source_station, source_direction, source_date, stack + (key,)
                            )
                            inherited_events, offset_issues = _apply_offset(
                                source_events, ref, context
                            )
                            line_errors.extend(offset_issues)
                            destination_routes = _route_names(
                                routes_by_direction.get(direction, {})
                            )
                            for event in inherited_events:
                                if event.get("routeMappingStatus") == "default_route_unresolved":
                                    event["routeMappingStatus"] = "unresolved"
                                    line_errors.append({
                                        **context,
                                        "reason": "source_default_route_unresolved",
                                        "departureTime": event["departureTime"],
                                    })
                                    continue
                                assigned = set(event.get("routeNames", []))
                                incompatible = assigned - destination_routes if assigned else set()
                                if incompatible:
                                    event["routeMappingStatus"] = "unresolved"
                                    line_errors.append({
                                        **context,
                                        "reason": "inherited_route_missing_in_destination",
                                        "routeNames": sorted(incompatible),
                                        "departureTime": event["departureTime"],
                                    })
                                else:
                                    event["routeMappingStatus"] = "compatible"
                        derived_count += 1

                    local_schedules = group_payload.get("schedule") or []
                    local_filters = group_payload.get("filters") or []
                    direction_routes = routes_by_direction.get(direction, {})
                    valid_routes = _route_names(direction_routes)
                    default_routes = [
                        name for name, config in direction_routes.items()
                        if name in valid_routes and isinstance(config, dict) and not config
                    ]
                    if local_schedules:
                        local_departures = []
                        local_block_errors = []
                        for block_index, block in enumerate(local_schedules):
                            try:
                                local_departures.extend(_schedule_departures(block))
                            except (KeyError, TypeError, ValueError) as error:
                                local_block_errors.append({
                                    "lineId": line_id, "station": station,
                                    "direction": direction, "dateGroup": date_group,
                                    "reason": "local_schedule_block_invalid",
                                    "blockIndex": block_index, "error": str(error),
                                })
                        line_errors.extend(local_block_errors)
                        local_departures.sort()
                        aliases = []
                        try:
                            assignments, filter_issues = _filter_times(
                                local_departures,
                                local_filters,
                                valid_routes,
                                time_aliases=aliases,
                            )
                        except (TypeError, ValueError) as error:
                            assignments = {}
                            filter_issues = [{
                                "reason": "local_schedule_filter_invalid",
                                "error": str(error),
                            }]
                        line_errors.extend({
                            "lineId": line_id, "station": station,
                            "direction": direction, "dateGroup": date_group,
                            **issue,
                        } for issue in filter_issues)
                        local_schedule_status = (
                            "partial_invalid_block" if local_block_errors else "decoded"
                        )
                        local_filter_status = "has_issues" if filter_issues else "clean"
                        if len(default_routes) != 1:
                            line_errors.append({
                                "lineId": line_id, "station": station,
                                "direction": direction, "dateGroup": date_group,
                                "reason": "default_route_not_unique",
                                "candidateDefaultRoutes": default_routes,
                            })
                        line_aliases.extend({
                            "lineId": line_id, "station": station,
                            "direction": direction, "dateGroup": date_group,
                            **alias,
                        } for alias in aliases)
                        for minute in local_departures:
                            inherited_events.append({
                                "lineId": line_id,
                                "station": station,
                                "direction": direction,
                                "dateGroup": date_group,
                                "departureMinute": minute,
                                "departureTime": _format_clock(minute),
                                "routeNames": assignments.get(minute, []) or (
                                    default_routes if len(default_routes) == 1 else []
                                ),
                                "routeMappingStatus": (
                                    "filtered_route" if assignments.get(minute)
                                    else "default_route_inferred" if len(default_routes) == 1
                                    else "default_route_unresolved"
                                ),
                                "scheduleStatus": local_schedule_status,
                                "filterStatus": local_filter_status,
                                "derivationStatus": "explicit",
                                "sourceRepository": source.get("repository"),
                                "sourceCommit": source.get("commitSha") or source.get("commit"),
                                "license": source.get("license"),
                                "dataCutoff": payload.get("dataCutoff"),
                                "derivationChain": [],
                            })

                    event_times = [event["departureMinute"] for event in inherited_events]
                    duplicates = sorted(time for time, count in Counter(event_times).items() if count > 1)
                    if duplicates:
                        line_errors.append({
                            "lineId": line_id, "station": station,
                            "direction": direction, "dateGroup": date_group,
                            "reason": "duplicate_inherited_or_local_departure",
                            "times": [_format_clock(value) for value in duplicates],
                        })
                    active.discard(key)
                    cache[key] = [dict(event) for event in inherited_events]
                    return [dict(event) for event in inherited_events]

                for station in sorted(timetable):
                    for direction in sorted(effective_directions(station)):
                        for date_group in sorted(effective_dates(station, direction)):
                            events = resolve_group(station, direction, date_group)
                            for event in events:
                                stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
                            explicit_count = sum(
                                event.get("derivationStatus") == "explicit" for event in events
                            )
                            inherited_count = len(events) - explicit_count
                            line_event_count += len(events)
                            line_explicit_event_count += explicit_count
                            line_inherited_event_count += inherited_count
                            total_events += len(events)
                            total_explicit_events += explicit_count
                            total_inherited_events += inherited_count
                total_groups += group_count
                total_derived_groups += derived_count
                all_errors.extend(line_errors)
                line_reports.append({
                    "lineId": line_id,
                    "sourceRepository": source.get("repository"),
                    "sourceCommit": source.get("commitSha") or source.get("commit"),
                    "license": source.get("license"),
                    "resolvedGroups": group_count,
                    "derivedGroups": derived_count,
                    "departureEvents": line_event_count,
                    "explicitDepartureEvents": line_explicit_event_count,
                    "inheritedDepartureEvents": line_inherited_event_count,
                    "errorCount": len(line_errors),
                    "errors": line_errors,
                    "midnightAliases": line_aliases,
                })
        temporary.replace(output_jsonl)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise

    reason_counts = Counter(item.get("reason", "unclassified") for item in all_errors)
    return {
        "summary": {
            "lineCount": len(line_reports),
            "resolvedGroups": total_groups,
            "derivedGroups": total_derived_groups,
            "departureEvents": total_events,
            "explicitDepartureEvents": total_explicit_events,
            "inheritedDepartureEvents": total_inherited_events,
            "errorCount": len(all_errors),
            "errorReasonCounts": dict(reason_counts),
        },
        "lines": line_reports,
        "errors": all_errors,
        "warning": "Derived events are research candidates only. Validate service patterns, route coverage, licensing and source freshness before routing use.",
        "departureEventsPath": output_jsonl.name,
    }


def build_departure_index(jsonl_path: Path, sqlite_path: Path) -> dict[str, Any]:
    """Build a local indexed next-departure lookup database from resolved events."""
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(sqlite_path)
    counts = Counter()
    group_keys = set()
    try:
        connection.executescript("""
            PRAGMA journal_mode=DELETE;
            PRAGMA synchronous=NORMAL;
            CREATE TABLE departure_events (
                event_id INTEGER PRIMARY KEY,
                line_id TEXT NOT NULL,
                station TEXT NOT NULL,
                direction TEXT NOT NULL,
                date_group TEXT NOT NULL,
                departure_minute INTEGER NOT NULL,
                departure_time TEXT NOT NULL,
                route_names_json TEXT NOT NULL,
                route_mapping_status TEXT NOT NULL,
                schedule_status TEXT NOT NULL,
                filter_status TEXT NOT NULL,
                derivation_status TEXT NOT NULL,
                source_repository TEXT,
                source_commit TEXT,
                license TEXT,
                inherited_from_json TEXT NOT NULL,
                derivation_chain_json TEXT NOT NULL
            );
        """)
        insert_sql = """
            INSERT INTO departure_events (
                line_id, station, direction, date_group, departure_minute,
                departure_time, route_names_json, route_mapping_status,
                schedule_status, filter_status, derivation_status,
                source_repository, source_commit, license,
                inherited_from_json, derivation_chain_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        batch = []
        with jsonl_path.open("r", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                event = json.loads(line)
                batch.append((
                    event["lineId"], event["station"], event["direction"],
                    event["dateGroup"], int(event["departureMinute"]),
                    event["departureTime"],
                    json.dumps(event.get("routeNames", []), ensure_ascii=False),
                    event.get("routeMappingStatus", "unresolved"),
                    event.get("scheduleStatus", "unknown"),
                    event.get("filterStatus", "unknown"),
                    event.get("derivationStatus", "unknown"),
                    event.get("sourceRepository"), event.get("sourceCommit"),
                    event.get("license"),
                    json.dumps(event.get("inheritedFrom"), ensure_ascii=False),
                    json.dumps(event.get("derivationChain", []), ensure_ascii=False),
                ))
                counts["events"] += 1
                counts["routeMapping:" + event.get("routeMappingStatus", "unresolved")] += 1
                counts["derivation:" + event.get("derivationStatus", "unknown")] += 1
                group_keys.add((
                    event["lineId"], event["station"], event["direction"], event["dateGroup"]
                ))
                if len(batch) >= 5000:
                    connection.executemany(insert_sql, batch)
                    batch.clear()
        if batch:
            connection.executemany(insert_sql, batch)
        connection.executescript("""
            CREATE INDEX departure_lookup
                ON departure_events(line_id, station, direction, date_group, departure_minute);
            CREATE INDEX departure_by_minute
                ON departure_events(departure_minute);
        """)
        connection.execute(
            "CREATE TABLE index_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        metadata = {
            "schema": "metromind.next_departure_index.v1",
            "eventCount": counts["events"],
            "groupCount": len(group_keys),
            "routeMappingCounts": {
                key.split(":", 1)[1]: value for key, value in counts.items()
                if key.startswith("routeMapping:")
            },
            "derivationCounts": {
                key.split(":", 1)[1]: value for key, value in counts.items()
                if key.startswith("derivation:")
            },
            "sourceJsonl": jsonl_path.name,
            "sqliteFile": sqlite_path.name,
        }
        connection.executemany(
            "INSERT INTO index_metadata(key, value) VALUES (?, ?)",
            [(key, json.dumps(value, ensure_ascii=False)) for key, value in metadata.items()],
        )
        connection.commit()
    finally:
        connection.close()
    metadata["sizeBytes"] = sqlite_path.stat().st_size
    metadata["sha256"] = _sha256(sqlite_path)
    return metadata


def build_quality_analysis(root: Path, output: Path) -> dict[str, Any]:
    root = root.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"质量分析 staging 已存在，拒绝覆盖: {output}")
    if root not in output.parents:
        raise ValueError("分析输出目录必须位于项目根目录内")

    baseline = root / "data/baselines" / BASELINE_VERSION
    source_staging = root / SOURCE_STAGING
    baseline_manifest_path = baseline / "baseline-manifest.json"
    database_path = baseline / "data/normalized/beijing_rail_dataset.sqlite"
    xml_path = baseline / "data/raw/bjsubway_map/beijing.xml"
    archive_path = baseline / "data/raw/bjsubway_route_observations/full"
    graph_path = source_staging / "route_graph.json"
    transfer_path = source_staging / "transfer_time_candidates.json"

    required = (baseline_manifest_path, database_path, xml_path,
                archive_path / "source.json", graph_path, transfer_path)
    for path in required:
        if not path.is_file():
            raise FileNotFoundError(f"分析输入缺失: {path}")

    baseline_manifest = json.loads(baseline_manifest_path.read_text(encoding="utf-8"))
    raw_manifest_hash = _sha256(baseline / "data/raw/source-manifest.json")
    if raw_manifest_hash != baseline_manifest.get("rawSourceManifestSha256"):
        raise ValueError("基线 raw source-manifest 哈希不一致")
    baseline_artifacts = {
        item["path"]: item["sha256"] for item in baseline_manifest.get("artifacts", [])
    }
    for path in (database_path, xml_path, archive_path / "source.json"):
        relative = path.relative_to(baseline).as_posix()
        expected_hash = baseline_artifacts.get(relative)
        if not expected_hash or _sha256(path) != expected_hash:
            raise ValueError(f"基线文件哈希验证失败: {relative}")
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    transfer_bundle = json.loads(transfer_path.read_text(encoding="utf-8"))
    archive = read_archive(archive_path)

    with sqlite3.connect(database_path.resolve().as_uri() + "?mode=ro", uri=True) as database:
        xml_report = analyze_xml_directions(xml_path, archive)
        transfer_report = match_transfer_candidates(database, graph, transfer_bundle)
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary_dir = Path(tempfile.mkdtemp(prefix=".quality-", dir=output.parent))
        try:
            timetable_report = decode_timetable_candidates(
                database, temporary_dir / "timetable_departures.jsonl"
            )
            derived_timetable_report = resolve_derived_timetable_candidates(
                database, temporary_dir / "resolved_timetable_departures.jsonl"
            )
            departure_index_report = build_departure_index(
                temporary_dir / "resolved_timetable_departures.jsonl",
                temporary_dir / "timetable_index.sqlite",
            )
            inputs = {
                "baselineManifest": _sha256(baseline_manifest_path),
                "sqlite": _sha256(database_path),
                "xml": _sha256(xml_path),
                "operatorObservationManifest": _sha256(archive_path / "source.json"),
                "routeGraph": _sha256(graph_path),
                "transferCandidates": _sha256(transfer_path),
            }
            summary = {
                "schema": FUSION_SCHEMA,
                "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "baselineVersion": BASELINE_VERSION,
                "mode": "analysis_only_no_production_promotion",
                "xmlDirectionAnalysis": {
                    "overallUt": xml_report["overallUt"],
                    "overallDt": xml_report["overallDt"],
                    "byObservedDirection": xml_report["byObservedDirection"],
                    "unmatchedCount": xml_report["unmatchedCount"],
                },
                "transferTopologyMatch": transfer_report["summary"],
                "timetableDecode": {
                    **timetable_report["summary"],
                    "lineCount": timetable_report["lineCount"],
                    "derivedGroupCount": timetable_report["derivedGroupCount"],
                    "errorCount": timetable_report["errorCount"],
                    "filterIssueReasonCounts": timetable_report["filterIssueReasonCounts"],
                    "scheduleErrorReasonCounts": timetable_report["scheduleErrorReasonCounts"],
                    "errorSamples": timetable_report["errorSamples"],
                },
                "derivedTimetableResolution": derived_timetable_report["summary"],
                "nextDepartureIndex": departure_index_report,
                "productionPromotionAllowed": False,
                "inputHashes": inputs,
            }
            outputs = {
                "xml_directional_analysis.json": xml_report,
                "transfer_topology_match.json": transfer_report,
                "timetable_decode_report.json": timetable_report,
                "derived_timetable_resolution.json": derived_timetable_report,
                "quality_summary.json": summary,
            }
            for name, value in outputs.items():
                (temporary_dir / name).write_text(
                    json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            temporary_dir.rename(output)
        except BaseException:
            import shutil
            shutil.rmtree(temporary_dir, ignore_errors=True)
            raise
    return summary


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=root / DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        summary = build_quality_analysis(root, args.output)
    except (OSError, ValueError, KeyError, sqlite3.Error, ET.ParseError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
