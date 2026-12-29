"""Verify the 45-station directed ring and measure the complete network delta."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from .line10_loop import ASSET, CHECKS, DATE, RAW
from .official_crosscheck import operator_plan
from .p0_all_pairs import SCENARIOS, DATES, load_schedules
from .p0_matrix_report import build_lookup, render
from .p0_refresh import PENDING, digest, encode, rows
from .p0_report import _run_engine, check_arrivals


def compare_profiles(old, new):
    names = old["stations"]
    if names != new["stations"] or len(old["index"]) != len(names) ** 2 or len(set(names)) != len(names):
        raise ValueError("站组顺序或数量发生变化")
    fields = [(mode, day) for mode in SCENARIOS for day in DATES]
    report = {mode: {str(d): dict(same=0, earlier=0, later=0) for d in DATES} for mode in SCENARIOS}
    changes = []
    for i, (before, after) in enumerate(zip(old["index"], new["index"], strict=True)):
        a, b = divmod(i, len(names))
        if a == b:
            if (before, after) != (-1, -1):
                raise ValueError("同站查询不属于末班覆盖范围")
            continue
        if min(before, after) < 0:
            raise ValueError("站对缺失")
        for (mode, day), x, y in zip(fields, old["profiles"][before], new["profiles"][after], strict=True):
            status = "same" if x == y else "earlier" if y < x else "later"
            report[mode][str(day)][status] += 1
            if x != y:
                changes.append(
                    dict(origin=names[a], destination=names[b], mode=mode, day=day, before=x, after=y)
                )
    return report, changes


def verify_routes(checks, receipts):
    if len(checks) != 204:
        raise ValueError("10 号线缺少方向核对记录")
    for i, (r, source) in enumerate(zip(checks, receipts, strict=True)):
        url = urlsplit(source["url"])
        query = parse_qs(url.query)
        clock = r["minute"]
        if (
            url.netloc != "map.bjsubway.com"
            or url.path != "/searchstartend"
            or source["key"] != r["sourceKey"]
            or r["sourceKey"] != f"routes/{i:03d}.json"
            or r["sha256"] != source["sha256"]
            or query["start"] != [r["origin"]]
            or query["end"] != [r["destination"]]
            or query["mintype"] != ["1"]
            or query["time"] != [f"{clock//60%24:02d}:{clock%60:02d}"]
            or r["operatorReach"] is not None
            or len(r["local"]) != 4
            or [q["day"] for q in r["local"]] != list(DATES)
        ):
            raise ValueError("路线日期、来源或可达性字段变化")
        if i % 2:
            left = checks[i - 1]
            if (
                left["minute"] + 1 != clock
                or left["origin"] != r["origin"]
                or left["destination"] != r["destination"]
            ):
                raise ValueError("相邻分钟未配对")


def check_queries(raw, assets, work, table):
    folder = raw / "official-probes"
    requests = rows(folder / "requests.jsonl")
    probes, receipts, checks = [], [], []
    edges = set()
    invariant = 0
    for i, request in enumerate(requests):
        key = request["key"]
        if key != f"routes/{i:03d}.json":
            raise ValueError("路线索引错误")
        source = json.loads((folder / (key + ".meta")).read_bytes())
        if request["url"] != source["url"] or digest(folder / key) != source["sha256"]:
            raise ValueError("路线回执文件变化")
        receipts.append(dict(**source, licenseStatus=PENDING))
        response = json.loads((folder / key).read_bytes())
        if response["result"] != "success" or response.get("reach") is not None:
            raise ValueError("官网路线返回语义发生变化")
        chosen = next(p for p in response["fangan"] if "1" in p["t"].split(","))
        plan = operator_plan(chosen)
        a, b = request["origin"], request["destination"]
        if chosen["p"][0][0][1] != a or chosen["p"][-1][-1][1] != b:
            raise ValueError("官网规划起终点不符")
        if request["direction"] != "case":
            if plan["lines"] != ["L10"] or [s[1] for s in chosen["p"][0]] != [a, b]:
                raise ValueError("单区间需另行审查")
            edges.add((a, b))
        if i % 2:
            invariant += int(previous == response["fangan"])
        previous = response["fangan"]
        checks.append(
            dict(
                sourceKey=key,
                origin=a,
                destination=b,
                minute=request["minute"],
                direction=request["direction"],
                sha256=source["sha256"],
                officialLines=plan["lines"],
                operatorReach=None,
                local=[],
            )
        )
        for day in DATES:
            probes.append({"from": a, "to": b, "minute": request["minute"], "day": day, "sourceKey": key})
    result = _run_engine(assets, work, probes, [], "line10")
    count = check_arrivals(table, result["groups"], result["cases"])
    samples = 0
    by_scope = {
        (q["station"], q["direction"], q["dateGroup"]): q for q in rows(CHECKS / "station_checks.jsonl")
    }
    checked = set()
    for i, q in enumerate(result["cases"]):
        key = i // len(DATES)
        r = requests[key]
        if q["sourceKey"] != r["key"]:
            raise ValueError("本地路线与官网路线顺序不符")
        first = q["options"][0] if q["options"] else None
        rail = first["steps"] if first else []
        is_direct = (
            len(rail) == 1
            and rail[0]["line"] == "L10"
            and rail[0]["direction"] == r["direction"]
            and len(rail[0]["nodes"]) == 2
        )
        if r["direction"] != "case":
            day = "工作日" if q["day"] <= 5 else "双休日"
            entry = by_scope[q["from"], r["direction"], day]
            if day in r["groups"]:
                if r["minute"] != entry["last"] + r["offset"] or entry["nextStation"] != q["to"]:
                    raise ValueError("原始站图末班边界不一致")
                if r["offset"] == 0:
                    if not is_direct or rail[0]["start"] != q["minute"] * 60:
                        raise ValueError(f"末班未命中 {q['from']} {q['to']} {q['minute']}")
                    checked.add((entry["sourceKey"], q["day"]))
                elif is_direct:
                    raise ValueError("越过末车仍有该方向直达")
                samples += 1
        checks[key]["local"].append(
            dict(
                day=q["day"],
                reachable=q["reachable"],
                firstEndSeconds=q["firstEndSeconds"],
                direct=is_direct,
                eventIds=[s["firstEvent"] for s in rail if not s["walkBasis"]],
                caution=bool(first and first["boardingWarnings"]),
            )
        )
    verify_routes(checks, receipts)
    if len(checked) != 360 or samples != 720 or len(edges) != 90:
        raise ValueError("日期组、站图或区间未全部覆盖")
    return (
        receipts,
        checks,
        dict(
            operatorRequests=len(checks),
            operatorReachFlags=0,
            samePlanPairs=invariant,
            directEdges=len(edges),
            postersByDayChecked=len(checked),
            lastAndNextChecked=samples,
            candidateComparisons=count,
        ),
    )


def run(raw, assets, before, bundle):
    def read(p):
        return json.loads(p.read_bytes())

    table, pins = load_schedules(assets)
    old = read(before / "all_station_cutoffs.json")
    now = read(raw / "all-pairs/all_station_cutoffs.json")
    if now["sourceSha256"] != pins or any(pins[k] != v for k, v in old["sourceSha256"].items()):
        raise ValueError("前后两个版本的底表不同或补充表不匹配")
    if digest(bundle / "assets" / ASSET) != pins[ASSET]:
        raise ValueError("外部包与内置试算版本不一致")
    delta, changes = compare_profiles(
        build_lookup(before / "latest_departures.csv", old),
        build_lookup(raw / "all-pairs/latest_departures.csv", now),
    )
    work = raw / "engine"
    work.mkdir(parents=True, exist_ok=True)
    receipts, checks, results = check_queries(raw, assets, work, table)
    summary = read(raw / "reports/summary.json")
    if summary["loopReferenceSha256"] != pins[ASSET]:
        raise ValueError("全网交叉报告时刻版本不符")
    results.update(
        asOf=DATE,
        serviceMonth=None,
        productionPromotionAllowed=False,
        routingEligible=False,
        earliestArrivalChecks=summary["earliestArrivalChecks"],
        directedChecks=summary["directedChecks"],
        changedOD=len({(r["origin"], r["destination"]) for r in changes}),
        changedDatePairs=len(changes),
        maximumAdvance=max((q["before"] - q["after"] for q in changes), default=0),
        beforeCsvSha256=old["csvSha256"],
        afterCsvSha256=now["csvSha256"],
        cutoffChanges=delta,
    )
    for f, records in [
        ("route_receipts", receipts),
        ("official_route_checks", checks),
        ("cutoff_changes", changes),
    ]:
        (CHECKS / (f + ".jsonl")).write_bytes(b"".join(map(encode, records)))
    (CHECKS / "impact.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    for name in ("all_station_cutoffs.json", "latest_departures.csv"):
        shutil.copyfile(raw / "all-pairs" / name, bundle / name)
    shutil.copyfile(bundle / "all_station_cutoffs.json", CHECKS / "all_station_cutoffs.json")
    shutil.copyfile(raw / "reports/route_comparison.jsonl", CHECKS / "route_comparison.jsonl")
    shutil.copyfile(raw / "reports/summary.json", CHECKS / "network_summary.json")
    shutil.copyfile(
        raw / "reports/last_train_reachability_matrix.json",
        Path("contracts/golden_tests/last_train_reachability_matrix.json"),
    )
    shutil.copyfile(
        raw / "reports/last_train_reachability_matrix.md", CHECKS.parent / "last_train_reachability_matrix.md"
    )
    render(bundle / "latest_departures.csv", bundle / "all_station_cutoffs.json", bundle / "last_train.html")
    return results


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, default=RAW)
    p.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    p.add_argument("--before", type=Path, default=Path("data/releases/beijing-p0-2026-12-27-line9"))
    p.add_argument("--bundle", type=Path, default=Path("data/releases/beijing-p0-2026-12-29-line10"))
    args = p.parse_args()
    print(run(args.archive, args.assets, args.before, args.bundle))
