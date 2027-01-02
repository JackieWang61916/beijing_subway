"""Cross-check the actual Dart engine, published bounds and planner observations offline."""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .last_train_reference import reverse_reachability
from .line9_weekend import ASSET
from .line10_loop import ASSET as LOOP_ASSET, DATE as LOOP_DATE
from .departure_review import ASSET as DEPARTURE_ASSET
from .minute_review import ASSET as MINUTE_ASSET, REVIEW_DATE
from .platform_evidence import ASSET as PLATFORM, reviewed_view
from .official_crosscheck import (
    DAYS,
    LINES,
    compare_boundaries,
    operator_plan,
    legacy_defaults,
    published_boundaries,
    service_clock,
)
from .p0_refresh import ARCHIVE, DATE, PUBLIC, digest, encode, planner_transfers, rows, verified_sources

EVENINGS = (1320, 1350, 1380, 1410, 1440, 1470, 1560)
PERIODS = (465, 720, 1080, 1320, 1425)
SCENARIOS = (
    (60, 0, False),
    (180, 0, False),
    (480, 0, False),
    (900, 0, False),
    (300, 120, False),
    (300, 0, True),
)


def compare_query(case, response):
    options = case["options"]
    if response["result"] != "success":
        raise ValueError("未取得官方方案")
    selected = next(f for f in response["fangan"] if "1" in f["t"].split(","))
    plan = operator_plan(selected)
    if selected["p"][0][0][1] != case["from"] or selected["p"][-1][-1][1] != case["to"]:
        raise ValueError("官方查询端点与本地不符")
    if response.get("reach") not in (None, "", "null"):
        raise ValueError("官方末班口径已变化，需单独复核")
    local = options[0] if options else None
    lines = [s["line"] for s in local["steps"] if s["walkBasis"] is None] if local else None
    # The operator can display a duration excluding some transfers (e.g. T1).
    # Reject totals that cannot agree under whole-minute rounding/truncation.
    coherent = abs(plan["cumulativeSeconds"] - 60 * plan["plannerMinutes"]) < 60
    legs = [(LINES[p[0][0]][0], p[0][1], p[-1][1]) for p in selected["p"]]
    local_legs = (
        [(s["line"], s.get("from"), s.get("to")) for s in local["steps"] if s["walkBasis"] is None]
        if local
        else None
    )
    same = legs == local_legs if local else None
    wait = sum(s.get("wait", 0) for s in local["steps"]) if local else None
    ride_gap, walk_gap = None, None
    if same and coherent:
        ride = sum(s["end"] - s["start"] for s in local["steps"] if s["walkBasis"] is None)
        if ride + local["walk"] + wait + sum(s["buffer"] for s in local["steps"]) != local["elapsed"]:
            raise ValueError("乘车、步行、候车和预留与总耗时不符")
        ride_gap = ride - plan["rideSeconds"]
        walk_gap = local["walk"] - sum(t["plannerGapSec"] for t in plan["transfers"])
    return {
        "from": case["from"],
        "to": case["to"],
        "day": case["day"],
        "minute": case["minute"],
        "officialReachable": None,
        "plannerMinutes": plan["plannerMinutes"],
        "plannerCumulativeSec": plan["cumulativeSeconds"],
        "plannerTotalsConsistent": coherent,
        "durationComparable": bool(local) and coherent,
        "plannerLines": plan["lines"],
        "candidateReachable": bool(local),
        "candidateLines": lines,
        "candidateElapsedSec": local["elapsed"] if local else None,
        "candidateFirstEventIds": (
            [s.get("firstEvent") for s in local["steps"] if s["walkBasis"] is None] if local else []
        ),
        "candidateWalkRows": (
            [s.get("sourceRow") for s in local["steps"] if s["walkBasis"] is not None] if local else []
        ),
        "hasBoardingWarning": bool(local and local.get("boardingWarnings")),
        "sameLegs": same,
        "waitSec": wait,
        "rideGapSec": ride_gap,
        "walkVsPlannerGapSec": walk_gap,
        "lineSequenceMatch": lines == plan["lines"] if local else None,
        "elapsedDifferenceSec": (
            local["elapsed"] - plan["plannerMinutes"] * 60 if local and coherent else None
        ),
    }


