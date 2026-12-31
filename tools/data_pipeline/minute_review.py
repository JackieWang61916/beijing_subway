"""Apply reviewed station departure minutes on the research view only.

A source event can appear at more than one station and in a copied ring
suffix. Only an exact boarding position is a decision. Never retime the
frozen service table, an arrival, or a through-service seam.
"""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from .departure_review import BASE, PIN as PREVIOUS_PIN, network_view as previous_view
from .line10_loop import DATE, DAYS, PEER, inspect_seams
from .p0_evidence import minute_digest, validate_gaps
from .p0_refresh import encode

ASSET = "network_minute_reference.json"
WORK = Path("data/staging/p0-minute-2026-12-29")
REPORTS = Path("data/sources/minute_review_2026-12-31")
REVIEW_DATE = "2026-12-31"
FINAL_WORK = Path("data/staging/p0-minute-2026-12-31")
PIN = "f8f59051d0ff277b77d93e870d9780bc925b59e155a75c41b9f9fae71112a21e"
FLAGS = dict(
    schema="metromind.network_minute_reference.v1",
    asOf=REVIEW_DATE,
    departureEvidenceDate=DATE,
    baseTimetableSha256=BASE,
    departureReferenceSha256=PREVIOUS_PIN,
    peerRevision=PEER,
    clockBasis="posted_departure",
    timePrecision="minute",
    serviceMonth=None,
    operatorTripId=None,
    physicalTripIdentity="not_proven",
    arrivalSemantics="not_proven",
    walkingSecondsConfirmed=False,
    routingEligible=False,
    productionPromotionAllowed=False,
)


def align_departures(events, old, latest, flagged, readings, boundaries=None):
    """Compare full, ordered passenger columns after exclusions, with independent readings.

    The upstream chart can re-label an unchanged service. Its labels are
    checked on every edited row and never imported as a route definition.
    """
    boundaries = boundaries or {}
    if not events or len(events) != len(old) or len(events) != len(latest):
        raise ValueError("可上车班次数与站图不符")
    ids = {evt for _, evt, _ in events}
    if len(ids) != len(events) or not set(boundaries) <= ids:
        raise ValueError("原始班次重复或首末车事件无效")
    for column in events, old, latest:
        times = [row[0] for row in column]
        if any(type(m) is not int or not 0 <= m < 2880 for m in times) or times != sorted(set(times)):
            raise ValueError("同分钟、倒序或无效的发车时刻")
    targets = {minute for minute, _ in latest}
    if sorted(evt for m, evt, _ in events if m not in targets) != sorted(flagged):
        raise ValueError("原始预警与当前发车序列不符")
    decisions = []
    for rank, ((m, eid, actual), (before, roles), (printed, peer)) in enumerate(
        zip(events, old, latest, strict=True), 1
    ):
        if m == printed:
            # Previously accepted 13-line departures already use the newer column.
            continue
        if before != m or actual != roles or peer != roles:
            raise ValueError("原始交路、上车时刻与校对列不一致")
        result = "use_departure"
        field, summary = boundaries.get(eid, (None, None))
        if field is not None:
            if field not in {"first", "full_last", "short_last"} or summary not in (before, printed):
                raise ValueError("运营方首末班边界不能与两份时刻对应")
            if summary != printed:
                if summary >= printed:
                    raise ValueError("首末班冲突需单独评估，禁止延后较早的站图")
                result = "hold_" + field
        decisions.append(
            dict(
                firstEventId=eid,
                ordinal=rank,
                previous=m,
                posted=printed,
                routeNames=roles,
                flagged=eid in flagged,
                boundary=field,
                summary=summary,
                disposition=result,
            )
        )
    if [[r["firstEventId"], r["posted"]] for r in decisions] != readings:
        raise ValueError("逐项读图与按班次顺序比对结果不一致")
    return decisions


def review_loop(table):
    """The current line 2 cut runs from Xizhimen to Jishuitan (inner), reversed for outer."""
    order = [f"L2:code:{k}" for k in range(218, 200, -1)]
    names = {node: node for node in order}
    names.update({order[0]: "积水潭", order[-1]: "西直门", order[8]: "北京站"})
    return inspect_seams(
        [p for p in table["patterns"] if p["lineId"] == "L2"], names, order, line_id="L2"
    )


