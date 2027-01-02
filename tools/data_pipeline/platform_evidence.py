"""Evidence associated with passenger boardings, kept separate from all timetable clocks."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .line10_loop import PEER
from .minute_review import ASSET as PREVIOUS_ASSET, PIN as PREVIOUS_PIN, REVIEW_DATE as DATE
from .minute_review import network_view as minute_view
from .p0_refresh import digest, encode

WORK = Path("data/staging/p0-line15-2026-12-31")
REPORTS = Path("data/sources/line15_2026-12-31")
BASE = Path("data/releases/beijing-p0-2026-12-31-minutes")
RELEASE = Path("data/releases/beijing-p0-2026-12-31-line15")
ASSET = "platform_evidence.json"
PIN = "7500ff15d6e51de0eb1994bd5793588114222b5a06ea468d78504d0a99d2acaf"
FLAGS = dict(
    schema="metromind.platform_evidence.v1",
    asOf=DATE,
    minuteReferenceSha256=PREVIOUS_PIN,
    peerRevision=PEER,
    serviceMonth=None,
    physicalTripConfirmed=False,
    walkMeasured=False,
    retimed=False,
    trialDefaultEnabled=False,
    productionPromotionAllowed=False,
    routingEligible=False,
)


def _require(document):
    if (
        not isinstance(document, dict)
        or sha256(encode(document)).hexdigest() != PIN
        or any(
            k not in document or type(document[k]) is not type(v) or document[k] != v
            for k, v in FLAGS.items()
        )
    ):
        raise ValueError("站位证据版本或适用范围错误")


def _project(previous, document):
    if (
        previous["productionPromotionAllowed"] is not False
        or previous["routingEligible"] is not False
        or sha256(encode(previous)).hexdigest() != document["previousViewSha256"]
    ):
        raise ValueError("站位证据必须与上一版分钟视图配套使用")
    old = {q["sourceKey"]: q for q in previous["boardingGaps"] if q["lineId"] == "L15"}
    lookup = {r[0]: (p, r) for p in previous["patterns"] if p["lineId"] == "L15" for r in p["runs"]}
    seen = Counter()
    for scope in document["scopes"]:
        gap = old.pop(scope["sourceKey"], None)
        events = scope["events"]
        if (
            not gap
            or sorted(r["firstEventId"] for r in events) != gap["firstEventIds"]
            or scope["dateGroup"] != "双休日"
            or any(scope[k] != gap[k] for k in ("node", "direction", "dateGroup"))
        ):
            raise ValueError("15 号线争议事件与当前站位不符")
        for event in events:
            eid = event["firstEventId"]
            p, r = lookup[eid]
            i = p["nodes"].index(scope["node"])
            if (
                not 0 < i < len(p["nodes"]) - 1
                or p["direction"] != scope["direction"]
                or p["weekdays"] != [6, 7]
                or p["routeNames"] != ["全程车"]
                or p["passing"]
                or p["nodes"][i - 1 : i + 2] != [scope["leftNode"], scope["node"], scope["rightNode"]]
                or r[i + 1 : i + 4] != [event["leftMinute"], event["candidate"], event["rightMinute"]]
            ):
                raise ValueError("邻站时刻或乘车范围已变化")
            seen[eid] += 1
    if old or len(seen) != 96 or any(n != 2 for n in seen.values()):
        raise ValueError("15 号线候选链未逐对核验")
    prior = previous["boardingDisputes"]
    added = []
    for guard in document["firstBoundaries"]:
        eid = guard["firstEventId"]
        p, r = lookup[eid]
        i = p["nodes"].index(guard["node"])
        if (
            p["dateGroup"] != guard["dateGroup"]
            or p["direction"] != guard["direction"]
            or p["weekdays"] != guard["weekdays"]
            or p["routeNames"] != ["马泉营出库车"]
            or r[i + 2] != guard["minute"]
            or i >= p["boardLimit"]
            or i in p["passing"]
            or not any(
                boundary["node"] == guard["node"]
                and boundary["direction"] == guard["direction"]
                and boundary["first"] == guard["publishedFirst"]
                and set(guard["weekdays"]) <= set(boundary["weekdays"])
                for boundary in previous["boundaryReferences"]
            )
        ):
            raise ValueError("首班预警缺少同一站位、日期组或公布边界证据")
        added.append(guard)
    if len(added) != 2 or len({x["firstEventId"] for x in prior + added}) != len(prior) + 2:
        raise ValueError("首班预警遗漏或重复")
    return {**previous, "boardingDisputes": [*prior, *added]}


def apply_evidence(previous, document):
    _require(document)
    current = _project(previous, document)
    reference_walks(current, document)
    return current


def reference_walks(table, document):
    """One explicit opt-in scenario. Do not write or mirror a measured duration."""
    _require(document)
    expected = document["walkTrial"]
    options = expected["directionEstimates"]
    if (
        expected["measured"] is not False
        or expected["defaultEnabled"] is not False
        or {(r["toDirection"], r["seconds"], r["sourceRowId"]) for r in options}
        != {("东北行", 210, 219), ("西南行", 180, 220)}
        or len(options) != 2
    ):
        raise ValueError("试算只允许两条正向参考，禁止反向复制或零秒换乘")
    walks = []
    patched = 0
    for row in table["walks"]:
        if (row["fromNode"], row["toNode"]) != (expected["fromNode"], expected["toNode"]):
            walks.append(row)
            continue
        if (
            row["seconds"] is not None
            or row["basis"] != "unknown"
            or row["kind"] != "out_of_station"
            or row["topologyStatus"] != "official_confirmed"
            or row["directionStatus"] != "official_confirmed"
            or row["sourceRowIds"] != [219, 220]
            or "directionEstimates" in row
        ):
            raise ValueError("荣昌东街的方向、站外换乘或时长状态有变")
        walks.append({**row, "basis": "directional_trial", "directionEstimates": options})
        patched += 1
    if patched != 1:
        raise ValueError("未找到唯一对应的地铁转有轨电车边")
    return walks


def reviewed_view(assets):
    current = minute_view(assets)
    path = assets / ASSET
    if not path.is_file():
        return current
    old = assets / PREVIOUS_ASSET
    if not old.is_file() or digest(old) != PREVIOUS_PIN or digest(path) != PIN:
        raise ValueError("站位证据与分钟复核文件不匹配")
    return apply_evidence(current, json.loads(path.read_bytes()))
