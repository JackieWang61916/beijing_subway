"""Verify transfer directions, notional planner gaps and sensitivity to the seven app settings."""

import argparse
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .json5_adapter import _read_json5
from .minute_review import ASSET, DATE, PIN, REPORTS, WORK, network_view
from .minute_sources import load, _jsonl
from .official_crosscheck import LINES
from .p0_all_pairs import DATES
from .p0_refresh import PENDING, digest, rows
from .p0_report import _run_engine

TIMES = [345, 465, 720, 1080, 1320, 1425]
WALKS = [1, 2, 3, 5, 8, 10, 15]


def derive_approaches(entries, a, entering, b, leaving):
    def matches(first, source_dir, second, dest_dir):
        return [
            e
            for e in entries
            if e["from"] == first
            and e["to"] == second
            and e.get("from_direction", source_dir) == source_dir
            and e.get("to_direction", dest_dir) == dest_dir
        ]

    options = matches(a, entering, b, leaving)
    reverse = not options
    if reverse:
        options = matches(b, leaving, a, entering)
    if len(options) != 1:
        raise ValueError("换乘方向与上游约束未唯一对应")
    source = options[0]
    minutes = source["minutes"]
    if minutes < 0 or int(minutes * 60) != minutes * 60:
        raise ValueError("开源换乘估计不合法")
    # A same-platform zero is a convention. Do not create a zero-second
    # walk or invert an approach-specific time for an undocumented return.
    return dict(
        seconds=None,
        estimateSeconds=None if reverse or not minutes else int(minutes * 60),
        upstreamMinutes=minutes,
        distanceMetres=source["distance"],
        stairs=source["stairs"],
        basis=(
            "reverse_not_observed"
            if reverse
            else "same_platform_marker" if not minutes else "peer_estimate"
        ),
        walkMeasured=False,
        sameMonthWalk=False,
        defaultApplied=False,
    )


def _key(leg, minute):
    if len(leg) != 2 or leg[0][0] != leg[1][0] or int(leg[0][2]) >= int(leg[1][2]):
        raise ValueError("对照必须是有向单段")
    return leg[0][0], leg[0][1], leg[1][1], minute


def pair_controls(legs, minute, controls):
    if len(legs) != 2 or not all(len(v) == 2 for v in legs):
        raise ValueError("换乘对照站数不符")
    a, b = legs
    if a[1][1] != b[0][1] or a[0][0] == b[0][0] or int(a[0][2]) != 0:
        raise ValueError("换乘站与线路不符")
    ids = []
    total = int(b[1][2])
    for leg in legs:
        record = controls.get(_key(leg, minute))
        if not record or int(leg[1][2]) - int(leg[0][2]) != record[0]:
            raise ValueError("缺少同方向同时刻单段对照，或区间累计差不符")
        total -= record[0]
        ids.append(record[1])
    if total <= 0 or total != int(b[0][2]) - int(a[1][2]):
        raise ValueError("非正累计时间差")
    return total, ids


def _adjacency(table, names):
    index = defaultdict(set)
    for p in table["patterns"]:
        for i, (a, b) in enumerate(zip(p["nodes"], p["nodes"][1:])):
            if i >= p["boardLimit"] or i in p["passing"] or i + 1 in p["passing"]:
                continue
            index[p["lineId"], names[a], names[b]].add((a, b, p["direction"]))
    return index


def _proofs(work):
    controls = {}
    cases = []
    source = []
    root = work / "sources"
    for r in rows(work / "walk-requests-full.jsonl"):
        file = root / r["key"]
        receipt = load(Path(str(file) + ".meta"))
        query = urlsplit(r["url"])
        params = parse_qs(query.query)
        if (
            receipt["url"] != r["url"]
            or receipt["key"] != r["key"]
            or receipt["sha256"] != digest(file)
            or receipt["bytes"] != file.stat().st_size
            or not file.resolve().is_relative_to(root.resolve())
            or not receipt["collectedAt"].startswith(DATE)
            or query.scheme != "https"
            or query.netloc != "map.bjsubway.com"
            or query.path != "/searchstartend"
            or params["mintype"] != ["1"]
            or params["start"] != [r["origin"]]
            or params["end"] != [r["destination"]]
            or params["time"] != [f"{r['minute']//60:02}:{r['minute']%60:02}"]
        ):
            raise ValueError("官网换乘回执与查询不符")
        result = load(file)
        if (
            result["result"] != "success"
            or result["reach"] is not None
            or result["reachfangan"]
            or len(result["fangan"]) != 1
        ):
            raise ValueError("官网给出新的可达性或多条方案，需重新核验")
        legs = result["fangan"][0]["p"]
        if legs[0][0][1] != r["origin"] or legs[-1][-1][1] != r["destination"]:
            raise ValueError("规划回执站序错误")
        if r["kind"] == "control":
            (leg,) = legs
            k = _key(leg, r["minute"])
            if int(leg[0][2]) or k in controls:
                raise ValueError("单段对照重复或起点累计值不符")
            controls[k] = (int(leg[1][2]), r["key"])
        else:
            cases.append((r, legs))
        source.append(
            dict(
                **receipt,
                kind=r["kind"],
                provider="map.bjsubway.com",
                licenseStatus=PENDING,
                reachKnown=False,
            )
        )
    if len(cases) != 60 or len(controls) != 72 or len({q["key"] for q in source}) != 132:
        raise ValueError("换乘验证矩阵不完整")
    return controls, cases, source


