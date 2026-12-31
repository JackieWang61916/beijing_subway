"""End-to-end departure and cutoff certificates for the reviewed station supplement."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .departure_review import ASSET, BASE, DATE, REPORTS, PIN, WORK, network_view
from .line10_impact import compare_profiles
from .official_crosscheck import operator_plan
from .p0_all_pairs import DATES
from .p0_matrix_report import add_estimates, build_lookup, render
from .p0_refresh import PENDING, digest, encode, rows
from .p0_report import _format, _run_engine, check_arrivals

BEFORE = Path("data/releases/beijing-p0-2026-12-29-network")
RELEASE = Path("data/releases/beijing-p0-2026-12-29-13-airport")


def _read(file):
    return json.loads(file.read_bytes())


def _write(folder, name, items):
    (folder / (name + ".jsonl")).write_bytes(b"".join(map(encode, items)))


def official_replay(work, assets, table):
    folder = work / "probes"
    cases = rows(folder / "requests.jsonl")
    sources, records, queries = [], [], []
    adjacent = set()
    agree = set()
    same = 0
    for i, case in enumerate(cases):
        key = case["key"]
        if key != f"routes/{i:03d}.json":
            raise ValueError("查询回执编号不符")
        source = _read(folder / (key + ".meta"))
        path = folder / key
        u = urlsplit(source["url"])
        args = parse_qs(u.query)
        a, b, m = case["origin"], case["destination"], case["minute"]
        if (
            source["key"] != key
            or case["url"] != source["url"]
            or u.netloc != "map.bjsubway.com"
            or u.path != "/searchstartend"
            or args["start"] != [a]
            or args["end"] != [b]
            or args["mintype"] != ["1"]
            or args["time"] != [f"{m//60%24:02d}:{m%60:02d}"]
            or source["sha256"] != digest(path)
            or not source["collectedAt"].startswith("2026-12-")
        ):
            raise ValueError("官网请求内容或指纹不符")
        sources.append(dict(**source, licenseStatus=PENDING))
        reply = _read(path)
        if reply["result"] != "success" or reply.get("reach") is not None:
            raise ValueError("官方可达性标识发生变化，需要重新研判")
        chosen = next(p for p in reply["fangan"] if "1" in p["t"].split(","))
        if chosen["p"][0][0][1] != a or chosen["p"][-1][-1][1] != b:
            raise ValueError("官网返回站点与请求不符")
        op = operator_plan(chosen)
        if case["offset"] != i % 2:
            raise ValueError("配对顺序错误")
        if i % 2:
            if (a, b, m - 1) != previous:
                raise ValueError("相邻分钟未配对")
            same += int(reply["fangan"] == plans)
        else:
            plans = reply["fangan"]
            previous = a, b, m
        direct = None
        if case["lineId"]:
            adjacent.add((a, b))
            direct = op["lines"] == [case["lineId"]] and [s[1] for s in chosen["p"][0]] == [a, b]
            if direct:
                agree.add((a, b))
        records.append(
            dict(
                sourceKey=key,
                origin=a,
                destination=b,
                kind=case["kind"],
                minute=m,
                lineId=case["lineId"],
                direction=case["direction"],
                operatorReach=None,
                officialLines=op["lines"],
                officialSameSegment=direct,
                local=[],
            )
        )
        for day in DATES:
            queries.append({"from": a, "to": b, "minute": m, "day": day, "sourceKey": key, "limit": 1})
    if len(sources) != 196 or len(adjacent) != 39:
        raise ValueError("缺少官方站间回执")
    results = _run_engine(assets, work / "engine", queries, [], "official-current")
    count = check_arrivals(table, results["groups"], results["cases"])
    evidence = {q["sourceKey"]: q for q in rows(REPORTS / "station_evidence.jsonl")}
    status = Counter()
    tested = set()
    for i, response in enumerate(results["cases"]):
        j = i // len(DATES)
        item = cases[j]
        if any(queries[i][k] != response[k] for k in queries[i]):
            raise ValueError("本机试算请求顺序错误")
        best = response["options"][0] if response["options"] else None
        ride = best["steps"][0] if best else None
        shared = item["origin"] == "3号航站楼" and item["destination"] == "2号航站楼"
        direct = bool(
            ride
            and ride["line"] == item["lineId"]
            and len(ride["nodes"]) == 2
            and ride["to"] == item["destination"]
            and (shared or ride["direction"] == item["direction"])
        )
        if item["kind"] != "example":
            (panel,) = (evidence[k] for k in item["charts"] if response["day"] in evidence[k]["weekdays"])
            tested.add(panel["sourceKey"])
            at = panel["officialFirst" if item["kind"] == "first" else "officialLast"]
            if at + item["offset"] != item["minute"]:
                raise ValueError("站图边界与请求不符")
            if item["offset"] == 0:
                if not direct or ride["start"] != at * 60:
                    raise ValueError(f"首末班未在正确站位上车 {item['key']}")
                status[item["kind"]] += 1
            elif item["kind"] == "last":
                if direct:
                    raise ValueError("末班下一分钟仍生成同向直达")
                status["afterLast"] += 1
                status["otherRoute"] += int(best is not None)
        records[j]["local"].append(
            dict(
                day=response["day"],
                reachable=best is not None,
                startSeconds=ride["start"] if ride else None,
                endSeconds=response["firstEndSeconds"],
                sameSegment=direct if item["lineId"] else None,
                firstEventId=ride["firstEvent"] if ride else None,
                warning=bool(best and best["boardingWarnings"]),
            )
        )
    if len(tested) != 78 or any(status[k] != 156 for k in ("first", "last", "afterLast")):
        raise ValueError("日期、方向或边界覆盖不完整")
    _write(REPORTS, "official_checks", records)
    _write(REPORTS, "route_receipts", sources)
    return dict(
        operatorRequests=len(sources),
        operatorReachFlags=0,
        samePlanPairs=same,
        crossChecks=count,
        freshDateGroups=list(DATES),
        verifiedDirectionPanels=len(tested),
        directEdges=len(adjacent),
        sameOperatorEdges=len(agree),
        otherEdges=sorted(adjacent - agree),
        firstDayProbes=status["first"],
        lastDayProbes=status["last"],
        afterLastDayProbes=status["afterLast"],
        otherRoutesAfterLast=status["otherRoute"],
    )


def verify_events(work, assets):
    """Test each adopted or held event on every relevant day group and either side of boarding."""
    ref = _read(assets / ASSET)
    queries = []
    expected = []
    destinations = {"西直门": "大钟寺", "三元桥": "东直门", "2号航站楼": "三元桥"}
    for station in ref["stations"]:
        for v in station["decisions"]:
            adopted = v["disposition"] == "use_departure"
            mark = v["posted"] if adopted else v["previous"]
            for day in DATES:
                if day not in station["weekdays"]:
                    continue
                for test, when, avoid in [
                    ("before", mark - 1, False),
                    ("at", mark, False),
                    ("after", mark + 1, False),
                    ("strict", mark, True),
                ]:
                    queries.append(
                        {
                            "from": station["station"],
                            "to": destinations[station["station"]],
                            "minute": when,
                            "day": day,
                            "avoidDisputed": avoid,
                            "limit": 1,
                        }
                    )
                    expected.append((station, v, test, mark, adopted))
    results = _run_engine(assets, work / "engine", queries, [], "per-event")
    checked = set()
    counts = Counter()
    for q, (station, event, probe, mark, adopted), item in zip(
        queries, expected, results["cases"], strict=True
    ):
        if any(item[k] != q[k] for k in q):
            raise ValueError("逐班站位试算顺序不符")
        eid = event["firstEventId"]
        best = item["options"][0] if item["options"] else None
        step = best["steps"][0] if best else None
        match = bool(step and step["firstEvent"] == eid)
        if probe == "after" or (probe == "strict" and not adopted):
            if match:
                raise ValueError(f"迟到或避开争议时仍上车 {q} {eid}")
        else:
            if (
                not match
                or step["start"] != mark * 60
                or step["direction"] != station["direction"]
                or step["nodes"][0] != station["node"]
                or step["to"] != q["to"]
                or bool(best["boardingWarnings"]) == adopted
                or step.get("posterSource") != (station["sourceKey"] if adopted else None)
            ):
                raise ValueError(f"发车、告警或来源不符 {q} {eid} {probe}")
            if station["lineId"] == "L13" and step.get("limitedTo") != (
                "霍营" if event["route"] == "霍营回库车" else None
            ):
                raise ValueError("西直门短交路终点错误")
        checked.add((station["node"], eid))
        counts[probe] += 1
    if len(checked) != 411 or len(set(counts.values())) != 1:
        raise ValueError("缺少逐班验证")
    return dict(verifiedStationEvents=len(checked), eventQueries=len(queries), perEventCheckCounts=counts)


def compare_optional(before, latest, folder, *, reports=REPORTS):
    """Reconstruct the optional profile only from verified baseline and delta rows."""

    def load(base, changed, certificate):
        summary = _read(base / "all_station_cutoffs.json")
        db = build_lookup(base / "latest_departures.csv", summary)
        delta = add_estimates(db, changed, _read(certificate), summary)
        return db, delta

    a, left = load(before, before / "transfer_cutoff_changes.csv", before / "estimated_cutoffs.json")
    b, right = load(latest, folder / "transfer_cutoff_changes.csv", reports / "estimated_cutoffs.json")
    if a["stations"] != b["stations"]:
        raise ValueError("分时对照站序变化")
    names = a["stations"]
    n = len(names)
    result = []
    counts = {str(d): dict(earlier=0, later=0, same=0) for d in DATES}
    for i, (x, y) in enumerate(zip(a["index"], b["index"], strict=True)):
        if x < 0 or y < 0:
            continue
        for j, day in enumerate(DATES):
            t = left.get(4 * i + j, a["profiles"][x][j])
            u = right.get(4 * i + j, b["profiles"][y][j])
            counts[str(day)]["earlier" if u < t else "later" if u > t else "same"] += 1
            if t != u:
                result.append(
                    dict(
                        origin=names[i // n],
                        destination=names[i % n],
                        mode="estimates",
                        day=day,
                        before=t,
                        after=u,
                    )
                )
    return counts, result


def assemble_results(work, assets, before, release, results, *, reviewed_asset=ASSET, pin=PIN,
                     reports=REPORTS, signature_field="departureReferenceSha256", change_file=None):
    """Compare exactly one additional signed-off research asset, preserving prior reports."""
    from .p0_all_pairs import SCENARIOS

    current = work / "all-pairs"
    prior = _read(before / "all_station_cutoffs.json")
    after = _read(current / "all_station_cutoffs.json")
    pins = after["sourceSha256"]
    if (
        pins[reviewed_asset] != pin
        or pins["network_timetable.json"] != BASE
        or {k: v for k, v in pins.items() if k != reviewed_asset} != prior["sourceSha256"]
        or any(digest(assets / k) != v or digest(release / "assets" / k) != v for k, v in pins.items())
    ):
        raise ValueError("复算版本与发布包或基准版本不同")
    base = build_lookup(before / "latest_departures.csv", prior)
    curr = build_lookup(current / "latest_departures.csv", after)
    summary, changes = compare_profiles(base, curr)
    extra, additional = compare_optional(before, current, work / "optional-checks", reports=reports)
    summary["estimates"] = extra
    changes += additional
    if change_file is not None:
        change_file.write_bytes(b"".join(map(encode, changes)))
    default = [r for r in changes if r["mode"] == "standard"]
    results.update(
        baseCutoffsCompared=after["baselineDatePairs"],
        cutoffChanges=summary,
        changedDatePairs=len(default),
        changedOD=len({(q["origin"], q["destination"]) for q in default}),
        defaultEarlier=sum(r["after"] < r["before"] for r in default),
        maxDefaultDifference=max((abs(r["after"] - r["before"]) for r in default), default=0),
        cutoffChecks=after["checks"] + _read(reports / "estimated_cutoffs.json")["checks"],
        allModeDeltas=len(changes),
        beforeDigest=prior["csvSha256"],
        afterDigest=after["csvSha256"],
    )
    stats = _read(work / "reports/summary.json")
    if stats[signature_field] != pin:
        raise ValueError("抽样核验引用了旧表")
    results.update(
        earliestArrivalChecks=stats["earliestArrivalChecks"], directedChecks=stats["directedChecks"]
    )
    for name in ("latest_departures.csv", "all_station_cutoffs.json"):
        shutil.copyfile(current / name, release / name)
    shutil.copyfile(current / "all_station_cutoffs.json", reports / "all_station_cutoffs.json")
    shutil.copyfile(work / "reports/summary.json", reports / "network_summary.json")
    shutil.copyfile(work / "reports/route_comparison.jsonl", reports / "route_comparison.jsonl")
    shutil.copyfile(
        work / "reports/last_train_reachability_matrix.json",
        Path("contracts/golden_tests/last_train_reachability_matrix.json"),
    )
    shutil.copyfile(
        work / "reports/last_train_reachability_matrix.md",
        reports.parent / "last_train_reachability_matrix.md",
    )
    for name in ("estimated_cutoffs.json", "route_quality.json"):
        shutil.copyfile(reports / name, release / name)
    shutil.copyfile(
        work / "optional-checks/transfer_cutoff_changes.csv", release / "transfer_cutoff_changes.csv"
    )
    _write(reports, "default_cutoff_changes", default)
    with (release / "changed_cutoffs.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        wr = csv.writer(stream)
        wr.writerow(["查询条件", "日期组", "起点", "终点", "上版站台分钟", "本版站台分钟", "变动分钟"])
        for r in changes:
            label = "分时步行估值" if r["mode"] == "estimates" else SCENARIOS[r["mode"]][0]
            wr.writerow(
                [
                    label,
                    DATES[r["day"]],
                    r["origin"],
                    r["destination"],
                    _format(r["before"]),
                    _format(r["after"]),
                    r["after"] - r["before"],
                ]
            )
    (reports / "impact.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    shutil.copyfile(reports / "impact.json", release / "impact.json")
    return results


def replay_changes(work, before, release):
    """Prove every positive delta has a path that actually uses a newly accepted clock."""
    from .p0_all_pairs import SCENARIOS

    modes = {r[0]: k for k, r in SCENARIOS.items()}
    modes["分时步行估值"] = "estimates"
    days = {v: k for k, v in DATES.items()}
    with (release / "changed_cutoffs.csv").open(encoding="utf-8-sig", newline="") as f:
        data = csv.reader(f)
        next(data)
        items = list(data)
    from .p0_matrix_report import service_minute

    plans = []
    for label, group, a, b, old, new, delta in items:
        mode = modes[label]
        _, unknown, margin, avoid = SCENARIOS.get(mode, SCENARIOS["standard"])
        minute = service_minute(new)
        if minute - service_minute(old) != int(delta) or int(delta) <= 0:
            raise ValueError("待核差值与站台时刻不一致")
        plans.append(
            {
                "from": a,
                "to": b,
                "minute": minute,
                "day": days[group],
                "mode": mode,
                "delta": int(delta),
                "unknown": unknown,
                "buffer": margin,
                "avoidDisputed": avoid,
                "estimates": mode == "estimates",
                "limit": 1,
            }
        )
    past = _run_engine(before / "assets", work / "engine", plans, [], "previous-cutoffs")["cases"]
    current = _run_engine(release / "assets", work / "engine", plans, [], "active-cutoffs")["cases"]
    accepted = {
        (e["firstEventId"], e["node"]): e["sourceKey"]
        for e in rows(REPORTS / "event_decisions.jsonl")
        if e["disposition"] == "use_departure"
    }
    result = dict(
        checks=len(plans) * 2, newlyReachable=0, previouslyUnreachable=0, productionPromotionAllowed=False
    )
    traces = []
    for proposal, orig, after in zip(plans, past, current, strict=True):
        if (
            orig["reachable"]
            or not after["reachable"]
            or any(orig[k] != v or after[k] != v for k, v in proposal.items())
        ):
            raise ValueError(f"新旧时刻差值不能在相同查询中重放 {proposal}")
        (best,) = after["options"]
        legs = best["steps"]
        changes = [s for s in legs if (s["firstEvent"], s["nodes"][0]) in accepted]
        if not changes or any(
            s.get("posterSource") != accepted[s["firstEvent"], s["nodes"][0]] for s in changes
        ):
            raise ValueError("新行程未使用已核对上车事件")
        if proposal["avoidDisputed"] and best["boardingWarnings"]:
            raise ValueError("保守模式意外使用争议班次")
        result["newlyReachable"] += 1
        result["previouslyUnreachable"] += 1
        entry = result.setdefault(
            proposal["mode"],
            dict(
                newOnly=0,
                reviewedLegs=0,
                heldUsed=0,
                maxDelta=0,
                sameMinuteTransfers=0,
                sameMinuteStations=Counter(),
            ),
        )
        entry["newOnly"] += 1
        entry["reviewedLegs"] += len(changes)
        entry["heldUsed"] += int(bool(best["boardingWarnings"]))
        entry["maxDelta"] = max(entry["maxDelta"], proposal["delta"])
        tight = [
            w["to"]
            for w, r in zip(legs, legs[1:])
            if w["walkBasis"] and w["buffer"] == 0 and w["end"] == r["start"] and r in changes
        ]
        entry["sameMinuteTransfers"] += len(tight)
        entry["sameMinuteStations"].update(tight)
        traces.append(
            dict(
                origin=proposal["from"],
                destination=proposal["to"],
                day=proposal["day"],
                mode=proposal["mode"],
                delta=proposal["delta"],
                firstEventIds=[r["firstEvent"] for r in changes],
                waitingMarginZero=tight,
                warning=bool(best["boardingWarnings"]),
            )
        )
    (REPORTS / "change_replay.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    shutil.copyfile(REPORTS / "change_replay.json", release / "change_replay.json")
    _write(REPORTS, "default_change_paths", [v for v in traces if v["mode"] == "standard"])
    _write(work, "impact_paths", traces)
    return result


def run(work=WORK, before=BEFORE, release=RELEASE):
    assets = release / "assets"
    result = _read(REPORTS / "summary.json")
    if (
        result["referenceSha256"] != PIN
        or digest(assets / ASSET) != PIN
        or digest(assets / "network_timetable.json") != BASE
    ):
        raise ValueError("发车修订与证据不匹配")
    table = network_view(assets)
    impact = dict(
        asOf=DATE,
        referenceSha256=PIN,
        serviceMonth=None,
        physicalTripIdentity="not_proven",
        productionPromotionAllowed=False,
        routingEligible=False,
        correctedBoardings=result["used"],
        activeWarnings=sum(len(w["firstEventIds"]) for w in table["boardingGaps"]),
        heldBoundaries=result["held"],
        frozenV11Changed=False,
    )
    impact.update(verify_events(work, assets))
    impact.update(official_replay(work, assets, table))
    result = assemble_results(work, assets, before, release, impact)
    replay_changes(work, before, release)
    for name in ("default_change_paths.jsonl", "default_cutoff_changes.jsonl"):
        shutil.copyfile(REPORTS / name, release / name)
    render(
        release / "latest_departures.csv",
        release / "all_station_cutoffs.json",
        release / "last_train.html",
        estimates=(release / "transfer_cutoff_changes.csv", release / "estimated_cutoffs.json"),
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=WORK)
    p.add_argument("--before", type=Path, default=BEFORE)
    p.add_argument("--release", type=Path, default=RELEASE)
    opts = p.parse_args()
    print(run(opts.work, opts.before, opts.release))
