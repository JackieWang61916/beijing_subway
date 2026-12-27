"""Compare independent operator publications without treating plans as train events."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import defaultdict

DAYS = (1, 5, 6, 7)
# Historical map index, resolved by matching each index's station set against
# today's line membership. IDs 9 and 17 predate the joining of Line 14. The
# old Batong/Line 1 hand-offs (11 and 0) are no longer changes of train.
LEGACY_IDS = (
    "L1-BT",
    "L2",
    "L4-DX",
    "L5",
    "L6",
    "L8",
    "L9",
    "L10",
    "L13",
    "L14",
    "L15",
    "L1-BT",
    "CP",
    "YZ",
    "FS",
    "CAE",
    "L7",
    "L14",
    "L16",
)
# Each entry is (stable line ID, direction of the operator's up/down columns).
# Map codes, timetable station codes and map ACCs are different namespaces.
LINES = {
    "01": ("L1-BT", "东行", "西行"),
    "02": ("L2", "外环", "内环"),
    "03": ("L3", "东行", "西行"),
    "04": ("L4-DX", "南行", "北行"),
    "05": ("L5", "南行", "北行"),
    "06": ("L6", "东行", "西行"),
    "07": ("L7", "东行", "西行"),
    "08": ("L8", "南行", "北行"),
    "09": ("L9", "南行", "北行"),
    "10": ("L10", "内环", "外环"),
    "11": ("L11", "南行", "北行"),
    "12": ("L12", "东行", "西行"),
    "13": ("L13", "东行", "西行"),
    "14": ("L14", "东北行", "西南行"),
    "15": ("L15", "东行", "西行"),
    "16": ("L16", "南行", "北行"),
    "17": ("L17", "南行", "北行"),
    "73": ("L18", "西行", "东行"),
    "19": ("L19", "南行", "北行"),
    "22": ("L22", "东行", "西行"),
    "88": ("DAE", "出城", "进城"),
    "89": ("XJ", "进城", "出城"),
    "91": ("S1", "进城", "出城"),
    "92": ("YF", "进城", "出城"),
    "94": ("CP", "进城", "出城"),
    "95": ("FS", "出城", "进城"),
    "96": ("YZ", "出城", "进城"),
    "98": ("CAE", "出城", "进城"),
    "79": ("YZ-T1", "西南行", "东北行"),
}


def legacy_defaults(xml_bytes, graph):
    """A separate historical routing cost, never a walk measurement."""
    stations = {(n["lineId"], n["name"]): n["id"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    result = {}
    for item in ET.fromstring(xml_bytes).findall("ex"):
        indices = [int(item.attrib[k]) for k in ("fl", "tl")]
        if not all(0 <= i < len(LEGACY_IDS) for i in indices):
            raise ValueError("旧版换乘文件使用未知线路编号")
        pair = tuple(stations[LEGACY_IDS[i], item.attrib["s"]] for i in indices)
        if pair[0] == pair[1]:
            continue
        seconds = int(item.attrib["t"])
        if pair in result or seconds <= 0:
            raise ValueError("旧版换乘文件中有重复或非法数值")
        result[pair] = seconds
    return result


def service_clock(value):
    """Only for Beijing's published *boundary* clocks in the current service day."""
    if value in (None, "", "—", "——", "--", "/"):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", value):
        raise ValueError(f"无效的运营方时刻 {value!r}")
    hour, minute = map(int, value.split(":"))
    return (hour + (24 if hour < 3 else 0)) * 60 + minute


def published_boundaries(lines):
    result = {}
    for line in lines:
        line_id, up, down = LINES[line["lineCode"]]
        for station in line["flTimes"]:
            name = station["stationName"]
            for prefix, direction in (("up", up), ("down", down)):
                first = service_clock(station.get(prefix + "FirstTime"))
                full = service_clock(station.get(prefix + "LastTime"))
                raw = station.get(prefix + "HalfLastTime") or ""
                dest = station.get(prefix + "HalfDestName") or ""
                if len(raw.split(",")) != len(dest.split(",")):
                    raise ValueError(f"区间末车方向数不符 {line_id} {name}")
                short = [
                    (stop, value)
                    for stop, item in zip(dest.split(","), raw.split(","))
                    if (value := service_clock(item)) is not None
                ]
                last = max([v for _, v in short] + ([] if full is None else [full]), default=None)
                if first is None and last is None:
                    continue
                key = line_id, name, direction
                if key in result:
                    raise ValueError(f"重复首末车记录 {key}")
                result[key] = dict(
                    officialFirst=first,
                    officialLast=last,
                    officialFullLast=full,
                    fullTo=station.get(prefix + "DestName"),
                    short=short,
                )
    if not result:
        raise ValueError("首末班来源为空")
    return result