def _edited_patterns(patterns, scopes):
    pending = defaultdict(list)
    for s in scopes:
        for row in s["decisions"]:
            if row["disposition"] == "use_departure":
                pending[row["firstEventId"]].append((s, row))
    output, seen, copies = [], set(), []
    for p in patterns:
        limit = p["boardLimit"]
        runs = []
        changed = False
        for raw in p["runs"]:
            new = raw
            for role, eid in enumerate(raw[:2]):
                for station, row in pending.get(eid, ()):
                    start, stop = (
                        (limit, len(p["nodes"])) if role else (0, min(limit, len(p["nodes"]) - 1))
                    )
                    i = p["nodes"].index(station["node"], start, stop)
                    if (
                        any(
                            p[k] != station[k] for k in ("lineId", "direction", "dateGroup", "weekdays")
                        )
                        or (role and p["lineId"] != "L2")
                        or (not role and row["routeNames"] != p["routeNames"])
                        or i in p["passing"]
                        or new[i + 2] != row["previous"]
                    ):
                        raise ValueError("修改超出可上车范围或站位与原始发车分钟不符")
                    if role:
                        copies.append([raw[0], eid, station["node"]])
                    else:
                        key = (eid, station["node"])
                        if key in seen:
                            raise ValueError("同一上车事件重复修改")
                        seen.add(key)
                    if new is raw:
                        new = list(raw)
                        changed = True
                    new[i + 2] = row["posted"]
            if new is not raw and any(a >= b for a, b in zip(new[2:], new[3:])):
                raise ValueError("站间分钟不递增")
            runs.append(new)
        if changed and any(
            any(a > b for a, b in zip(x[2:], y[2:], strict=True)) for x, y in zip(runs, runs[1:])
        ):
            raise ValueError("修订导致同一交路越行")
        output.append({**p, "runs": runs} if changed else p)
    if len(seen) != sum(map(len, pending.values())):
        raise ValueError("未匹配全部待修订事件")
    return output, sorted(copies)


def update_connections(table, connections):
    """Restore only station-marker conflicts that now match both original legs and their seam."""
    waiting = {r["firstEventId"]: r for r in table["withheldThroughServices"]}
    cross = {
        r[0]: (p, r) for p in table["patterns"] if p["routeNames"] == ["房-9跨线车"] for r in p["runs"]
    }
    usable = list(table["throughServices"])
    if len(waiting) != len(connections) or len(waiting) != len(table["withheldThroughServices"]):
        raise ValueError("待核对跨线车数量不符")
    for pair in connections:
        link = waiting.pop(pair["firstEventId"], None)
        if (
            link is None
            or link["nextEventId"] != pair["nextEventId"]
            or link["status"] != "withheld_station_minute_conflict"
            or len(link["conflicts"]) != 1
        ):
            raise ValueError("跨线车关联不符")
        item = link["conflicts"][0]
        p, run = cross[link["firstEventId"]]
        q, tail = cross[link["nextEventId"]]
        if (
            item["eventId"] != pair["conflictEventId"]
            or item["sourceKey"] != pair["sourceKey"]
            or item["node"] != pair["node"]
            or item["chartMinute"] != pair["posted"]
            or run[2 + p["nodes"].index(item["node"])] != item["chartMinute"]
            or (p["nodes"][-1], q["nodes"][0]) != (link["fromNode"], link["toNode"])
            or not (run[-1] == tail[2] == link["seamMinute"] == pair["seamMinute"])
            or p["dateGroup"] != "工作日"
            or q["weekdays"] != p["weekdays"]
            or p["weekdays"] != DAYS["工作日"]
            or q["dateGroup"] != "工作日"
            or p["passing"]
            or q["passing"]
            or len(link["sourceKeys"]) != 23
        ):
            raise ValueError("跨线车标记、同日乘降顺序或郭公庄衔接不符")
        promoted = {k: v for k, v in link.items() if k != "conflicts"}
        usable.append({**promoted, "status": "poster_matched_candidate"})
    if len(usable) != 18 or any(
        len({r[k] for r in usable}) != 18 for k in ("firstEventId", "nextEventId")
    ):
        raise ValueError("跨线车重复或缺失")
    return {**table, "throughServices": usable, "withheldThroughServices": []}


