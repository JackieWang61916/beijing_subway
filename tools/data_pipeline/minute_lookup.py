"""Local-only departure lookup, compiled from the exact research package."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from .minute_review import ASSET, PIN, REPORTS, REVIEW_DATE, network_view
from .minute_sources import load, verify_public, _sha
from .p0_evidence import minute_digest
from .p0_refresh import digest, encode, rows
from .p0_report import _format


def export_review(folder):
    folder.mkdir(parents=True, exist_ok=True)
    links = {r["key"]: r["url"] for r in rows(REPORTS / "receipts.jsonl")}
    with (folder / "event_decisions.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "线路",
                "车站",
                "站位",
                "方向",
                "日期组",
                "首事件",
                "原候选",
                "站图",
                "采用值",
                "复核结论",
                "站图 URL",
                "图片 SHA-256",
            ]
        )
        for r in rows(REPORTS / "decisions.jsonl"):
            used = r["disposition"] == "use_departure"
            writer.writerow(
                [
                    r["lineId"],
                    r["station"],
                    r["node"],
                    r["direction"],
                    r["dateGroup"],
                    r["firstEventId"],
                    _format(r["previous"]),
                    _format(r["posted"]),
                    _format(r["posted"] if used else r["previous"]),
                    ("采用站图" if r["flagged"] else "同列联动复核") if used else "保留较早边界并预警",
                    links[r["sourceKey"]],
                    r["imageSha256"],
                ]
            )
    with (folder / "walking_comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "换乘站",
                "来向",
                "去向",
                "到站方向",
                "离站方向",
                "换乘形式",
                "规划累计差（秒）",
                "上游正向估计（秒）",
                "已核实步行秒数",
                "默认假设（分）",
            ]
        )
        for r in rows(REPORTS / "walking_evidence.jsonl"):
            writer.writerow(
                [
                    r["station"],
                    r["origin"],
                    r["destination"],
                    r["fromDirection"],
                    r["toDirection"],
                    "出站，经天桥" if r["requiresExit"] else "同台",
                    r["plannerGapSeconds"],
                    r["estimateSeconds"],
                    r["seconds"],
                    r["assumptionMinutes"],
                ]
            )


def assemble(assets):
    verify_public(REPORTS)
    if digest(assets / ASSET) != PIN:
        raise ValueError("站位查询页与发车补充表不匹配")
    table = network_view(assets)
    if _sha(table) != load(REPORTS / "summary.json")["projectedViewSha256"]:
        raise ValueError("站位视图发生变化")
    graph = load(assets / "beijing_route_candidate.json")
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    labels = {q["id"]: q["name"] for q in graph["lines"]}
    risks = {
        (q["node"], eid): "站图分钟待核实" for q in table["boardingGaps"] for eid in q["firstEventIds"]
    }
    risks.update({(r["node"], r["firstEventId"]): r["message"] for r in table["boardingDisputes"]})
    decisions = defaultdict(dict)
    for r in rows(REPORTS / "decisions.jsonl"):
        k = (r["node"], r["direction"], r["dateGroup"])
        decisions[k][str(r["firstEventId"])] = [
            r["previous"],
            r["posted"],
            r["disposition"] == "use_departure",
        ]
    patterns = {r[0]: p for p in table["patterns"] for r in p["runs"]}
    through = {r["firstEventId"]: r["nextEventId"] for r in table["throughServices"]}
    paths = {}
    columns = defaultdict(list)
    days = {}
    for p in table["patterns"]:
        for at, node in enumerate(p["nodes"][: min(len(p["nodes"]) - 1, p["boardLimit"])]):
            if at in p["passing"]:
                continue
            key = (node, p["direction"], p["dateGroup"])
            if days.setdefault(key, p["weekdays"]) != p["weekdays"]:
                raise ValueError("同一方向日期组出现不同日历")
            end = next(i for i in range(at + 1, len(p["nodes"])) if i not in p["passing"])
            for r in p["runs"]:
                eid = r[0]
                if eid in through:
                    dest = names[patterns[through[eid]]["nodes"][-1]] + " · 贯通候选"
                elif r[1]:
                    dest = p["direction"] + " · 接续推定"
                else:
                    dest = names[p["nodes"][-1]]
                detail = (names[p["nodes"][end]], dest)
                index = paths.setdefault(detail, len(paths))
                columns[key].append([r[at + 2], eid, index, risks.pop((node, eid), None)])
    out = []
    for ref in rows(REPORTS / "boarding_coverage.jsonl"):
        key = ref["node"], ref["direction"], ref["dateGroup"]
        times = sorted(columns.pop(key))
        if (
            len(times) != ref["boardingCount"]
            or minute_digest(sorted((r[1], r[0]) for r in times)) != ref["candidateSha256"]
        ):
            raise ValueError("可上车时刻没有对应到逐站核验")
        changes = decisions.pop(key, {})
        for event, (old, new, adopted) in changes.items():
            (entry,) = [row for row in times if row[1] == int(event)]
            if entry[0] != (new if adopted else old) or bool(entry[3]) == adopted:
                raise ValueError("展示值或预警与事件不符")
        out.append(
            dict(
                node=ref["node"],
                station=ref["station"],
                lineId=ref["lineId"],
                direction=ref["direction"],
                group=ref["dateGroup"],
                days=days[key],
                sourceKeys=ref["sourceKeys"],
                times=times,
                changes=changes,
            )
        )
    if risks or columns or decisions:
        raise ValueError("遗漏时刻、预警或复核记录")
    return dict(
        date=REVIEW_DATE, reference=PIN, labels=labels, paths=[list(p) for p in paths], columns=out
    )


def render(assets, folder):
    data = assemble(assets)
    export_review(folder)
    payload = encode(data).decode("utf8").replace("<", r"\u003c")
    source = Path(__file__).with_name("minute_lookup.html").read_text(encoding="utf8")
    (folder / "departures.html").write_text(
        source.replace("__DATA__", payload), encoding="utf8", newline="\n"
    )
    print(
        f"{len(data['columns'])} 个方向日期组，{sum(len(q['times'])for q in data['columns'])} 个候选上车分钟"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    render(args.assets, args.output)