def _check_detail(directory, official):
    """Two official views of one publication, not two independent schedules."""
    bounds = published_boundaries(official)
    checked, missing = 0, []
    for line in json.loads((directory / "lineStations").read_bytes())["data"]:
        for station in line["stations"]:
            path = directory / "detail" / str(station["accLocation"])
            response = json.loads(path.read_bytes())["data"]
            rows = [r for r in response["lines"] or [] if r["lineName"] == line["lineCnName"]]
            if not rows:
                missing.append((line["lineCnName"], station["stationName"]))
            for r in rows:
                first = service_clock(r["firstTime"])
                last = service_clock(r["lastTime"])
                if first is None and last is None:
                    continue
                code = LINES[r["lineCode"]]
                key = code[0], station["stationName"], code[r["direction"]]
                b = bounds[key]
                full = not r["isHalf"] and last == b["officialFullLast"]
                short = r["isHalf"] and (last is None or (r["destStationName"], last) in b["short"])
                if not (full or short) or (first is not None and first != b["officialFirst"]):
                    raise ValueError(f"官网站点页与汇总页不符 {key}")
                checked += 1
    return dict(detailRowsMatched=checked, detailMissing=missing)


def _query_set(receipts):
    queries = {}
    for key, item in receipts.items():
        if not key.startswith("od/"):
            continue
        index = int(key.split("/")[1].split("-")[0])
        params = parse_qs(urlsplit(item["url"]).query)
        pair = params["start"][0], params["end"][0]
        minute = service_clock(params["time"][0])
        if params["mintype"] != ["1"] or minute not in PERIODS:
            raise ValueError(f"查询类型或时间不符 {key}")
        if (pair, minute) in queries:
            raise ValueError("重复路线查询")
        queries[pair, minute] = (index, key)
    return queries


def _run_engine(assets, work, requests, sweep, stem, *, certify=()):
    dart = shutil.which("dart")
    if not dart:
        raise RuntimeError("需要 Dart SDK")
    src, dst = work / (stem + "-requests.json"), work / (stem + ".json")
    src.write_bytes(encode(dict(cases=requests, sweep=sweep, certify=certify)))
    subprocess.run(
        [dart, "packages/metro_routing/tool/p0_routes.dart", str(assets), str(src), str(dst)], check=True
    )
    return json.loads(dst.read_bytes())


def _matrix(table, result, pairs):
    groups = [g["ids"] for g in result["groups"]]
    names = [g["name"] for g in result["groups"]]
    if len(names) != len(set(names)):
        raise ValueError("存在同名不同站，请改用稳定站点组 ID")
    intervals, cutoffs = [], []
    for day in DAYS:
        latest = {(names.index(a), names.index(b)): None for a, b in pairs}
        answers = reverse_reachability(table, groups, day, [1140, *EVENINGS], latest=latest)
        for m in EVENINGS:
            (actual,) = [s["rows"] for s in result["sweep"] if s["day"] == day and s["minute"] == m]
            for i, (forward, backward) in enumerate(zip(actual, answers[m], strict=True)):
                if set(forward) != backward:
                    raise ValueError(f"正反向可达性不一致 {names[i]} {day} {m}: {set(forward)^backward}")
            intervals.append(
                dict(
                    day=day,
                    minute=m,
                    comparisons=len(groups) * (len(groups) - 1),
                    reachable=sum(map(len, actual)),
                    mismatches=0,
                )
            )
        for (a, b), minute in latest.items():
            if minute is None or minute == 2879:
                raise ValueError(f"目标路线需扩展试算边界 {names[a]} → {names[b]}")
            cutoffs.append({"from": names[a], "to": names[b], "day": day, "minute": minute})
    return intervals, cutoffs