def service_reference(key, day, baseline):
    """Report operator exceptions alongside the default table, never retime a run."""
    if key[0] == "DAE" and key[2] == "进城" and day == 7:
        last = {"大兴机场": 1410, "大兴新城": 1422}.get(key[1])
        if last is not None:
            return {
                **baseline,
                "officialLast": last,
                "officialFullLast": last,
                "sourceKey": "moa/bounds-26",
                "defaultLast": baseline["officialLast"],
            }
    return {**baseline, "sourceKey": "getTimeinfos"}


def compare_boundaries(graph, timetable, lines):
    """Count once per boardable station/direction/day, not once per pattern.

    The public table is not date-group specific. A match is only a consistency
    check, not confirmation of service on a particular holiday. The airport
    loop and rings have no unambiguous global 'full run' endpoint.
    """
    official = published_boundaries(lines)
    names = {n["id"]: n["name"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    availability = defaultdict(list)
    for p in timetable["patterns"]:
        passing = set(p["passing"])
        for i, node_id in enumerate(p["nodes"][: p["boardLimit"]]):
            if i in passing:
                continue
            key = p["lineId"], names[node_id], p["direction"]
            onward = set()
            for j in range(i + 1, len(p["nodes"])):
                if p["nodes"][j] == node_id:
                    break
                if j not in passing:
                    onward.add(names[p["nodes"][j]])
            if not onward:
                continue
            for day in DAYS:
                if day in p["weekdays"]:
                    availability[key, day].append((p["runs"][0][i + 2], p["runs"][-1][i + 2], onward))
    for key in sorted(set(official) | {k for k, day in availability}):
        line, name, direction = key
        for day in DAYS:
            ref = service_reference(key, day, official[key]) if key in official else None
            choices = availability.get((key, day), [])
            first = min((a for a, _, _ in choices), default=None)
            last = max((b for _, b, _ in choices), default=None)
            full = None
            differences = []
            if ref is None:
                differences.append("no_public_boundary")
            elif not choices and name == ref["fullTo"] and line not in {"L2", "L10"}:
                differences.append("terminal_only")
            elif not choices:
                differences.append("no_candidate_boarding")
            else:
                if first != ref["officialFirst"]:
                    differences.append("first_diff")
                if last != ref["officialLast"]:
                    differences.append("last_diff")
                if (
                    line not in {"L2", "L10", "CAE"}
                    and ref["fullTo"]
                    and ref["officialFullLast"] is not None
                ):
                    full = max((b for _, b, onward in choices if ref["fullTo"] in onward), default=None)
                    if full != ref["officialFullLast"]:
                        differences.append("full_last_diff")
            yield dict(
                lineId=line,
                station=name,
                direction=direction,
                day=day,
                candidateFirst=first,
                candidateLast=last,
                candidateFullLast=full,
                status="+".join(differences) or "match",
                **(ref or {}),
            )


def operator_plan(fangan):
    """Parse one complete planner answer. Cumulative gaps include unspecified costs."""
    legs, minutes = fangan["p"], fangan["m"]
    if not isinstance(legs, list) or not legs or type(minutes) is not int or minutes < 0:
        raise ValueError("无效的官方规划方案")
    previous, elapsed, rides, transfers, segments = None, 0, 0, [], []
    for leg in legs:
        if not isinstance(leg, list) or len(leg) < 2:
            raise ValueError("官方规划方案乘车段不完整")
        for j, row in enumerate(leg):
            if (
                not isinstance(row, list)
                or len(row) < 5
                or not row[1]
                or row[0] not in LINES
                or row[0] != leg[0][0]
                or not isinstance(row[2], str)
                or not row[2].isascii()
                or not row[2].isdigit()
            ):
                raise ValueError("无法识别的规划站序")
            point, current = (row[0], row[1]), int(row[2])
            if previous is None:
                if current:
                    raise ValueError("起始累计用时非零")
            elif j:
                if current <= elapsed:
                    raise ValueError("规划区间累计时间未递增")
                segments.append((previous, point, current - elapsed))
                rides += current - elapsed
            else:
                if current < elapsed:
                    raise ValueError("换乘累计用时倒退")
                transfers.append({"from": previous, "to": point, "plannerGapSec": current - elapsed})
            previous, elapsed = point, current
    return dict(
        plannerMinutes=minutes,
        cumulativeSeconds=elapsed,
        rideSeconds=rides,
        lines=[LINES[leg[0][0]][0] for leg in legs],
        transfers=transfers,
        segments=segments,
    )
