"""10 号线站图复核。只构造分钟候选视图，不改 V11 文件或声明物理车次。"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from .p0_refresh import encode

RAW = Path("data/staging/p0-line10-2026-12-29")
CHECKS = Path("data/sources/line10_2026-12-29")
ASSET = "line10_loop_reference.json"
DATE = "2026-12-29"
PEER = "17a3c350518d4acc848331bf575179cbe836f035"
ARCHIVE_COMMIT = "974a979d8a522cb657be9c8c17796030d075fd3b"
SHA = re.compile(r"[0-9a-f]{64}")
FLAGS = dict(
    schema="metromind.line10_loop_reference.v1",
    asOf=DATE,
    lineId="L10",
    sourceId="bjsubway_line10_station_charts_20261229",
    observationMonth="2026-12",
    operatorTripId=None,
    serviceMonth=None,
    timePrecision="minute",
    clockBasis="posted_departure",
    arrivalSemantics="not_proven",
    physicalTripIdentity="not_proven",
    loopContinuity="inferred",
    productionPromotionAllowed=False,
    routingEligible=False,
    licenseStatus="local_research_pending_review",
    peerCommit=PEER,
    peerSha256="c3d359a2d45e930b4b4b58e6ca173ad1847a88e4c162fde5ed2d287e31da8a28",
)
DAYS = {"工作日": [1, 2, 3, 4, 5], "双休日": [6, 7]}
# Match specific printed runs, never sort a poster or deduce corrections by proximity.
WRAPS = {
    "images/1566.jpg": ([356, 300, 364], [356, 360, 364]),
    "images/494.jpg": ([359, 301, 305, 367], [359, 361, 365, 367]),
}
EXTRAS = {
    "images/1165.jpg": [360, 420],
    "images/1389.jpg": [428],
    "images/620.jpg": [405],
    "images/339.jpg": [1240],
}
CHANGE = dict(
    firstEventId=102445,
    node="L10:code:1047",
    station="十里河",
    direction="内环",
    dateGroup="双休日",
    oldMinute=370,
    newMinute=371,
    sourceKey="images/2060.jpg",
    imageSha256="b64d174b18105bb56a7570a5086347d87446e3171cdfdd9843ba8bb88a15b61f",
    adjacentSourceKeys=["images/2057.jpg", "images/2036.jpg"],
    adjacentMinutes=[368, 373],
)


def normalize_poster(key, clocks):
    result = list(clocks)
    if key in WRAPS:
        raw, normalized = WRAPS[key]
        starts = [i for i in range(len(result)) if result[i : i + len(raw)] == raw]
        if len(starts) != 1:
            raise ValueError("跨小时行的邻钟不一致")
        i = starts[0]
        result[i : i + len(raw)] = normalized
    if key == "images/339.jpg" and not any(
        result[i : i + 4] == [1237, 1242, 1240, 1248] for i in range(len(result))
    ):
        raise ValueError("长春桥的原始倒序行不符")
    for m in EXTRAS.get(key, []):
        if result.count(m) != 1:
            raise ValueError("待核的额外印次缺失或重复")
        result.remove(m)
    if (
        not result
        or any(type(m) is not int or not 0 <= m < 2880 for m in result)
        or any(a >= b for a, b in zip(result, result[1:]))
    ):
        raise ValueError("站图时刻为空、重复或倒序")
    return result


def inspect_seams(patterns, names, order, *, line_id="L10"):
    """Replay the cut bijection by rank, checking both sides independently.

    Originating services may approach the cut. Returning services may be
    joined *into*, but may not depart again from their named terminal.
    """
    if line_id not in ("L2", "L10") or len(set(order)) != len(order) or not order:
        raise ValueError("环线站序重复")
    entrants, departures = defaultdict(list), defaultdict(list)
    seen = set()
    for p in patterns:
        direction, group = p["direction"], p["dateGroup"]
        if (
            p["lineId"] != line_id
            or direction not in ("内环", "外环")
            or group not in DAYS
            or p["weekdays"] != DAYS[group]
            or p["passing"]
            or len(p["routeNames"]) != 1
        ):
            raise ValueError("环线线路、方向、日期组或停站规则不符")
        scope = direction, group
        route = p["routeNames"][0]
        stops = order if direction == "内环" else order[::-1]
        limit = p["boardLimit"]
        own = p["nodes"][:limit]
        if len(own) < 2 or len(own) != limit or own[0] not in stops:
            raise ValueError("环线交路缺站")
        start = stops.index(own[0])
        if own != stops[start : start + limit]:
            raise ValueError("环线原始区间不是该方向连续站序")
        returning = route.endswith("回库车")
        if returning:
            if start or route[:-3] != names[own[-1]] or len(p["nodes"]) != limit:
                raise ValueError("回库交路越过终点")
        else:
            if own[-1] != stops[-1]:
                raise ValueError("首尾接续未在切口结束")
            if route == "环行":
                if start:
                    raise ValueError("全圈交路起点错误")
            elif not start or not (
                (line_id == "L2" and route == "北京站始发空车" and names[own[0]] == "北京站")
                or (line_id == "L10" and route == names[own[0]] + "出库车")
                or (line_id == "L10" and route == "双井始发空车" and names[own[0]] == "双井"
                    and scope == ("外环", "工作日"))
            ):
                raise ValueError("非乘客区间或未知始发交路")
        for r in p["runs"]:
            if (
                len(r) != len(p["nodes"]) + 2
                or not r[0]
                or r[0] in seen
                or any(a >= b for a, b in zip(r[2:], r[3:]))
                or r[2] < 0
                or r[-1] >= 2880
                or (r[1] != 0) == returning
            ):
                raise ValueError("环线班次或接续编号不合法")
            seen.add(r[0])
            if not start:
                departures[scope].append((r[2], r[0], p, r))
            if not returning:
                entrants[scope].append((r[1 + limit], r[0], p, r))
    if set(entrants) != set(departures) or not entrants:
        raise ValueError("首尾方向或日期组不配对")
    result = []
    for scope in sorted(entrants):
        left, right = sorted(entrants[scope]), sorted(departures[scope])
        if any(len(set(e[0] for e in side)) != len(side) for side in (left, right)):
            raise ValueError("首尾同分钟接续存在歧义")
        if line_id == "L2":
            # There are additional starts at Jishuitan/Xizhimen throughout
            # the day. Check an injective, ordered subset, never zip the
            # first N departures or join a return service past its depot.
            referenced = {item[3][1] for item in left}
            right = [r for r in right if r[1] in referenced]
        if len(left) != len(right):
            raise ValueError("首尾可接续事件数量不等")
        for rank, (a, b) in enumerate(zip(left, right, strict=True), 1):
            minute, eid, p, r = a
            next_minute, tid, q, other = b
            n, m = p["boardLimit"], q["boardLimit"]
            gap = next_minute - minute
            # Observed cut intervals for these four schedules. Never correct a missing train by interpolation.
            if (
                tid != r[1]
                or p["nodes"][n:] != q["nodes"][:m]
                or r[n + 2 :] != other[2 : m + 2]
                or not ((1 <= gap <= 7) if line_id == "L2" else (2 <= gap <= 8))
            ):
                raise ValueError("首尾班序、引用、复制区间或间隔不符")
            result.append(
                dict(
                    direction=scope[0],
                    dateGroup=scope[1],
                    rank=rank,
                    firstEventId=eid,
                    nextEventId=tid,
                    gapMinutes=gap,
                    fromNode=p["nodes"][n - 1],
                    toNode=q["nodes"][0],
                    incomingRoute=p["routeNames"][0],
                    outgoingRoute=q["routeNames"][0],
                    terminal=names[q["nodes"][m - 1]] if not other[1] else None,
                    overnight=next_minute >= 1440,
                    status="inferred",
                )
            )
    return result


# These are station-local conflicts, not a reason to discard the complete trains.
CONFLICTS = {
    106283: ("L10:code:1089", "外环", 1135, "车道沟", "宋家庄", "images/339.jpg"),
    65769: ("L10:code:1027", "内环", 1187, None, "成寿寺", "images/2069.jpg"),
    106359: ("L10:code:1027", "外环", 1394, "车道沟", "巴沟", "images/2072.jpg"),
}


def line10_view(base, reference, *, station_reference=None):
    """Validate against the actual V11 input before composing the two independent views."""
    if (
        any(
            k not in reference or type(reference[k]) is not type(v) or reference[k] != v
            for k, v in FLAGS.items()
        )
        or reference["baseTimetableSha256"] != hashlib.sha256(encode(base)).hexdigest()
        or not SHA.fullmatch(reference["receiptsSha256"])
        or reference["change"] != CHANGE
        or hashlib.sha256(
            encode({key: reference[key] for key in ("change", "terminalConflicts", "boundaryIssues")})
        ).hexdigest()
        != "d59add347809942c46264dfcf28a24b4e1a7cc1b84a97748deff882be153cd07"
    ):
        raise ValueError("10 号线站图、版本、时刻精度或证据资格不符")
    if station_reference is not None:
        from .line9_weekend import reference_view

        active = reference_view(base, station_reference)
    else:
        active = base
    records = reference["terminalConflicts"]
    if len(records) != len(CONFLICTS) or {q["firstEventId"] for q in records} != set(CONFLICTS):
        raise ValueError("终点色标记录缺失或重复")
    for item in records:
        if (
            item["status"] != "conflicting_terminus_marker"
            or item["dateGroup"] != "工作日"
            or not SHA.fullmatch(item["imageSha256"])
            or not item["message"]
            or (
                item["node"],
                item["direction"],
                item["minute"],
                item["printedTerminal"],
                item["candidateTerminal"],
                item["sourceKey"],
            )
            != CONFLICTS[item["firstEventId"]]
        ):
            raise ValueError("终点色标与核对的事件不一致")
    boundaries = reference["boundaryIssues"]
    if (
        len(boundaries) != 27
        or len({(q["sourceKey"], q["kind"], q["to"]) for q in boundaries}) != len(boundaries)
        or any(
            row["kind"] not in ("full", "short")
            or not row["message"]
            or not SHA.fullmatch(row["imageSha256"])
            or row["dateGroup"] not in DAYS
            or not row["node"].startswith("L10:")
            for row in boundaries
        )
    ):
        raise ValueError("首末班冲突台账不符")
    change = reference["change"]
    eid, node = change["firstEventId"], change["node"]
    updated, index = [], {}
    for pattern in active["patterns"]:
        if pattern["lineId"] != "L10":
            updated.append(pattern)
            continue
        runs = []
        for run in pattern["runs"]:
            if run[0] in index:
                raise ValueError("10 号线事件重复")
            if run[0] == eid or run[1] == eid:
                limit = pattern["boardLimit"]
                left, right = (0, limit) if run[0] == eid else (limit, len(pattern["nodes"]))
                pos = pattern["nodes"].index(node, left, right)
                if (
                    pattern["direction"] != change["direction"]
                    or pattern["dateGroup"] != change["dateGroup"]
                    or pattern["weekdays"] != DAYS[change["dateGroup"]]
                    or pos in pattern["passing"]
                    or run[pos + 1 : pos + 4] != [368, change["oldMinute"], 373]
                ):
                    raise ValueError("站图修订与原始事件不符")
                run = list(run)
                run[pos + 2] = change["newMinute"]
            runs.append(run)
            index[run[0]] = pattern, run
        updated.append({**pattern, "runs": runs})
    gaps = [q for q in active["boardingGaps"] if q["lineId"] == "L10"]
    if (
        eid not in index
        or len(gaps) != 1
        or gaps[0]["node"] != node
        or gaps[0]["firstEventIds"] != [eid]
        or any(gaps[0][k] != change[k] for k in ("direction", "dateGroup", "sourceKey"))
    ):
        raise ValueError("被撤销的候车提示与修订不符")
    for row in records:
        pattern, run = index[row["firstEventId"]]
        i = pattern["nodes"].index(row["node"], 0, pattern["boardLimit"])
        if (
            pattern["dateGroup"] != row["dateGroup"]
            or pattern["direction"] != row["direction"]
            or i in pattern["passing"]
            or run[2 + i] != row["minute"]
            or i == len(pattern["nodes"]) - 1
        ):
            raise ValueError("冲突色标与实际上车位置不符")
    return {
        **active,
        "patterns": updated,
        "boardingGaps": [q for q in active["boardingGaps"] if q["lineId"] != "L10"],
        "boardingDisputes": [*active["boardingDisputes"], *records],
    }


def active_view(assets):
    from .line9_weekend import ASSET as WEEKEND, read_view

    if not (assets / ASSET).is_file():
        return read_view(assets)
    return line10_view(
        json.loads((assets / "network_timetable.json").read_bytes()),
        json.loads((assets / ASSET).read_bytes()),
        station_reference=(
            json.loads((assets / WEEKEND).read_bytes()) if (assets / WEEKEND).is_file() else None
        ),
    )