def check_arrivals(table, groups, samples):
    """Prove candidate earliest-arrival bounds with a backward scan on the same data."""
    ids = [g["ids"] for g in groups]
    by_name = {g["name"]: i for i, g in enumerate(groups)}
    days = defaultdict(list)
    for row in samples:
        days[row["day"]].append(row)
    for day, queries in days.items():
        limits = []
        assertions = []
        for row in queries:
            end = row["firstEndSeconds"]
            probes = [(end, True), (end - 1, False)] if end is not None else [(72 * 3600, False)]
            for time, expected in probes:
                limits.append((by_name[row["to"]], time))
                assertions.append((row, expected))
        times = sorted({row["minute"] for row in queries})
        result = reverse_reachability(table, ids, day, times, deadlines=limits)
        for i, (row, expected) in enumerate(assertions):
            if (i in result[row["minute"]][by_name[row["from"]]]) != expected:
                raise ValueError(
                    f"最早到达交叉检查失败 {row['from']} → {row['to']} 日组 {day} "
                    f"出发 {row['minute']} 限时 {limits[i][1]} 预期 {expected}"
                )
    return len(samples)


def _sensitivity(table, result, cutoffs):
    """Vary a single assumption at a time. Require monotone latest departures."""
    groups = [g["ids"] for g in result["groups"]]
    names = [g["name"] for g in result["groups"]]
    for day in DAYS:
        base = {
            (names.index(c["from"]), names.index(c["to"])): c["minute"]
            for c in cutoffs
            if c["day"] == day
        }
        for unknown, margin, strict in SCENARIOS:
            latest = dict.fromkeys(base)
            reverse_reachability(
                table,
                groups,
                day,
                [1080],
                latest=latest,
                unknown=unknown,
                margin=margin,
                avoid_disputed=strict,
            )
            for (a, b), minute in latest.items():
                before = base[a, b]
                if minute is None or (minute < before if unknown < 300 else minute > before):
                    raise ValueError(
                        f"末班假设与可达性矛盾 {names[a]} → {names[b]} {day} {unknown} {margin} {strict}"
                    )
                yield {
                    "from": names[a],
                    "to": names[b],
                    "day": day,
                    "minute": minute,
                    "baselineMinute": before,
                    "unknown": unknown,
                    "buffer": margin,
                    "avoidDisputed": strict,
                }


def _transfer_review(graph, table, hits, defaults):
    codes = {v[0]: k for k, v in LINES.items()}
    station = {n["id"]: (codes[n["lineId"]], n["name"]) for n in graph["nodes"]}
    for w in table["walks"]:
        x, y = w["fromNode"], w["toNode"]
        evidence = hits.get((station[x], station[y]), [])
        gaps = sorted({e["plannerGapSec"] for e in evidence})
        old = defaults.get((x, y))
        yield dict(
            fromNode=x,
            toNode=y,
            station=station[x][1],
            destination=station[y][1],
            walkEstimateSec=w["seconds"],
            status=w["status"],
            topology=w["topologyStatus"],
            legacyComparison=(
                None if old is None or not gaps else ("match" if old in gaps else "differs")
            ),
            sourceRowIds=w["sourceRowIds"],
            conditional=len(w.get("directionEstimates", [])),
            windows=w.get("entryWindows", []),
            observedGapsSec=gaps,
            observations=[e["sourceKey"] for e in evidence],
            measuredWalkSec=None,
        )


def _format(minute):
    if minute is None:
        return "—"
    return ("次日 " if minute >= 1440 else "") + f"{minute//60%24:02}:{minute%60:02}"


