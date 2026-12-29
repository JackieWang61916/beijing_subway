"""Exercise all 78 displayed station charts with the shipped Dart route engine."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .departure_review import ASSET, PIN, WORK, REPORTS, network_view
from .p0_all_pairs import DATES
from .p0_refresh import rows, digest, encode
from .p0_report import _run_engine


def check(assets, work):
    if digest(assets / ASSET) != PIN:
        raise ValueError("发车补充表版本不符")
    table = network_view(assets)
    graph = json.loads((assets / "beijing_route_candidate.json").read_bytes())
    names = {node["id"]: node["name"] for node in graph["nodes"]}
    columns = defaultdict(list)
    for p in table["patterns"]:
        if p["lineId"] not in ("L13", "CAE"):
            continue
        for i, node in enumerate(p["nodes"][:-1]):
            if i >= p["boardLimit"] or i in p["passing"]:
                raise ValueError("乘降范围已变化")
            target = names[p["nodes"][i + 1]]
            for r in p["runs"]:
                columns[node, p["direction"], p["dateGroup"]].append((r[i + 2], r[i + 3], r[0], target))
    panels = rows(REPORTS / "station_evidence.jsonl")
    output = []
    work.mkdir(exist_ok=True, parents=True)
    for day in DATES:
        pending = []
        queries = []
        for panel in panels:
            if day not in panel["weekdays"]:
                continue
            key = panel["node"], panel["direction"], panel["dateGroup"]
            events = sorted(columns[key])
            if len(events) != panel["boardingCount"]:
                raise ValueError("站点班数不一致")
            for m, end, eid, target in events:
                pending.append((panel, end, eid))
                queries.append({"from": panel["station"], "to": target, "day": day, "minute": m, "limit": 1})
        result = _run_engine(assets, work, queries, [], f"every-{day}")["cases"]
        stats = {}
        parallel = []
        for (panel, end, eid), query, reply in zip(pending, queries, result, strict=True):
            key = panel["sourceKey"]
            record = stats.setdefault(
                key,
                dict(
                    sourceKey=key,
                    station=panel["station"],
                    lineId=panel["lineId"],
                    direction=panel["direction"],
                    day=day,
                    checks=0,
                    reachable=0,
                    direct=0,
                    shared=0,
                    otherChoice=0,
                    parallelEarlier=0,
                    parallelTied=0,
                    replayedOnLine13=0,
                    mismatches=0,
                    departureReferenceSha256=PIN,
                    traces=[],
                ),
            )
            if any(reply[k] != v for k, v in query.items()) or not reply["options"]:
                raise ValueError(f"发车分钟无可选行程 {query}")
            best = reply["options"][0]
            first = best["steps"][0]
            actual = reply["firstEndSeconds"]
            if actual > end * 60 or first["start"] < query["minute"] * 60:
                raise ValueError(f"早于站台时间发车或错过已有连接 {query}")
            if first["firstEvent"] == eid:
                if (
                    len(best["steps"]) != 1
                    or first["nodes"][0] != panel["node"]
                    or first["direction"] != panel["direction"]
                    or first["start"] != query["minute"] * 60
                    or actual != end * 60
                ):
                    raise ValueError(f"班次、时刻或方向错误 {query}")
                mode = "direct"
            elif (query["from"], query["to"]) == ("3号航站楼", "2号航站楼"):
                if (
                    first["line"] != "CAE"
                    or len(first["nodes"]) != 2
                    or first["start"] != query["minute"] * 60
                    or not 0 <= end * 60 - actual <= 60
                ):
                    raise ValueError("机场线共享区间站序或时刻不符")
                mode = "shared"
            else:
                if (
                    panel["lineId"] != "L13"
                    or first["line"] != "CP"
                    or len(best["steps"]) != 1
                    or {query["from"], query["to"]} != {"清河站", "西二旗"}
                ):
                    raise ValueError(f"未解释的并行线路 {query}")
                mode = "otherChoice"
                record["parallelEarlier" if actual < end * 60 else "parallelTied"] += 1
                parallel.append(({**query, "platformLine": "L13"}, key, end, eid))
            record[mode] += 1
            record["checks"] += 1
            record["reachable"] += 1
            record["traces"].append([eid, first["firstEvent"], mode, actual])
        exact = _run_engine(assets, work, [q[0] for q in parallel], [], f"platform-{day}")["cases"]
        for (picked, key, end, eid), response in zip(parallel, exact, strict=True):
            best = response["options"][0]
            (ride,) = best["steps"]
            if (
                any(picked[k] != response[k] for k in picked)
                or ride["line"] != "L13"
                or ride["firstEvent"] != eid
                or ride["start"] != picked["minute"] * 60
                or ride["end"] != end * 60
            ):
                raise ValueError(f"13 号线原班次不可用 {picked}")
            stats[key]["replayedOnLine13"] += 1
        if len(stats) != 39:
            raise ValueError("方向表遗漏")
        for r in stats.values():
            r["resultSha256"] = hashlib.sha256(encode(r.pop("traces"))).hexdigest()
            output.append(r)
        print(
            day,
            len(result),
            sum(v["direct"] for v in stats.values()),
            sum(v["otherChoice"] for v in stats.values()),
            flush=True,
        )
    (REPORTS / "direct_departure_checks.jsonl").write_bytes(b"".join(map(encode, output)))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--work", type=Path, default=WORK / "departures")
    opts = parser.parse_args()
    print(sum(q["checks"] for q in check(opts.assets, opts.work)))
