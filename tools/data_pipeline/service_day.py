"""Replay the frozen timetable on a service-day axis without editing the V6 index."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .fastest_route_quality import (
    _filter_times,
    _format_clock,
    _parse_clock,
    _route_names,
    _schedule_departures,
)


@dataclass(frozen=True, slots=True)
class Departure:
    event_id: int
    line: str
    station: str
    direction: str
    date_group: str
    minute: int
    routes: tuple[str, ...]
    derivation: str = "explicit"
    inherited_from_event_id: int | None = None

    def local_departure(self, service_date: date) -> datetime:
        """A civil timestamp for a supplied service date, never a calendar lookup."""
        return datetime.combine(service_date, time.min) + timedelta(minutes=self.minute)


def service_minutes(schedule: list[dict]) -> dict[int, int]:
    """Map V6 minutes to source-ordered minutes, with at most one midnight rollover."""
    mapped = {}
    previous = -1
    for block in schedule:
        # _schedule_departures sorts simple lists. The original order is evidence here.
        raw_times = ([_parse_clock(t) for t in block["trains"]]
                     if "trains" in block else _schedule_departures(block))
        for raw in raw_times:
            minute = raw
            if raw < 1440 and previous >= 1440:
                minute += 1440
            elif previous >= 23 * 60 and raw < 60:
                # A new 00:xx block after 23:xx belongs to the same service day.
                # A standalone 00:xx block has no such evidence.
                minute += 1440
            if raw in mapped or minute <= previous or minute >= 2880:
                raise ValueError(f"时刻重复、倒序或超出服务日范围: {raw}，上一时刻 {previous}")
            mapped[raw] = minute
            previous = minute
    return mapped


def explicit_schedule(group: dict, direction: dict) -> dict[int, tuple[int, tuple[str, ...]]]:
    """Reapply range and list filters in service order, including first_train/until."""
    times = service_minutes(group.get("schedule", []))
    if not times:
        return {}
    by_clock = defaultdict(list)
    for minute in times.values():
        by_clock[minute % 1440].append(minute)

    def resolve(raw):
        minute = _parse_clock(raw)
        if minute >= 1440:
            if minute not in by_clock[minute % 1440]:
                raise ValueError(f"缺少明确的次日发车: {raw}")
            return raw
        options = by_clock[minute]
        if len(options) != 1:
            raise ValueError(f"筛选时刻缺失或存在服务日歧义: {raw}")
        return _format_clock(options[0])

    filters = []
    for source in group.get("filters", []):
        rule = dict(source)
        if "trains" in rule:
            rule["trains"] = [resolve(value) for value in rule["trains"]]
        else:
            for field in ("first_train", "until"):
                if field in rule:
                    rule[field] = resolve(rule[field])
            if ("first_train" in rule and "until" in rule
                    and _parse_clock(rule["first_train"]) > _parse_clock(rule["until"])):
                raise ValueError(f"筛选窗口倒序: {rule}")
        filters.append(rule)
    valid_routes = _route_names(direction)
    defaults = [name for name in valid_routes if not direction[name]]
    if len(defaults) != 1:
        raise ValueError("默认交路不唯一")
    assignments, issues = _filter_times(list(times.values()), filters, valid_routes)
    if issues:
        raise ValueError(f"服务日交路筛选失败: {issues[0]}")
    return {
        raw: (minute, tuple(sorted(set(assignments.get(minute) or defaults))))
        for raw, minute in times.items()
    }


def load_service_day(index: sqlite3.Connection, line: str, payload: dict):
    """Resolve explicit rows first, then lift each inherited row from its immediate parent."""
    resolved = {}
    original_keys = {}
    used = set()
    changes = []
    schedules = {}
    exclusions = {}
    rows = index.execute(
        """SELECT event_id, station, direction, date_group, departure_minute,
                  route_names_json, derivation_status, derivation_chain_json,
                  filter_status, schedule_status
           FROM departure_events WHERE line_id=?
           ORDER BY json_array_length(derivation_chain_json), event_id""",
        (line,),
    )
    for event_id, station, direction, group, raw, labels, derivation, chain, filters, status in rows:
        key = station, direction, group
        if filters != "clean" or status != "decoded":
            raise ValueError(f"V6 时刻表未通过基础校验: {event_id}")
        source_id = None
        if derivation == "explicit":
            if key not in schedules:
                table = payload["timetable"][station][direction][group]
                schedules[key] = explicit_schedule(table, payload["train_routes"][direction])
            if raw not in schedules[key]:
                raise ValueError(f"V6 与原始时刻块不一致: {line} {key} {raw}")
            minute, routes = schedules[key][raw]
        elif derivation == "inherited":
            lineage = json.loads(chain)
            if not lineage:
                raise ValueError(f"继承事件缺少来源: {event_id}")
            step = lineage[-1]
            if (step["lineId"], step["station"], step["direction"], step["dateGroup"]) != (line, *key):
                raise ValueError(f"派生链目标不一致: {event_id}")
            offset = step["offsetMinutes"]
            parent_key = step["sourceStation"], step["sourceDirection"], step["sourceDateGroup"], raw - offset
            source_id = original_keys.get(parent_key)
            if source_id is None:
                raise ValueError(f"找不到继承事件的原始发车: {event_id}")
            parent = resolved[source_id]
            minute, routes = parent.minute + offset, parent.routes
            if step.get("exclude"):
                exclusions[key] = step
                if set(routes).intersection(step["exclude"]):
                    changes.append({
                        "eventId": event_id, "action": "excluded_after_replay", "lineId": line,
                        "station": station, "direction": direction, "dateGroup": group,
                        "inheritedFromEventId": source_id, "excludedRoutes": step["exclude"],
                        "v6Minute": raw, "serviceMinute": minute, "routes": list(routes),
                    })
                    continue
        else:
            raise ValueError(f"未知事件类型: {derivation}")
        if not 0 <= minute < 2880 or (*key, minute) in used or (*key, raw) in original_keys:
            raise ValueError(f"同一站位和日期组内时刻重复或越界: {event_id}")
        if not routes or not set(routes).issubset(_route_names(payload["train_routes"][direction])):
            raise ValueError(f"缺少有效交路定义: {event_id}")
        used.add((*key, minute))
        original_keys[*key, raw] = event_id
        resolved[event_id] = Departure(event_id, line, station, direction, group, minute, routes, derivation,
                                       source_id)
        old_routes = tuple(sorted(set(json.loads(labels))))
        if raw != minute or routes != old_routes:
            changes.append({
                "eventId": event_id, "action": "corrected", "lineId": line, "station": station,
                "direction": direction, "dateGroup": group, "derivation": derivation,
                "inheritedFromEventId": source_id,
                "v6Minute": raw, "serviceMinute": minute, "dayOffset": minute // 1440,
                "v6Time": _format_clock(raw), "serviceTime": _format_clock(minute),
                "v6Routes": list(old_routes), "routes": list(routes),
            })
    # A corrected filter can also admit a source departure which V6 never
    # copied. Record the gap without inventing a V6 event ID or new trip.
    for key, rule in exclusions.items():
        source = rule["sourceStation"], rule["sourceDirection"], rule["sourceDateGroup"]
        for event in resolved.values():
            if (event.station, event.direction, event.date_group) != source:
                continue
            minute = event.minute + rule["offsetMinutes"]
            if (*key, minute) in used or set(event.routes).intersection(rule["exclude"]):
                continue
            station, direction, group = key
            changes.append({
                "eventId": None, "action": "missing_in_v6", "lineId": line, "station": station,
                "direction": direction, "dateGroup": group, "inheritedFromEventId": event.event_id,
                "serviceMinute": minute, "routes": list(event.routes),
            })
    return resolved, changes
