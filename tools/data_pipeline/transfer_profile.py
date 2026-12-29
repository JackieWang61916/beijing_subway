"""Optional dated walking estimates for Beijing. Official passage limits always win."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .json5_adapter import parse_json5
from .line10_loop import DATE, DAYS, PEER, RAW
from .p0_refresh import ARCHIVE, encode, digest

ASSET = "network_transfer_reference.json"
REPORTS = Path("data/sources/network_2026-12-29")
PIN = "61f28428b035ed1b29f22e4f66e4340cdc1e6688b6bbfd2c47d7dd7bf5a1115b"
REVISION = "0916b740fde17ad9b9acbaf7b449c62e8ff3260f"
FLAGS = dict(
    schema="metromind.transfer_reference.v1",
    asOf=DATE,
    measured=False,
    defaultEnabled=False,
    routingEligible=False,
    productionPromotionAllowed=False,
    sourceId="beijing_subway_tools_transfers_20261229",
    peerCommit=PEER,
    sourceRevision=REVISION,
    serviceMonth=None,
    licenseStatus="MIT_upstream_third_party_rights_pending_review",
    sourceSha256="d1d73437ed30ac5a45d5d6cf1e591e42d70ec0976c3763cbbb1c22a3d84f3186",
)


def _clock(value):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError(f"无效的通道时钟 {value}")
    return 60 * int(value[:2]) + int(value[3:])


def intervals(data):
    """Convert a source's inclusive end minute to an exclusive internal boundary."""
    result = []
    for row in data:
        if set(row) - {"date_group", "start", "end"} or (
            "date_group" in row and row["date_group"] not in DAYS
        ):
            raise ValueError("未核实的换乘时间或日期组")
        days = DAYS[row["date_group"]] if "date_group" in row else list(range(1, 8))
        start = _clock(row["start"]) if "start" in row else 0
        end = _clock(row["end"]) + 1 if "end" in row else 2880
        if start >= end or any(
            (set(days) & set(q["weekdays"])) and start < q["endMinute"] and end > q["startMinute"]
            for q in result
        ):
            raise ValueError("换乘开放区间重叠或倒序")
        result.append(dict(weekdays=days, startMinute=start, endMinute=end))
    if not result:
        raise ValueError("分时条件缺失")
    return result


def _seconds(row):
    value = 60 * row["minutes"]
    if value <= 0 or int(value) != value:
        raise ValueError("换乘估值不合法")
    return int(value)


def compile_profile(graph, table, raw=RAW, prior=ARCHIVE):
    source = raw / "sources/github/metadata.json5"
    old = prior / "github/metadata.json5"
    if (
        digest(source) != FLAGS["sourceSha256"]
        or digest(old) != "2285d9a478fb395c785de01b3b804e93455a61f7fe35976b79d19aec8cafb611"
    ):
        raise ValueError("换乘来源发生变化，需重新核验")
    a, b = parse_json5(old)["transfers"], parse_json5(source)["transfers"]
    if {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)} != {"红庙", "管庄"}:
        raise ValueError("方向修订范围变化")
    names = {s["id"]: s["name"] for s in graph["nodes"]}
    evidence = {(e["from"], e["to"]): e["evidence"] for e in graph["transferEdges"]}
    entries = []
    for w in table["walks"]:
        u, v = w["fromNode"], w["toNode"]
        station = names[u]
        edit = dict(fromNode=u, toNode=v, station=station, baseSeconds=w["seconds"])
        special = [
            q
            for q in evidence[u, v]
            if q.get("payload", {}).get("apply_time") and q.get("sourceType") == "github_candidate"
        ]
        if special:
            (item,) = special
            r = item["payload"]
            if (
                r not in b[station]
                or r not in a[station]
                or "from_direction" in r
                or "to_direction" in r
                or w.get("directionEstimates")
                or w["kind"] != "in_station"
                or not 0 < _seconds(r) < w["seconds"]
                or names[v] != station
            ):
                raise ValueError(f"分时换乘行与当前方向不符 {station}")
            edit.update(
                kind="time_limited",
                seconds=_seconds(r),
                sourceRowId=item["sourceRowId"],
                intervals=intervals(r["apply_time"]),
                reverse=False,
            )
        elif station in ("红庙", "管庄") and "L22" in (u.split(":")[0], v.split(":")[0]):
            reverse = u.startswith("L22:")
            override = b[station]
            if (
                w["seconds"] != 240
                or names[v] != station
                or w["topologyStatus"] != "official_confirmed"
                or any(r["to"] != "22号线" for r in override)
            ):
                raise ValueError("22 号线换乘站位变化")
            edit.update(kind="direction_revision", reverse=reverse)
            # Source IDs are scoped to this reference and do not shadow the original walk rows.
            if station == "管庄":
                if [r.get("to_direction") for r in override] != ["西行", "东行"]:
                    raise ValueError("管庄站台方向范围变化")
                attr = "fromDirection" if reverse else "toDirection"
                edit.update(
                    seconds=max(map(_seconds, override)),
                    sourceRowId=22102,
                    directionEstimates=[
                        {attr: r["to_direction"], "seconds": _seconds(r), "sourceRowId": 22101 + i}
                        for i, r in enumerate(override)
                    ],
                )
            else:
                (r,) = override
                if set(r) != {"from", "to", "minutes"} or r["from"] != "14号线":
                    raise ValueError("红庙方向修订不符合审核范围")
                edit.update(seconds=_seconds(r), sourceRowId=22103)
        else:
            continue
        entries.append(edit)
    doc = dict(**FLAGS, baseTimetableSha256=hashlib.sha256(encode(table)).hexdigest(), entries=entries)
    if len(entries) != 14 or sum(x["kind"] == "time_limited" for x in entries) != 10:
        raise ValueError("换乘估值方向覆盖不完整")
    return doc