def inspect_transfers(work, table):
    root = work / "sources"
    graph = load(Path("apps/mobile/assets/beijing_route_candidate.json"))
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    labels = {n["id"]: n["name"] for n in graph["lines"]}
    index = _adjacency(table, names)
    unknown = {(r["fromNode"], r["toNode"]): r for r in table["walks"] if r["seconds"] is None}
    sources = {q["key"]: q for q in rows(REPORTS / "receipts.jsonl")}
    controls, cases, files = _proofs(work)
    refs = ["gh/metadata.json5", "gh/metadata-old.json5"]
    current, old = [_read_json5(root / k)["transfers"] for k in refs]
    details = defaultdict(list)
    for p in sorted((root / "transfer-sites").glob("*.json")):
        details[load(p)["data"]["station"]["stationName"]].append(p.relative_to(root).as_posix())
    summary = {}
    for request, legs in cases:
        gap, check = pair_controls(legs, request["minute"], controls)
        a, b = legs
        first, second = LINES[a[0][0]][0], LINES[b[0][0]][0]
        start, hub, end = a[0][1], a[1][1], b[1][1]
        ((origin, x, entering),) = index[first, start, hub]
        ((y, target, leaving),) = index[second, hub, end]
        edge = unknown[x, y]
        if (
            edge["basis"] != "unknown"
            or edge["status"] != "unknown_assumption"
            or edge["topologyStatus"] != "official_confirmed"
            or edge["directionStatus"] != "official_confirmed"
            or old[hub] != current[hub]
            or len(details[hub]) != 2
        ):
            raise ValueError("方向、换乘资料或上游口径发生变化")
        entry = derive_approaches(current[hub], labels[first], entering, labels[second], leaving)
        tags = (
            refs
            + details[hub]
            + (
                ["official/yan-historical.html", "walk/context-0.html", "walk/yan-moa.html"]
                if hub == "阎村东"
                else [
                    "official/rong-overpass.html",
                    "walk/context-1.html",
                    "walk/context-2.html",
                    "walk/eyz.html",
                ]
            )
        )
        if any(digest(root / k) != sources[k]["sha256"] for k in tags):
            raise ValueError("换乘依据发生变化")
        record = summary.setdefault(
            (origin, target),
            dict(
                station=hub,
                origin=start,
                destination=end,
                originNode=origin,
                targetNode=target,
                fromNode=x,
                toNode=y,
                fromLine=first,
                toLine=second,
                fromDirection=entering,
                toDirection=leaving,
                transferType=edge["kind"],
                requiresExit=edge["kind"] == "out_of_station",
                samePlatform=hub == "阎村东",
                reentryRequired=edge["kind"] == "out_of_station",
                verifiedOn=DATE,
                timeRestrictions="not_confirmed",
                sourceKeys=tags,
                plannerGapSeconds=gap,
                plannerGapMeaning="elapsed_difference_only",
                assumptionMinutes=5,
                probes=[],
                controlKeys=[],
                **entry,
            ),
        )
        if (
            record["plannerGapSeconds"] != gap
            or record["fromDirection"] != entering
            or record["toDirection"] != leaving
        ):
            raise ValueError("规划时段差异需单独审计")
        record["probes"].append(dict(minute=request["minute"], key=request["key"]))
        record["controlKeys"].extend(check)
    if (
        len(unknown) != 4
        or len(summary) != 10
        or {(r["fromNode"], r["toNode"]) for r in summary.values()} != unknown.keys()
        or {k for r in summary.values() for k in r["controlKeys"]} != {k for _, k in controls.values()}
        or any([p["minute"] for p in r["probes"]] != TIMES for r in summary.values())
    ):
        raise ValueError("未覆盖四条步行边的全部进出方向和时段")
    return list(summary.values()), files