def restrict_turnback(previous, decision):
    """Drop the unsupported onward segment only. The preceding station clocks stay immutable."""
    if (
        decision["lineId"] != "L4-DX"
        or decision["dateGroup"] != "工作日"
        or decision["direction"] != "南行"
        or decision["firstEventId"] != 243119
        or decision["physicalTripConfirmed"] is not False
        or decision["retimed"] is not False
        or decision["status"] != "withhold_unproven_tail"
    ):
        raise ValueError("短交路限制超出复核范围")
    matches = [
        (p, r)
        for p in previous["patterns"]
        if p["lineId"] == decision["lineId"]
        for r in p["runs"]
        if r[0] == decision["firstEventId"]
    ]
    if len(matches) != 1:
        raise ValueError("短交路原始事件缺失或重复")
    source, run = matches[0]
    if (
        source["nodes"] != decision["originalNodes"]
        or source["routeNames"] != ["新宫小交路"]
        or source["dateGroup"] != decision["dateGroup"]
        or source["direction"] != decision["direction"]
        or source["weekdays"] != DAYS["工作日"]
        or source["passing"]
        or run[1]
        or source["boardLimit"] != 25
        or len(source["runs"]) < 2
        or source["nodes"][-3:]
        != [decision["lastBoardableNode"], decision["retainedTerminal"], decision["heldTerminal"]]
        or minute_digest(run) != decision["originalRunSha256"]
    ):
        raise ValueError("待核尾段与原始站序、时刻或日期不符")
    (target,) = [
        p
        for p in previous["patterns"]
        if p["lineId"] == source["lineId"]
        and p["direction"] == source["direction"]
        and p["dateGroup"] == source["dateGroup"]
        and p["weekdays"] == source["weekdays"]
        and p["nodes"] == source["nodes"][:-1]
        and p["routeNames"] == ["公益西桥回库车"]
        and p["boardLimit"] == 24
        and not p["passing"]
    ]
    shorter = sorted([*target["runs"], run[:-1]], key=lambda x: x[2])
    if any(any(x > y for x, y in zip(a[2:], b[2:], strict=True)) for a, b in zip(shorter, shorter[1:])):
        raise ValueError("短交路的最迟可乘站与沿线站序不符")
    changed = []
    for p in previous["patterns"]:
        if p is source:
            p = {**p, "runs": [r for r in p["runs"] if r is not run]}
        elif p is target:
            p = {**p, "runs": shorter}
        changed.append(p)
    return {**previous, "patterns": changed}


def _project(previous, ref):
    if (
        previous["routingEligible"]
        or previous["productionPromotionAllowed"]
        or previous["physicalTripIdentity"] != "not_proven"
    ):
        raise ValueError("校订表仅用于研究层发车试算")
    validate_gaps(previous, previous["boardingGaps"])
    waiting = {g["sourceKey"]: g for g in previous["boardingGaps"]}
    retained = []
    for stat in ref["stations"]:
        g = waiting.pop(stat["sourceKey"], None)
        pairs = sorted((e["firstEventId"], e["previous"]) for e in stat["decisions"] if e["flagged"])
        if (
            g is None
            or any(g[k] != stat[k] for k in ("node", "dateGroup", "direction", "lineId"))
            or g["firstEventIds"] != [i for i, _ in pairs]
            or minute_digest(pairs) != g["eventMinutesSha256"]
        ):
            raise ValueError("上车预警与待处理记录不符")
        held = sorted(
            e["firstEventId"] for e in stat["decisions"] if e["disposition"] != "use_departure"
        )
        if held:
            if g["firstEventIds"] != held or g["lineId"] != "L13":
                raise ValueError("被保留的边界与历史预警不符")
            retained.append(g)
    if waiting:
        raise ValueError("仍存在缺少结论的分钟争议")
    patterns, copies = _edited_patterns(previous["patterns"], ref["stations"])
    if copies != ref["loopCopies"]:
        raise ValueError("接续区间变更范围不符")
    bounds = []
    matched = list(ref["matchedBoundaries"])
    for item in previous["boundaryReferences"]:
        if item in matched:
            matched.remove(item)
            item = {**item, "status": "match"}
        bounds.append(item)
    if matched:
        raise ValueError("首末班原始状态不符")
    retained.extend(ref["additionalCautions"])
    table = dict(previous, patterns=patterns, boardingGaps=retained, boundaryReferences=bounds)
    table = restrict_turnback(table, ref["turnback"])
    if len(review_loop(table)) != 645:
        raise ValueError("2 号线首尾接续数不符")
    validate_gaps(table, retained)
    return update_connections(table, ref["connections"])


def apply_minutes(previous, reference):
    if (
        sha256(encode(reference)).hexdigest() != PIN
        or any(reference.get(k) != v for k, v in FLAGS.items())
        or sha256(encode(previous)).hexdigest() != reference["previousViewSha256"]
    ):
        raise ValueError("发车分钟补充表或依赖视图与核验版本不符")
    return _project(previous, reference)


def network_view(assets):
    from .transfer_profile import ASSET as WALK, PIN as WALK_PIN

    previous = previous_view(assets)
    file = assets / ASSET
    if not file.is_file():
        return previous
    transfer = assets / WALK
    if not transfer.is_file() or sha256(transfer.read_bytes()).hexdigest() != WALK_PIN:
        raise ValueError("缺失本版配套换乘表或换乘表版本错误")
    return apply_minutes(previous, json.loads(file.read_bytes()))
