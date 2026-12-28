"""Recheck Line 9 terminal boundaries and compare pre/post all-pairs results."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .line9_weekend import ASSET, CHECKS, RAW, read_view
from .official_crosscheck import operator_plan
from .p0_all_pairs import SCENARIOS, DATES
from .p0_matrix_report import build_lookup
from .p0_refresh import PUBLIC, digest, encode, rows
from .p0_report import _format, _run_engine, check_arrivals


def classify_boundaries(before, after):
    stations = before["stations"]
    if after["stations"] != stations or before["index"].count(-1) != len(stations):
        raise ValueError("站对索引不匹配")
    fields = [(name, day) for name in SCENARIOS for day in DATES]
    summary = {
        name: {str(day): dict(same=0, earlier=0, later=0, maxAdvance=0, maxDelay=0) for day in DATES}
        for name in SCENARIOS
    }
    changes = []
    for i, (old, new) in enumerate(zip(before["index"], after["index"], strict=True)):
        a, b = divmod(i, len(stations))
        if a == b:
            if old != -1 or new != -1:
                raise ValueError("起终点相同")
            continue
        if min(old, new) < 0:
            raise ValueError("站对遗漏")
        for (mode, day), x, y in zip(
            fields, before["profiles"][old], after["profiles"][new], strict=True
        ):
            entry = summary[mode][str(day)]
            if x == y:
                entry["same"] += 1
                continue
            if day not in (6, 7):
                raise ValueError(f"工作日边界发生变化 {stations[a]} → {stations[b]}")
            entry["earlier" if y < x else "later"] += 1
            entry["maxAdvance"] = max(entry["maxAdvance"], x - y)
            entry["maxDelay"] = max(entry["maxDelay"], y - x)
            changes.append(
                (stations[a], stations[b], SCENARIOS[mode][0], DATES[day], _format(x), _format(y), y - x)
            )
    return summary, changes


def check_queries(raw, assets, work):
    receipts = rows(CHECKS / "route_receipts.jsonl")
    proof = rows(CHECKS / "station_checks.jsonl")
    reference = json.loads((assets / ASSET).read_bytes())
    targets = {
        r["direction"]: [s["station"] for s in r["stations"]] + [r["terminal"]["station"]]
        for r in reference["directions"]
    }
    official = []
    probes = []
    invariant = 0
    direct = 0
    if len(receipts) != 56 or len(proof) != 24:
        raise ValueError("9号线抽查范围不完整")
    prior = None
    for i, record in enumerate(receipts):
        key = record["key"]
        file = raw / "sources" / key
        if key != f"routes/{i//2:02}-{i%2}.json" or digest(file) != record["sha256"]:
            raise ValueError(f"路线回执或索引损坏 {key}")
        url = urlsplit(record["url"])
        q = parse_qs(url.query)
        start, end, minute = record["origin"], record["destination"], record["minute"]
        if (
            url.netloc != "map.bjsubway.com"
            or q["start"] != [start]
            or q["end"] != [end]
            or q["time"] != [_format(minute)]
            or q["mintype"] != ["1"]
        ):
            raise ValueError("官方路线请求与记录不符")
        resp = json.loads(file.read_bytes())
        if resp["result"] != "success" or resp.get("reach") is not None:
            raise ValueError("官方查询行为有变化，需要重新核验")
        chosen = next(item for item in resp["fangan"] if "1" in item["t"].split(","))
        plan = operator_plan(chosen)
        if chosen["p"][0][0][1] != start or chosen["p"][-1][-1][1] != end:
            raise ValueError("官方方案起终点不符")
        if i % 2 == 1:
            if (start, end, minute - 1) != prior[:3]:
                raise ValueError("末班与下一分钟查询未配对")
            invariant += int(resp["fangan"] == prior[3])
        else:
            prior = (start, end, minute, resp["fangan"])
        if i // 2 < len(proof):
            check = proof[i // 2]
            expected = targets[check["direction"]]
            if (
                (start, end, minute - i % 2) != (check["station"], check["terminal"], check["last"])
                or plan["lines"] != ["L9"]
                or [s[1] for s in chosen["p"][0]] != expected[expected.index(start) :]
            ):
                raise ValueError(f"单线站序或末班边界不符 {start}")
            direct += int(i % 2 == 0)
        for day in [6, 7]:
            probes.append({"from": start, "to": end, "day": day, "minute": minute, "sourceKey": key})
        official.append(
            dict(
                sourceKey=key,
                origin=start,
                destination=end,
                platformMinute=minute,
                officialLines=plan["lines"],
                operatorReach=None,
                local=[],
            )
        )
    result = _run_engine(assets, work, probes, [], "line9-check")
    verified = check_arrivals(read_view(assets), result["groups"], result["cases"])
    for i, c in enumerate(result["cases"]):
        row = official[i // 2]
        if row["sourceKey"] != c["sourceKey"]:
            raise ValueError("复算顺序不符")
        first = c["options"][0] if c["reachable"] else None
        rides = [s for s in first["steps"] if s["walkBasis"] is None] if first else []
        if i // 4 < len(proof):
            match = (
                len(rides) == 1
                and rides[0]["line"] == "L9"
                and rides[0]["start"] == c["minute"] * 60
                and rides[0]["posterSource"] == proof[i // 4]["sourceKey"]
            )
            if (i // 2 % 2 == 0 and not match) or (
                i // 2 % 2 == 1
                and any(len(o["steps"]) == 1 and o["steps"][0]["line"] == "L9" for o in c["options"])
            ):
                raise ValueError(f"末班乘车范围不符 {c['from']} {c['minute']}")
        row["local"].append(
            dict(
                day=c["day"],
                reachable=c["reachable"],
                estimatedEndSeconds=c["firstEndSeconds"],
                firstEventIds=[s["firstEvent"] for s in rides],
                lines=[s["line"] for s in rides],
                sourceKeys=[s["posterSource"] for s in rides if s.get("posterSource")],
            )
        )
    return official, dict(
        officialRequests=len(receipts),
        officialReachFlags=sum(r["operatorReach"] is not None for r in official),
        invariantOperatorPairs=invariant,
        officialDirectPlansMatched=direct,
        candidateComparisons=verified,
        directLastDeparturesChecked=2 * direct,
        directAfterLastChecked=2 * direct,
    )


def compare(assets, before, matrix, raw, out):
    old = json.loads((PUBLIC / "all_station_cutoffs.json").read_bytes())
    new = json.loads((matrix / "all_station_cutoffs.json").read_bytes())
    if new["sourceSha256"].get(ASSET) != digest(assets / ASSET) or any(
        new["sourceSha256"].get(k) != v or digest(assets / k) != v
        for k, v in old["sourceSha256"].items()
    ):
        raise ValueError("基础路网或时刻表不符，无法归因")
    earlier = build_lookup(before / "latest_departures.csv", old)
    latest = build_lookup(matrix / "latest_departures.csv", new)
    delta, changes = classify_boundaries(earlier, latest)
    work = raw / "query-checks"
    work.mkdir(parents=True, exist_ok=True)
    official, report = check_queries(raw, assets, work)
    with (matrix / "changed_pairs.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "出发站",
                "到达站",
                "条件",
                "日期组",
                "原最晚出发",
                "站图试算最晚出发",
                "变化分钟（正数为推迟）",
            ]
        )
        writer.writerows(changes)
    report.update(
        cutoffChanges=delta,
        baselineCsvSha256=old["csvSha256"],
        currentCsvSha256=new["csvSha256"],
        changesSha256=digest(matrix / "changed_pairs.csv"),
        stationReferenceSha256=digest(assets / ASSET),
        productionPromotionAllowed=False,
    )
    out.mkdir(exist_ok=True, parents=True)
    (out / "impact.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    (out / "official_route_checks.jsonl").write_bytes(b"".join(map(encode, official)))
    (out / "all_station_cutoffs.json").write_bytes((matrix / "all_station_cutoffs.json").read_bytes())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--before", type=Path, default=Path("data/releases/beijing-p0-2026-12-27"))
    parser.add_argument("--matrix", type=Path, default=RAW / "all-pairs")
    parser.add_argument("--archive", type=Path, default=RAW)
    parser.add_argument("--output", type=Path, default=CHECKS)
    args = parser.parse_args()
    print(
        compare(args.assets, args.before, args.matrix, args.archive, args.output)["cutoffChanges"][
            "standard"
        ]
    )
