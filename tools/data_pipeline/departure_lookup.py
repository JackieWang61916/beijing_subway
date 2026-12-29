"""Build a self-contained local departure viewer. Raw operator tables stay outside Git."""

import argparse
import csv
import json
from pathlib import Path

from .departure_review import ASSET, PIN, REPORTS, network_view
from .p0_evidence import minute_digest, service_departures
from .p0_refresh import digest, encode, rows
from .p0_report import _format


def build_lookup(assets, *, records=None):
    if digest(assets / ASSET) != PIN:
        raise ValueError("站图补充表摘要不符")
    reference = json.loads((assets / ASSET).read_bytes())
    if digest(REPORTS / "receipts.jsonl") != reference["receiptsSha256"]:
        raise ValueError("证据版本不符")
    docs = rows(REPORTS / "station_evidence.jsonl") if records is None else records
    receipts = {r["key"]: r for r in rows(REPORTS / "receipts.jsonl")}
    active = network_view(assets)
    base = json.loads((assets / "network_timetable.json").read_bytes())
    before, after = service_departures(base), service_departures(active)
    positions = {}
    for p in base["patterns"]:
        if p["lineId"] not in ("L13", "CAE"):
            continue
        for r in p["runs"]:
            positions[r[0]] = p["routeNames"][0]
    overrides = {(r["node"], q["firstEventId"]): q for r in reference["stations"] for q in r["decisions"]}
    warnings = {(r["node"], eid) for r in active["boardingGaps"] for eid in r["firstEventIds"]}
    result = []
    for entry in docs:
        key = entry["sourceKey"]
        scope = (entry["node"], entry["direction"], entry["dateGroup"])
        ordered = sorted((minute, eid) for eid, minute in before[scope].items())
        clocks = []
        for original, eid in ordered:
            e = overrides.pop((entry["node"], eid), None)
            printed = e["posted"] if e else original
            current = after[scope][eid]
            held = (entry["node"], eid) in warnings
            if (current != printed) != held or (held and current != original):
                raise ValueError("采用分钟与上车警告存在冲突")
            clocks.append([original, printed, current, eid, positions[eid]])
        if (
            len(clocks) != entry["boardingCount"]
            or minute_digest([r[0] for r in clocks]) != entry["baselineMinutesSha256"]
            or minute_digest([r[1] for r in clocks]) != entry["observedMinutesSha256"]
            or receipts[key]["sha256"] != entry["imageSha256"]
        ):
            raise ValueError("发车明细未与站位、来源核对一致")
        result.append(
            dict(
                key=key,
                line=entry["lineId"],
                name=entry["station"],
                node=entry["node"],
                direction=entry["direction"],
                group=entry["dateGroup"],
                weekdays=entry["weekdays"],
                first=entry["officialFirst"],
                full=entry["officialFullLast"],
                last=entry["officialLast"],
                sha256=entry["imageSha256"],
                url=receipts[key]["url"],
                clock=clocks,
            )
        )
    if len({e["key"] for e in result}) != 78 or overrides:
        raise ValueError("站位或变更未全部展示")
    return dict(asOf=reference["asOf"], panels=result)


def render(assets, output):
    data = build_lookup(assets)
    output.mkdir(parents=True, exist_ok=True)
    template = Path(__file__).with_name("departure_lookup.html").read_text("utf8")
    text = encode(data).decode("utf8").replace("<", r"\u003c")
    (output / "departures.html").write_text(template.replace("__DATA__", text), encoding="utf8", newline="\n")
    with (output / "event_decisions.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "线路",
                "站点",
                "站位",
                "方向",
                "日期组",
                "候选首事件",
                "交路",
                "原底表",
                "站图",
                "App 采用",
                "复核结论",
                "站图 URL",
                "图片 SHA-256",
            ]
        )
        for p in data["panels"]:
            for old, new, active, eid, route in p["clock"]:
                if old == new:
                    continue
                writer.writerow(
                    [
                        p["line"],
                        p["name"],
                        p["node"],
                        p["direction"],
                        p["group"],
                        eid,
                        route,
                        _format(old),
                        _format(new),
                        _format(active),
                        "采用站图" if active == new else "保留较早值并提示",
                        p["url"],
                        p["sha256"],
                    ]
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    render(args.assets, args.output)
