"""Compile the offline reader and two review sheets without original operator images."""

import argparse
import csv
from pathlib import Path

from .line15_sources import verify_public
from .minute_lookup import assemble as baseline
from .minute_sources import load, _sha
from .p0_refresh import encode, rows
from .p0_report import _format
from .platform_evidence import ASSET, PIN, REPORTS, RELEASE, reviewed_view


def bind(columns, events, first):
    """Attach proof to a station plus run, never the whole run or a matching minute."""

    def keys(items):
        entries = {(q["node"], q["firstEventId"]): q for q in items}
        if len(entries) != len(items):
            raise ValueError("证据包含重复事件")
        return entries

    disputed, early = keys(events), keys(first)
    for c in columns:
        if c["lineId"] != "L15":
            continue
        for row in c["times"]:
            t, eid = row[:2]
            key = c["node"], eid
            q = disputed.pop(key, None) or early.pop(key, None)
            if q is None:
                continue
            if (
                c["direction"] != q["direction"]
                or c["group"] != q["dateGroup"]
                or c["days"] != q["weekdays"]
                or q["sourceKey"] not in c["sourceKeys"]
                or q["retimed"] is not False
            ):
                raise ValueError("站位证据与日期或方向不一致")
            if "publishedFirst" in q:
                if row[3] or t != q["minute"] or t != c["times"][0][0]:
                    raise ValueError("首班证据与候选冲突")
                row[3] = q["message"]
                c["firstConflict"] = [q["publishedFirst"], t]
            else:
                if (
                    not row[3]
                    or q["station"] != c["station"]
                    or t != q["candidate"]
                    or q["observedDeparture"] is not None
                ):
                    raise ValueError("争议分钟或状态不符")
                c.setdefault("proof", {})[str(eid)] = [
                    q["previousStation"],
                    q["leftMinute"],
                    q["betweenPrinted"],
                    q["rightMinute"],
                    q["nextStation"],
                ]
    if disputed or early:
        raise ValueError("发车表缺少待核事件")


def assemble(assets):
    verify_public()
    if _sha(reviewed_view(assets)) != load(REPORTS / "summary.json")["reviewedViewSha256"]:
        raise ValueError("时刻与站位证据不属于同一版本")
    data = baseline(assets)
    doc = load(assets / ASSET)
    bind(data["columns"], rows(REPORTS / "event_evidence.jsonl"), doc["firstBoundaries"])
    data.update(minuteReference=data["reference"], reference=PIN, hasStationProof=True)
    return data


def export_review(folder):
    folder.mkdir(exist_ok=True, parents=True)
    links = {q["key"]: q["url"] for q in rows(REPORTS / "receipts.jsonl")}
    with (folder / "event_decisions.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "车站",
                "方向",
                "日期组",
                "首事件",
                "前站",
                "前站分钟",
                "候选发车",
                "邻站之间的站图分钟",
                "后站",
                "后站分钟",
                "已确认真实发车",
                "处理",
                "站图 URL",
                "站图 SHA-256",
            ]
        )
        for q in rows(REPORTS / "event_evidence.jsonl"):
            w.writerow(
                [
                    q["station"],
                    q["direction"],
                    q["dateGroup"],
                    q["firstEventId"],
                    q["previousStation"],
                    _format(q["leftMinute"]),
                    _format(q["candidate"]),
                    "、".join(map(_format, q["betweenPrinted"])),
                    q["nextStation"],
                    _format(q["rightMinute"]),
                    q["observedDeparture"],
                    (
                        "保留候选并预警，不能确认同车"
                        if q["betweenPrinted"]
                        else "保留候选并预警，站图无对应时刻"
                    ),
                    links[q["sourceKey"]],
                    q["imageSha256"],
                ]
            )
    with (folder / "walking_comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "换乘站",
                "前站",
                "后站",
                "到站方向",
                "离站方向",
                "换乘方式",
                "规划累计差（秒）",
                "可选正向估值（秒）",
                "已核实步行秒数",
                "默认假设（秒）",
                "适用范围",
                "开源参考 URL",
            ]
        )
        for q in rows(REPORTS / "transfer_directions.jsonl"):
            w.writerow(
                [
                    q["station"],
                    q["origin"],
                    q["destination"],
                    q["fromDirection"],
                    q["toDirection"],
                    "出站经天桥、重新进站" if q["requiresExit"] else "站内同台",
                    q["plannerGapSeconds"],
                    q["estimateSeconds"],
                    q["seconds"],
                    300,
                    "仅手动启用，未经实测" if q["estimateSeconds"] else "仅使用手动假设",
                    links["git/current/metadata.json5"],
                ]
            )


def render(assets, folder):
    data = assemble(assets)
    export_review(folder)
    source = Path(__file__).with_name("minute_lookup.html").read_text("utf8")
    payload = encode(data).decode("utf8").replace("<", r"\u003c")
    (folder / "departures.html").write_text(
        source.replace("__DATA__", payload), encoding="utf8", newline="\n"
    )
    print(len(data["columns"]), sum(len(c.get("proof", {})) for c in data["columns"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--release", default=RELEASE, type=Path)
    folder = cli.parse_args().release
    render(folder / "assets", folder)