def cutoff_for(incoming, outgoing, seconds):
    """Independent exact two-leg check on the reviewed adjacent station pairs."""
    if type(seconds) is not int or seconds <= 0:
        raise ValueError("步行假设必须为正秒数")
    for start, end, eid in sorted(incoming, reverse=True):
        options = [
            (finish, board, next_id)
            for board, finish, next_id in outgoing
            if board * 60 >= end * 60 + seconds
        ]
        if options:
            return start, eid, min(options)[2]
    raise ValueError("该假设下未找到可衔接末班")


def _legs(table, day, avoid):
    blocked = {(r["node"], r["firstEventId"]) for r in table["boardingDisputes"]}
    blocked.update((r["node"], i) for r in table["boardingGaps"] for i in r["firstEventIds"])
    trips = defaultdict(list)
    for p in table["patterns"]:
        if day not in p["weekdays"] or p["lineId"] not in ("FS", "YF", "YZ", "YZ-T1"):
            continue
        for i, (a, b) in enumerate(zip(p["nodes"], p["nodes"][1:])):
            if i >= p["boardLimit"] or i in p["passing"] or i + 1 in p["passing"]:
                continue
            trips[a, b, p["direction"]].extend(
                (r[i + 2], r[i + 3], r[0]) for r in p["runs"] if not avoid or (a, r[0]) not in blocked
            )
    return trips


def replay_sensitivity(assets, work, table, approaches):
    queries = []
    expected = []
    for day in DATES:
        for avoid in (False, True):
            trips = _legs(table, day, avoid)
            for q in approaches:
                latest = None
                for minutes in WALKS:
                    a, b = q["fromNode"], q["toNode"]
                    t, e, f = cutoff_for(
                        trips[q["originNode"], a, q["fromDirection"]],
                        trips[b, q["targetNode"], q["toDirection"]],
                        minutes * 60,
                    )
                    if latest is not None and t > latest:
                        raise ValueError("增加步行假设不应推迟可达末班")
                    latest = t
                    expected.append((q, t, e, f, minutes, day, avoid))
                    for tick in (t, t + 1):
                        queries.append(
                            {
                                "from": q["origin"],
                                "to": q["destination"],
                                "day": day,
                                "minute": tick,
                                "unknown": minutes * 60,
                                "avoidDisputed": avoid,
                                "limit": 1,
                            }
                        )
    work.mkdir(exist_ok=True, parents=True)
    actual = _run_engine(assets, work, queries, [], "walk-cutoffs")["cases"]
    rows_ = []
    for (q, t, e, f, minutes, day, avoid), first, next_ in zip(
        expected, actual[::2], actual[1::2], strict=True
    ):
        if (
            not first["reachable"]
            or next_["reachable"]
            or first["minute"] != t
            or next_["minute"] != t + 1
            or first["day"] != day
            or first["unknown"] != 60 * minutes
            or first["avoidDisputed"] != avoid
        ):
            raise ValueError(f"换乘边界不符 {q['origin']} {q['destination']} {day} {minutes} {t}")
        ride, walk, last = first["options"][0]["steps"]
        if (
            ride["firstEvent"] != e
            or last["firstEvent"] != f
            or ride["start"] != t * 60
            or walk["walkBasis"] != "unknown"
            or walk["nodes"] != [q["fromNode"], q["toNode"]]
            or walk["end"] - walk["start"] != minutes * 60
            or walk["end"] > last["start"]
        ):
            raise ValueError("实际经过的换乘与方向假设不符")
        rows_.append(
            {
                "from": q["origin"],
                "to": q["destination"],
                "day": day,
                "avoidDisputed": avoid,
                "fromNode": q["fromNode"],
                "toNode": q["toNode"],
                "firstEventId": e,
                "nextEventId": f,
                "assumptionMinutes": minutes,
                "seconds": None,
                "cutoff": t,
                "reached": True,
                "reachedAfter": False,
                "waitAfterWalkSeconds": last["start"] - walk["end"],
                "warning": bool(first["options"][0]["boardingWarnings"]),
            }
        )
    return rows_


def run(assets, work):
    if digest(assets / ASSET) != PIN:
        raise ValueError("发车补充表不符")
    table = network_view(assets)
    records, files = inspect_transfers(work, table)
    checks = replay_sensitivity(assets, work / "sensitivity", table, records)
    for name, items in (("evidence", records), ("receipts", files), ("sensitivity", checks)):
        (REPORTS / f"walking_{name}.jsonl").write_bytes(_jsonl(items))
    return len(records), len(files), len(checks) * 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    opts = parser.parse_args()
    print(run(opts.assets, opts.work))