def _write_matrix(matrix, out):
    lines = [
        "# 末班车可达性回归",
        "",
        f"{LOOP_DATE if 'loopReferenceSha256' in matrix else DATE} · 到达起点站台，额外预留 0 秒，缺少步行资料时按 5 分钟假设。",
        "下表是候选数据下的最晚可接续分钟。各项均另测下一分钟不可达。实际末班以运营方为准。",
        "跨日按发生该班车的服务日处理。运营方查询器未给出可达标志，以下时间不能作为官方末班保证。",
        "",
        "| 起点 | 终点 | 周一至周四 | 周五 | 周六 | 周日 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    pairs = defaultdict(dict)
    for row in matrix["cutoffs"]:
        pairs[row["from"], row["to"]][row["day"]] = _format(row["minute"])
    for (a, b), dates in pairs.items():
        lines.append(f"| {a} | {b} | " + " | ".join(dates[day] for day in DAYS) + " |")
    lines += [
        "",
        "## 哪些末班结论依赖换乘假设",
        "",
        "以下逐项改变一个条件，其余参数沿用上表。步行假设只影响四条无时间依据的有向边。",
        "排除争议班次仅禁止在争议站上车，后续站仍按各自站表处理。",
        "",
        "| 变化 | 复算条数 | 最晚出发变化条数 | 最多需提前 | 最多可推迟 |",
        "|---|---:|---:|---:|---:|",
    ]
    for unknown, margin, strict in SCENARIOS:
        rows = [
            r
            for r in matrix["sensitivity"]
            if (r["unknown"], r["buffer"], r["avoidDisputed"]) == (unknown, margin, strict)
        ]
        changes = [r["minute"] - r["baselineMinute"] for r in rows if r["minute"] != r["baselineMinute"]]
        label = (
            "排除争议站上车"
            if strict
            else "每次换乘预留 2 分钟" if margin else f"未知步行按 {unknown//60} 分钟"
        )
        lines.append(
            f"| {label} | {len(rows)} | {len(changes)} | {-min([0, *changes])} 分钟 | {max([0, *changes])} 分钟 |"
        )
    lines.append("")
    for r in matrix["sensitivity"]:
        if r["avoidDisputed"] and r["minute"] != r["baselineMinute"]:
            label = {1: "周一至周四", 5: "周五", 6: "周六", 7: "周日"}[r["day"]]
            lines.append(
                f"- {label} {r['from']} → {r['to']} "
                f"依赖有争议的上车时刻。排除后由 {_format(r['baselineMinute'])} 提前到 {_format(r['minute'])}。"
            )
    lines += [
        "",
        "## 七个晚间和跨日时点的全网复算",
        "",
        "同一份候选表分别用 Dart 正向寻路和 Python 反向事件扫描求解，按起点逐一比较终点集合。",
        "",
        "| 日期组 | 站台时间 | 有向站对 | 可达 | 不一致 |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in matrix["intervals"]:
        lines.append(
            f"| {r['day']} | {_format(r['minute'])} | {r['comparisons']} | {r['reachable']} | {r['mismatches']} |"
        )
    out.write_text("\n".join(lines) + "\n", encoding="utf8", newline="\n")


def _write_rows(file, data):
    file.write_bytes(b"".join(map(encode, data)))


def run(directory, assets, work, out):
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    receipts = verified_sources(directory)
    for r in rows(PUBLIC / "additional_queries.jsonl"):
        if (
            not r["key"].startswith("od/")
            or r["key"] in receipts
            or not (directory / r["key"]).resolve().is_relative_to(directory.resolve())
            or digest(directory / r["key"]) != r["sha256"]
        ):
            raise ValueError(f"附加路线原文指纹错误 {r['key']}")
        receipts[r["key"]] = r
    graph = json.loads((assets / "beijing_route_candidate.json").read_bytes())
    table = reviewed_view(assets)
    platform_sha=digest(assets/PLATFORM) if (assets/PLATFORM).is_file() else None
    minute_sha = digest(assets / MINUTE_ASSET) if (assets / MINUTE_ASSET).is_file() else None
    departure_sha = digest(assets/DEPARTURE_ASSET) if (assets/DEPARTURE_ASSET).is_file() else None
    loop_sha = digest(assets / LOOP_ASSET) if (assets / LOOP_ASSET).is_file() else None
    reference_sha = digest(assets / ASSET) if (assets / ASSET).is_file() else None
    official = json.loads((directory / "getTimeinfos").read_bytes())["data"]
    checks = list(compare_boundaries(graph, table, official))
    checks_detail = _check_detail(directory, official)
    _write_rows(work / "full_bounds.jsonl", checks)
    _write_rows(
        out / "boundary_exceptions.jsonl",
        [r for r in checks if r["status"] not in ("match", "terminal_only")],
    )
    historical = legacy_defaults((directory / "webmap-interchange").read_bytes(), graph)
    transfers = list(_transfer_review(graph, table, planner_transfers(directory, receipts), historical))
    _write_rows(out / "transfers.jsonl", transfers)

    queries = _query_set(receipts)
    pairs = sorted({pair for pair, _ in queries}, key=lambda pair: queries[pair, PERIODS[0]][0])
    scheduled = [
        {"from": a, "to": b, "day": day, "minute": m, "sourceKey": queries[(a, b), m][1]}
        for a, b in pairs
        for m in PERIODS
        for day in DAYS
    ]
    legacy = [
        {"from": a, "to": b, "day": day, "minute": minute}
        for a, b in (pairs[0], pairs[2], pairs[3], pairs[4])
        for day in DAYS
        for minute in EVENINGS[:4]
    ]
    result = _run_engine(assets, work, scheduled + legacy, EVENINGS, "app")
    checked_arrivals = check_arrivals(table, result["groups"], result["cases"][: len(scheduled)])
    intervals, cutoffs = _matrix(table, result, pairs)
    sensitivity = list(_sensitivity(table, result, cutoffs))
    probes = [{**c, "minute": c["minute"] + delta} for c in cutoffs + sensitivity for delta in (0, 1)]
    replies = _run_engine(assets, work, probes, [], "boundary")["cases"]
    for i, (probe, reply) in enumerate(zip(probes, replies, strict=True)):
        if reply["reachable"] != (i % 2 == 0):
            raise ValueError(f"末班边界不符 {probe}")
        if probe.get("avoidDisputed") and any(o["boardingWarnings"] for o in reply["options"]):
            raise ValueError(f"保守试算误用争议班次 {probe}")
    comparisons = []
    for case in result["cases"][: len(scheduled)]:
        key = case["sourceKey"]
        row = compare_query(case, json.loads((directory / key).read_bytes()))
        row["sourceKey"] = key
        comparisons.append(row)
    _write_rows(out / "route_comparison.jsonl", comparisons)
    cases = [{k: v for k, v in r.items() if k != "options"} for r in result["cases"][len(scheduled) :]]
    matrix = dict(
        schema="metromind.last_train_matrix.v2",
        generatedFrom=table["schema"],
        timetableSha256=digest(assets / "network_timetable.json"),
        cases=cases,
        cutoffs=cutoffs,
        intervals=intervals,
        sensitivity=sensitivity,
    )
    if reference_sha:
        matrix["stationReferenceSha256"] = reference_sha
    if loop_sha:
        matrix["loopReferenceSha256"] = loop_sha
    if platform_sha:
        matrix["platformEvidenceSha256"]=platform_sha
    if minute_sha:
        matrix["minuteReferenceSha256"] = minute_sha
    if departure_sha:
        matrix["departureReferenceSha256"] = departure_sha
    (out / "last_train_reachability_matrix.json").write_text(
        json.dumps(matrix, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    _write_matrix(matrix, out / "last_train_reachability_matrix.md")
    stats = {}
    # Different day groups reuse the same operator response. Count only
    # original requests when checking whether the comparison varies by time.
    invariant = sum(
        len(
            {
                encode(json.loads((directory / queries[pair, minute][1]).read_bytes())["fangan"])
                for minute in PERIODS
            }
        )
        == 1
        for pair in pairs
    )
    for m in PERIODS:
        part = [r for r in comparisons if r["minute"] == m and r["candidateReachable"]]
        deltas = [r["elapsedDifferenceSec"] for r in part if r["durationComparable"]]
        same_legs = [r for r in part if r["rideGapSec"] is not None]
        with_walk = [r for r in same_legs if r["candidateWalkRows"]]

        def median_abs(key):
            return statistics.median(abs(r[key]) for r in same_legs) if same_legs else None

        stats[_format(m)] = dict(
            localOptions=len(part),
            linesMatched=sum(r["lineSequenceMatch"] for r in part),
            comparable=len(deltas),
            sameLegsComparable=len(same_legs),
            sameLegsMedianWaitingSec=median_abs("waitSec"),
            sameLegsMedianAbsoluteRideDeltaSec=median_abs("rideGapSec"),
            sameLegsWithWalk=len(with_walk),
            sameLegsMedianAbsoluteWalkVsPlannerGapSec=(
                statistics.median(abs(r["walkVsPlannerGapSec"]) for r in with_walk)
                if with_walk
                else None
            ),
            medianSignedDeltaSec=statistics.median(deltas) if deltas else None,
            medianAbsoluteDeltaSec=statistics.median(map(abs, deltas)) if deltas else None,
        )
    summary = dict(
        checkedOn=REVIEW_DATE if minute_sha else LOOP_DATE if loop_sha else DATE,
        boundaryStatus=Counter(r["status"] for r in checks),
        earliestArrivalChecks=checked_arrivals,
        operatorLineCount=len({line for r in comparisons for line in r["plannerLines"]}),
        localLineCount=len({line for r in comparisons for line in r["candidateLines"] or []}),
        transferPairs=len(transfers),
        plannerTransferPairs=sum(bool(r["observations"]) for r in transfers),
        legacyTransferPairs=len(historical),
        legacyGapMatches=sum(r["legacyComparison"] == "match" for r in transfers),
        throughLinks=len(table["throughServices"]),
        withheldThroughLinks=len(table["withheldThroughServices"]),
        operatorRequests=len(queries),
        operatorPairsWithInvariantPlans=invariant,
        officialReachKnown=sum(r["officialReachable"] is not None for r in comparisons),
        inconsistentOperatorRequests=len(
            {r["sourceKey"] for r in comparisons if not r["plannerTotalsConsistent"]}
        ),
        timedComparisons=stats,
        directedChecks=sum(r["comparisons"] for r in intervals),
        cutoffsChecked=len(cutoffs),
        stationGroups=len(result["groups"]),
        sensitivityChecks=len(sensitivity),
        sensitivityChanged=sum(c["minute"] != c["baselineMinute"] for c in sensitivity),
        **checks_detail,
    )
    if platform_sha:
        if digest(assets/PLATFORM)!=platform_sha:
            raise ValueError("核验期间发车风险与换乘证据发生变化")
        summary["platformEvidenceSha256"]=platform_sha
    if minute_sha:
        if digest(assets / MINUTE_ASSET) != minute_sha:
            raise ValueError("核验期间全网分钟补充表发生变化")
        summary["minuteReferenceSha256"] = minute_sha
    if departure_sha:
        if digest(assets/DEPARTURE_ASSET)!=departure_sha:
            raise ValueError("核验期间发车补充表发生变化")
        summary["departureReferenceSha256"]=departure_sha
    if loop_sha:
        if digest(assets / LOOP_ASSET) != loop_sha:
            raise ValueError("核验期间环线证据发生变化")
        summary["loopReferenceSha256"] = loop_sha
    if reference_sha:
        if digest(assets / ASSET) != reference_sha:
            raise ValueError("核验期间站图参考发生变化")
        summary["stationReferenceSha256"] = reference_sha
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--work", type=Path, default=ARCHIVE / "verification")
    parser.add_argument("--output", type=Path, default=PUBLIC)
    args = parser.parse_args()
    print(run(args.archive, args.assets, args.work, args.output))
