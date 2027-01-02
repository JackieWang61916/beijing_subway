"""Differential checks for the optional transfer profile, never changing the base timetable."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .line10_loop import DATE, RAW
from .p0_all_pairs import DATES, load_schedules, verify_day
from .p0_matrix_report import build_lookup
from .platform_evidence import ASSET as PLATFORM, REPORTS as PLATFORM_REPORTS, WORK as PLATFORM_WORK, reference_walks
from .p0_refresh import digest, encode, rows
from .p0_report import _format, _run_engine
from .transfer_profile import ASSET, REPORTS, PIN, expand_walks, validate_reference
from .departure_review import ASSET as DEPARTURES, REPORTS as CURRENT_REPORTS, WORK as CURRENT_WORK
from .minute_review import ASSET as MINUTES, REPORTS as MINUTE_REPORTS, WORK as MINUTE_WORK, REVIEW_DATE


def cutoff_delta(names, before, after):
    changes = []
    for a, x, y in zip(names, before, after, strict=True):
        for b, t, u in zip(names, x, y, strict=True):
            if a == b and t is None and u is None:
                continue
            if a == b or t is None or u is None or u < t:
                raise ValueError(f"仅增加通道或缩短估值不应减少可达性 {a} → {b} {t} {u}")
            if u > t:
                changes.append((a, b, t, u))
    return changes


def _inputs(assets):
    table, pins = load_schedules(assets)
    base = json.loads((assets / "network_timetable.json").read_bytes())
    profile = json.loads((assets / ASSET).read_bytes())
    validate_reference(base, profile)
    if digest(assets / ASSET) != PIN:
        raise ValueError("换乘估值文件变更")
    return table, pins, profile


def certify(assets, work, standard, *, directional_trial=False, report_dir=None):
    reports = CURRENT_REPORTS if (assets / DEPARTURES).is_file() else REPORTS
    if (assets / MINUTES).is_file():
        reports = MINUTE_REPORTS
    if (assets / PLATFORM).is_file():
        reports = PLATFORM_REPORTS
    elif directional_trial:
        raise ValueError("方向对照需使用已核验的站位资料")
    if report_dir is not None:
        reports = report_dir
    reports.mkdir(parents=True, exist_ok=True)
    table, pins, profile = _inputs(assets)
    trial = json.loads((assets / PLATFORM).read_bytes()) if directional_trial else None
    filename = "directional_cutoff_changes.csv" if directional_trial else "transfer_cutoff_changes.csv"
    report_name = "directional_cutoffs.json" if directional_trial else "estimated_cutoffs.json"
    work.mkdir(exist_ok=True, parents=True)
    groups = _run_engine(assets, work, [], [], "groups")["groups"]
    names = [g["name"] for g in groups]
    base = json.loads((standard / "all_station_cutoffs.json").read_bytes())
    if base["sourceSha256"] != pins:
        raise ValueError("全网末班对照包版本错误")
    reference = build_lookup(standard / "latest_departures.csv", base)
    if names != reference["stations"]:
        raise ValueError("对照包的站组不符")
    records = []
    summary = []
    for index, day in enumerate(DATES):
        walks = reference_walks(table, trial) if directional_trial else expand_walks(table, profile, day)
        active = {**table, "walks": walks}
        matrix, cert = verify_day(assets, work, "standard", day, groups, active, None,
                                  estimates=not directional_trial,directional_trial=directional_trial)
        prior = [
            [
                None if i == j else reference["profiles"][reference["index"][i * len(names) + j]][index]
                for j in range(len(names))
            ]
            for i in range(len(names))
        ]
        delta = cutoff_delta(names, prior, matrix)
        records.extend((day, *row) for row in delta)
        summary.append(
            dict(
                day=day,
                earlier=0,
                later=len(delta),
                same=cert["originDestinationPairs"] - len(delta),
                maxDelay=max((y - x for _, _, x, y in delta), default=0),
                checks=cert["checks"],
                forwardSearches=cert["forwardSearches"],
                matrixSha256=cert["matrixSha256"],
            )
        )
    if any(digest(assets / k) != v for k, v in {**pins, ASSET: PIN}.items()):
        raise ValueError("试算版本已变化")
    with (work / filename).open("w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["日期组", "起点", "终点", "默认最晚站台时间", "方向试算最晚站台时间" if directional_trial else "分时估算最晚站台时间", "差值（分）"])
        wr.writerows([DATES[day], a, b, _format(t), _format(u), u - t] for day, a, b, t, u in records)
    totals = dict(
        asOf=REVIEW_DATE if MINUTES in pins else DATE,
        defaultEnabled=False,
        measured=False,
        sourceSha256=pins,
        transferReferenceSha256=PIN,
        comparisons=len(groups) * (len(groups) - 1) * len(DATES),
        checks=sum(r["checks"] for r in summary),
        mismatches=0,
        changedDatePairs=len(records),
        changedOD=len({(r[1], r[2]) for r in records}),
        rows=summary,
        csvSha256=digest(work / filename),
        productionPromotionAllowed=False,
    )
    if directional_trial:
        totals.update(scenario="directional_trial",fromNode=trial["walkTrial"]["fromNode"],
                      toNode=trial["walkTrial"]["toNode"],platformEvidenceSha256=pins[PLATFORM])
    (reports / report_name).write_text(
        json.dumps(totals, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    return totals


def _scenarios(graph, table, profile):
    from .line10_loop import CHECKS

    plan = [
        {k: r[k] for k in ("from", "to", "day", "minute")} for r in rows(CHECKS / "route_comparison.jsonl")
    ]
    label = {n["id"]: n["name"] for n in graph["nodes"]}
    pairs = set()
    for entry in profile["entries"]:
        left, right = entry["fromNode"], entry["toNode"]
        incoming, outgoing = set(), set()
        for p in table["patterns"]:
            stops = [n for i, n in enumerate(p["nodes"]) if i not in p["passing"]]
            for k, n in enumerate(stops):
                if n == left and k:
                    incoming.add(label[stops[k - 1]])
                if n == right and k + 1 < len(stops):
                    outgoing.add(label[stops[k + 1]])
        for a in incoming:
            for b in outgoing:
                if a != b:
                    pairs.add((a, b))
    for a, b in sorted(pairs):
        for day, m in [(1, 700), (6, 465)]:
            plan.append({"from": a, "to": b, "day": day, "minute": m})
    for a, b, m in [
        ("阎村东", "国家图书馆", 465),
        ("大兴机场", "3号航站楼", 947),
        ("天安门西", "阜成门", 700),
        ("十里河", "分钟寺", 370),
        ("三元桥", "巴沟", 1394),
        ("长春桥", "宋家庄", 1135),
        ("三元桥", "成寿寺", 1187),
        ("阎村东", "紫草坞", 1350),
        ("首经贸", "丰台站", 1425),
        ("沙河", "九龙山", 465),
        ("良乡大学城", "大红门", 700),
        ("俸伯", "天宫院", 470),
    ]:
        for day in DATES:
            plan.append({"from": a, "to": b, "day": day, "minute": m})
            plan.append(
                {
                    "from": a,
                    "to": b,
                    "day": day,
                    "minute": m,
                    "avoidDisputed": True,
                    "buffer": 120,
                    "unknown": 900,
                }
            )
    return plan


def _metrics(option):
    walks = [s for s in option["steps"] if s["walkBasis"]]
    return dict(
        end=option["steps"][-1]["end"],
        changes=option["transfers"],
        walk=option["walk"],
        wait=sum(s["wait"] for s in option["steps"]),
        ride=sum(s["end"] - s["start"] for s in option["steps"] if not s["walkBasis"]),
        buffer=sum(s["buffer"] for s in option["steps"]),
        overrides=[
            s["sourceRow"]
            for s in walks
            if s["walkBasis"] in ("time_limited_estimate", "updated_reverse_estimate", "updated_estimate")
        ],
    )


def compare(assets, work):
    from .pareto_reference import RoundReference

    table, pins, profile = _inputs(assets)
    plan = _scenarios(json.loads((assets / "beijing_route_candidate.json").read_bytes()), table, profile)
    reports = REPORTS
    if DEPARTURES in pins:
        reports = CURRENT_REPORTS
        for a, b, minute in [
            ("西直门", "大钟寺", 334),
            ("西直门", "大钟寺", 341),
            ("西直门", "霍营", 1414),
            ("西直门", "上地", 1434),
            ("西直门", "东直门", 1362),
            ("西直门", "回龙观", 519),
            ("新街口", "朱辛庄", 1406),
            ("北新桥", "2号航站楼", 416),
            ("3号航站楼", "2号航站楼", 454),
            ("3号航站楼", "北新桥", 454),
            ("2号航站楼", "三元桥", 464),
            ("2号航站楼", "东直门", 1025),
            ("三元桥", "东直门", 482),
            ("三元桥", "北新桥", 1043),
        ]:
            for day in DATES:
                for strict in (False, True):
                    plan.append({"from": a, "to": b, "day": day, "minute": minute, "avoidDisputed": strict})
    if MINUTES in pins:
        reports = MINUTE_REPORTS
        names = {r["id"]: r["name"] for r in json.loads((assets / "beijing_route_candidate.json").read_bytes())["nodes"]}
        reference = json.loads((assets / MINUTES).read_bytes())
        for station in reference["stations"]:
            for row in station["decisions"]:
                for day in sorted(set(station["weekdays"]) & DATES.keys()):
                    for t in sorted({row["previous"], row["posted"], row["posted"] + 1}):
                        plan.append({"from": station["station"], "to": names[row["nextNode"]], "minute": t, "day": day})
        for a, b, m in [
            ("丰台东大街", "阎村东", 1068), ("白堆子", "阎村东", 1071), ("丰台科技园", "阎村东", 1108),
            ("昌平西山口", "蓟门桥", 1371), ("昌平西山口", "朱辛庄", 1416),
            ("苏庄", "紫草坞", 1325), ("紫草坞", "苏庄", 1300),
            ("荣京东街", "亦创会展中心", 1200), ("亦庄同仁", "同济南路", 1200),
        ]:
            for day in DATES:
                plan.append({"from": a, "to": b, "minute": m, "day": day})
    if PLATFORM in pins:
        reports = PLATFORM_REPORTS
        evidence=json.loads((assets / PLATFORM).read_bytes())
        for scope in evidence["scopes"]:
            for e in scope["events"]:
                for day in (6,7):
                    for strict in (False,True):
                        plan.append({"from":scope["station"],"to":names[scope["rightNode"]],
                                     "day":day,"minute":e["candidate"],"avoidDisputed":strict})
        for day in DATES:
            for strict in (False,True):
                for t in (305,306,307,308):
                    plan.append({"from":"望京西","to":"关庄","day":day,"minute":t,"avoidDisputed":strict})
    reports.mkdir(parents=True, exist_ok=True)
    probes = [{**q, "frontier": True, "estimates": e} for q in plan for e in (False, True)]
    print(f"Pareto verification for {len(probes)} queries", flush=True)
    work.mkdir(parents=True, exist_ok=True)
    result = _run_engine(assets, work, probes, [], "round-checks")
    groups = {g["name"]: g["ids"] for g in result["groups"]}
    records = [{**q, "baseline": None, "estimated": None} for q in plan]
    covered = set()
    total = 0
    maximum = 0
    improvements = []
    for day in DATES:
        by_mode = {False: table, True: {**table, "walks": expand_walks(table, profile, day)}}
        for mode, schedules in by_mode.items():
            for strict in (False, True):
                oracle = RoundReference(schedules, day, strict=strict)
                for i, r in enumerate(result["cases"]):
                    if r["day"] != day or r["estimates"] != mode or r.get("avoidDisputed", False) != strict:
                        continue
                    expected = oracle.frontier(
                        groups[r["from"]],
                        groups[r["to"]],
                        r["minute"],
                        margin=r.get("buffer", 0),
                        unknown=r.get("unknown", 300),
                    )
                    seen = []
                    for p in r["options"]:
                        v = _metrics(p)
                        if (
                            v["end"] - r["minute"] * 60 != v["walk"] + v["wait"] + v["ride"] + v["buffer"]
                            or (strict and p["boardingWarnings"])
                            or (not mode and v["overrides"])
                            or any(s["wait"] < 0 or s["end"] <= s["start"] for s in p["steps"])
                        ):
                            raise ValueError(f"行程分项耗时或争议过滤错误 {i}")
                        seen.append((v["end"], v["changes"], v["walk"]))
                        covered.update(
                            tuple(s["nodes"])
                            for s in p["steps"]
                            if s["walkBasis"]
                            in ("time_limited_estimate", "updated_reverse_estimate", "updated_estimate")
                        )
                    if seen != expected:
                        raise ValueError(f"帕累托前沿不符 {i} {probes[i]} {seen} != {expected}")
                    record = records[i // 2]
                    if any(r[k] != v for k, v in plan[i // 2].items()):
                        raise ValueError("查询顺序不符")
                    field = "estimated" if mode else "baseline"
                    record[field] = _metrics(r["options"][0]) if seen else None
                    record[field + "Frontier"] = seen
                    maximum = max(maximum, len(seen))
                    total += 1
                del oracle
            print(day, mode, total, flush=True)
    for record in records:
        a, b = record["baseline"], record["estimated"]
        if a:
            if not b or b["end"] > a["end"]:
                raise ValueError("引入可选捷径不应恶化最快到达时间")
            if b["end"] < a["end"]:
                improvements.append(a["end"] - b["end"])
    required = {(e["fromNode"], e["toNode"]) for e in profile["entries"]}
    if covered != required or total != len(probes):
        raise ValueError(f"分时估值方向未覆盖 {required-covered}")
    summary = dict(
        asOf=REVIEW_DATE if MINUTES in pins else DATE,
        profilesCompared=total,
        differences=0,
        maximumFrontierSize=maximum,
        requestPairs=len(plan),
        directedWalkEstimatesCovered=len(covered),
        estimatedEarlier=len(improvements),
        maximumEarlierSeconds=max(improvements, default=0),
        estimatedNewlyReachable=sum(q["baseline"] is None and q["estimated"] is not None for q in records),
        defaultEnabled=False,
        measured=False,
        productionPromotionAllowed=False,
        sourceSha256=pins,
        transferReferenceSha256=PIN,
    )
    (reports / "profile_checks.jsonl").write_bytes(b"".join(map(encode, records)))
    (reports / "route_quality.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--before", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--mode", choices=["profiles", "cutoffs", "directional", "all"], default="all")
    opts = parser.parse_args()
    root = CURRENT_WORK if (opts.assets / DEPARTURES).is_file() else RAW
    if (opts.assets / MINUTES).is_file():
        root = MINUTE_WORK
    if (opts.assets / PLATFORM).is_file():
        root = PLATFORM_WORK
    opts.work = opts.work or root / "optional-checks"
    opts.before = opts.before or root / "all-pairs"
    if opts.mode in ("cutoffs","all"):
        print(certify(opts.assets, opts.work, opts.before))
    if opts.mode=="directional" or (opts.mode=="all" and (opts.assets/PLATFORM).exists()):
        print(certify(opts.assets, root / "directional-checks", opts.before, directional_trial=True))
    if opts.mode in ("profiles","all"):
        print(compare(opts.assets, opts.work))