def validate_reference(table, doc):
    if (
        any(k not in doc or type(doc[k]) is not type(v) or doc[k] != v for k, v in FLAGS.items())
        or doc["baseTimetableSha256"] != hashlib.sha256(encode(table)).hexdigest()
        or hashlib.sha256(encode(doc)).hexdigest() != PIN
    ):
        raise ValueError("换乘估值、时刻底表或来源版本不符")
    for day in (1, 5, 6, 7):
        expand_walks(table, doc, day)


def expand_walks(table, profile, day):
    """Return ordinary directed walks plus the optional shortcut where open.

    Keep the regular option available. A passenger who arrives before a
    shortcut opens can either start walking now or wait for it to open.
    """
    if day not in range(1, 8):
        raise ValueError("星期超出范围")
    updates = {(e["fromNode"], e["toNode"]): e for e in profile["entries"]}
    if len(updates) != len(profile["entries"]):
        raise ValueError("换乘方向重复")
    result = []
    for w in table["walks"]:
        e = updates.pop((w["fromNode"], w["toNode"]), None)
        if e is None:
            result.append(w)
            continue
        if w["seconds"] is None or e["baseSeconds"] != w["seconds"] or e["seconds"] <= 0:
            raise ValueError("不能替换未知步行或错误的换乘记录")
        extra = {**w, "seconds": e["seconds"], "sourceRowId": e["sourceRowId"]}
        if e["kind"] == "time_limited":
            result.append(w)
            windows = []
            for limit in e["intervals"]:
                if day not in limit["weekdays"]:
                    continue
                for win in w.get("entryWindows", [{}]):
                    start = max(limit["startMinute"], win.get("startMinute", 0))
                    end = min(limit["endMinute"], win.get("endMinute", 2880))
                    if start < end:
                        windows.append({**win, "startMinute": start, "endMinute": end})
            if not windows:
                continue
            extra.update(entryWindows=windows, basis="time_limited_estimate")
        elif e["kind"] == "direction_revision":
            extra.pop("directionEstimates", None)
            if "directionEstimates" in e:
                extra["directionEstimates"] = e["directionEstimates"]
            extra["basis"] = "updated_reverse_estimate" if e["reverse"] else "updated_estimate"
        else:
            raise ValueError("换乘类型超出复核范围")
        result.append(extra)
    if updates:
        raise ValueError("估值没有匹配的有向换乘")
    return result


def write_profile(assets, raw=RAW, output=REPORTS, prior=ARCHIVE):
    table = json.loads((assets / "network_timetable.json").read_bytes())
    graph = json.loads((assets / "beijing_route_candidate.json").read_bytes())
    doc = compile_profile(graph, table, raw, prior)
    validate_reference(table, doc)
    output.mkdir(parents=True, exist_ok=True)
    receipts = []
    archive = raw / "network-sources"
    for path in [
        prior / "github/metadata.json5",
        raw / "sources/github/metadata.json5",
        *(
            archive / p
            for p in (
                "docs/specification.md",
                "docs/schema/metadata.schema.json5",
                "src/city/date_group.py",
                "src/city/transfer.py",
                "meta-recent.json",
                "revision.json",
                "README.md",
            )
        ),
    ]:
        meta = json.loads(path.with_name(path.name + ".meta").read_bytes())
        if meta["sha256"] != digest(path):
            raise ValueError("来源原文校验失败")
        receipts.append(
            dict(
                key=meta.get("key", "baseline/metadata.json5"),
                url=meta["url"],
                sha256=meta["sha256"],
                collectedAt=meta["collectedAt"],
                bytes=path.stat().st_size,
                licenseStatus=(
                    FLAGS["licenseStatus"] if "api.github.com" not in meta["url"] else "public_reference_only"
                ),
            )
        )
    (raw / ASSET).write_bytes(encode(doc))
    report = {
        **FLAGS,
        "profileSha256": PIN,
        "timeLimitedDirectedUpdates": 10,
        "line22DirectedUpdates": 4,
        "unchangedUnknowns": sum(w["seconds"] is None for w in table["walks"]),
        "allDirectedTransfers": len(table["walks"]),
        "intervals": sum(len(e.get("intervals", [])) for e in doc["entries"]),
    }
    (output / "transfer_estimates.jsonl").write_bytes(b"".join(map(encode, doc["entries"])))
    (output / "receipts.jsonl").write_bytes(b"".join(map(encode, receipts)))
    (output / "summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    return report


if __name__ == "__main__":
    print(write_profile(Path("apps/mobile/assets")))
