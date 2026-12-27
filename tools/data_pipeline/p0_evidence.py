"""Verify public, non-redistributable timetable sources without publishing raw images.

The human/optical review is an input. This command verifies the local copies,
the reviewed fingerprints and the version comparison. It never updates service
times. --public-only is suitable for a fresh checkout without the private files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from .json5_adapter import parse_line_json5
from .network_timetable import DB, V6_INDEX
from .p0_refresh import ARCHIVE, PENDING, PUBLIC, UPSTREAM, digest, encode, rows
from .service_day import explicit_schedule


def minute_digest(minutes):
    # Never sort an extracted list. Missing, repeated and out-of-order cells matter.
    return hashlib.sha256(json.dumps(minutes, separators=(",", ":")).encode()).hexdigest()


def compare_versions(base, peer):
    common = base.keys() & peer.keys()
    changes = []
    for key in sorted(common):
        a, b = base[key], peer[key]
        if a == b:
            continue
        line, station, direction, group = key
        changes.append(
            dict(
                lineId=line,
                station=station,
                direction=direction,
                dateGroup=group,
                baselineCount=len(a),
                peerCount=len(b),
                baselineSha256=minute_digest(a),
                peerSha256=minute_digest(b),
                onlyBaselineMinutes=sum((Counter(a) - Counter(b)).values()),
                onlyPeerMinutes=sum((Counter(b) - Counter(a)).values()),
            )
        )
    return (
        dict(
            baseline=len(base),
            peer=len(peer),
            aligned=len(common) - len(changes),
            changed=len(changes),
            peerOnly=len(peer.keys() - base.keys()),
            baselineOnly=len(base.keys() - peer.keys()),
            byLine=Counter(row["lineId"] for row in changes),
            commit=UPSTREAM,
            productionPromotionAllowed=False,
        ),
        changes,
    )


def explicit_profiles(line, payload):
    result = {}
    for station, by_direction in payload["timetable"].items():
        name = station.replace("通州北关", "运河商务区")
        # The source disambiguates two station complexes with a line suffix.
        name = re.sub(r"^(大钟寺|木樨地)\(\d+号线\)$", r"\1", name)
        if line == "YZ-T1" and name == "泰和路":
            name = "泰河路"
        for direction, by_group in by_direction.items():
            for day, spec in by_group.items():
                if not isinstance(spec, dict) or "schedule" not in spec:
                    continue
                key = line, name, direction, day
                if key in result:
                    raise ValueError(f"站点别名重复 {key}")
                times = explicit_schedule(spec, payload["train_routes"][direction])
                result[key] = [m for m, _ in times.values()]
    return result


def peer_report(archive):
    with closing(sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        baseline = {
            line: json.loads(raw)
            for line, raw in db.execute("SELECT line_id,payload_json FROM service_candidates")
        }
    base = {}
    for line, payload in baseline.items():
        base.update(explicit_profiles(line, payload))
    peer, lines = {}, set()
    for row in rows(PUBLIC / "peer_versions.jsonl"):
        key, line = row["sourceKey"], row["lineId"]
        file = archive / key
        if (
            not re.fullmatch(r"github/[a-z0-9-]+\.json5", key)
            or row["url"]
            != f"https://raw.githubusercontent.com/Mick235711/Beijing-Subway-Tools/{UPSTREAM}/data/beijing/{file.name}"
            or not file.resolve().is_relative_to(archive.resolve())
            or digest(file) != row["sha256"]
            or line in lines
        ):
            raise ValueError(f"开源版本不符 {key}")
        lines.add(line)
        payload = parse_line_json5(file)
        if payload["name"] != (baseline[line]["name"] if line in baseline else "22号线"):
            raise ValueError(f"线路与源文件不对应 {key}")
        peer.update(explicit_profiles(line, payload))
    if lines != set(baseline) | {"L22"}:
        raise ValueError("开源版本未覆盖预期线路")
    return base, peer


def service_departures(table):
    """Only actual boarding positions, never a loop tail or the station of arrival."""
    result = defaultdict(dict)
    for p in table["patterns"]:
        for i, node in enumerate(p["nodes"][: min(p["boardLimit"], len(p["nodes"]) - 1)]):
            if i in p["passing"]:
                continue
            events = result[node, p["direction"], p["dateGroup"]]
            for row in p["runs"]:
                events[row[0]] = row[i + 2]
    return result


def boarding_gaps(graph, table, photos, base, peer):
    """Flag exact V6 boardings absent from a separately read, fully matching chart.

    Use neither slot-by-slot pairing nor the nearest published minute as a
    replacement departure. The sources may describe different service months.
    """
    nodes = {(n["lineId"], n["name"]): n["id"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    events = service_departures(table)
    for r in photos:
        key = r["lineId"], r["station"], r["direction"], r["dateGroup"]
        if r["status"] != "operator_conflict" or key not in peer or key not in base:
            continue
        node = nodes[key[:2]]
        blocked_base = set(r.get("excludedFromBase", []))
        blocked_peer = set(r.get("excludedFromPeer", []))
        if (
            not blocked_base <= set(base[key])
            or not blocked_peer <= set(peer[key])
            or (blocked_base | blocked_peer).intersection(events[node, *key[2:]].values())
        ):
            raise ValueError(f"通过不停或回库标记与已有上车时刻冲突 {key}")
        before = [m for m in base[key] if m not in blocked_base]
        after = [m for m in peer[key] if m not in blocked_peer]
        if minute_digest(before) != r["referenceSha256"] or minute_digest(after) != r["observedSha256"]:
            continue
        absent = set(before) - set(after)
        flagged = sorted((event, m) for event, m in events[node, *key[2:]].items() if m in absent)
        if flagged:
            yield dict(
                sourceKey=r["key"],
                node=node,
                lineId=key[0],
                direction=key[2],
                dateGroup=key[3],
                firstEventIds=[eid for eid, m in flagged],
                eventMinutesSha256=minute_digest(flagged),
                status="missing_from_matched_poster",
                retimed=False,
            )


def validate_gaps(table, records):
    events = service_departures(table)
    seen = set()
    for r in records:
        ids = r["firstEventIds"]
        key = r["node"], r["direction"], r["dateGroup"]
        clocks = events[key]
        if (
            not ids
            or sorted(set(ids)) != ids
            or not set(ids) <= clocks.keys()
            or r["sourceKey"] in seen
            or r["status"] != "missing_from_matched_poster"
            or r["retimed"] is not False
            or minute_digest([(i, clocks[i]) for i in ids]) != r["eventMinutesSha256"]
        ):
            raise ValueError(f"站图预警未对应原始事件 {key}")
        seen.add(r["sourceKey"])


def verify_inventory(records, archive=None):
    seen = set()
    for r in records:
        key = r["key"]
        if (
            not re.fullmatch(r"images/[A-Za-z0-9_-]+\.jpg", key)
            or key in seen
            or not r["url"].startswith("https://")
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
            or not r["station"]
            or not r["direction"]
            or not r["dateGroup"]
            or not r["method"]
            or r["licenseStatus"] != PENDING
            or datetime.fromisoformat(r["collectedAt"]).tzinfo is None
        ):
            raise ValueError(f"站图索引无效 {key}")
        seen.add(key)
        if archive is not None:
            photo = archive / key
            if (
                not photo.resolve().is_relative_to(archive.resolve())
                or not photo.is_file()
                or digest(photo) != r["sha256"]
            ):
                raise ValueError(f"站图内容与索引不符 {key}")
        if r["status"] not in {
            "sequence_aligned",
            "operator_conflict",
            "review_required",
            "supplemental_panel",
        }:
            raise ValueError(f"未知站图复核状态 {key}")
        if r["status"] == "supplemental_panel":
            if not r.get("linkedPanels") or not r.get("note"):
                raise ValueError(f"附表未指向主表 {key}")
            continue
        for which in ("observed", "reference"):
            if (
                type(r.get(which + "Count")) is not int
                or r[which + "Count"] <= 0
                or not re.fullmatch("[a-f0-9]{64}", r.get(which + "Sha256", ""))
            ):
                raise ValueError(f"缺少时刻指纹 {key}")
        same = r["observedCount"] == r["referenceCount"] and r["observedSha256"] == r["referenceSha256"]
        if same != (r["status"] == "sequence_aligned"):
            raise ValueError(f"站图比对状态与指纹不符 {key}")
        if r["status"] == "operator_conflict" and not r.get("note"):
            raise ValueError(f"冲突未记录核验依据 {key}")
    for r in records:
        if r["key"] in r.get("linkedPanels", []) or set(r.get("linkedPanels", [])) - seen:
            raise ValueError(f"附表不完整 {r['key']}")


def summarize_posters(records):
    def counts(group):
        return dict(sorted(Counter(r["status"] for r in group).items()))

    return dict(
        images=len(records),
        lines=len({r["lineId"] for r in records}),
        providerCounts=Counter(r["provider"] for r in records),
        reviewCounts=counts(records),
        octoberComparison=Counter(
            r["octoberComparison"] for r in records if r["provider"] == "bjsubway"
        ),
        perLine={
            line: counts(r for r in records if r["lineId"] == line)
            for line in sorted({r["lineId"] for r in records})
        },
        productionPromotionAllowed=False,
    )


def short_turn_trace(table, photos):
    """Trace observed L1 fragments. An intermediate clock cannot prove a terminus."""
    if table["inputSha256"][V6_INDEX.name] != digest(V6_INDEX):
        raise ValueError("短交路事件库版本不符")
    with closing(sqlite3.connect(V6_INDEX.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for detail in table["withheldDetails"]:
            if detail["lineId"] != "L1-BT":
                continue
            ids = detail["heldEventIds"]
            for index, event in enumerate(ids):
                station, direction, day, minute = db.execute(
                    "SELECT station,direction,date_group,departure_minute FROM departure_events "
                    "WHERE line_id='L1-BT' AND event_id=?",
                    (event,),
                ).fetchone()
                station = station.replace("木樨地(1号线)", "木樨地")
                (photo,) = [
                    r
                    for r in photos
                    if r["lineId"] == "L1-BT"
                    and r["station"] == station
                    and r["dateGroup"] == day
                    and r["direction"] == direction
                ]
                if (
                    photo["status"] != "sequence_aligned"
                    or day != detail["dateGroup"]
                    or direction != detail["direction"]
                    or (not index and minute != detail["heldFirstMinute"])
                    or (index == len(ids) - 1 and minute != detail["heldLastMinute"])
                ):
                    raise ValueError(f"短交路站图或端点变化 {event}")
                yield dict(
                    firstEventId=ids[0],
                    eventId=event,
                    station=station,
                    direction=direction,
                    dateGroup=day,
                    clockFingerprint=minute_digest([event, minute]),
                    sourceKey=photo["key"],
                    sourceImageSha256=photo["sha256"],
                    operatorTripId=None,
                    passengerBoarding=None,
                )


def run(archive=ARCHIVE, output=PUBLIC, public_only=False, assets=Path("apps/mobile/assets")):
    photos = rows(PUBLIC / "poster_inventory.jsonl")
    verify_inventory(photos, None if public_only else archive)
    checked = {s["key"]: s for s in rows(PUBLIC / "receipts.jsonl")}
    for r in photos:
        if r["key"] in checked and (
            r["sha256"] != checked[r["key"]]["sha256"] or r["url"] != checked[r["key"]]["url"]
        ):
            raise ValueError(f"复核清单与打包原图不同 {r['key']}")
    summary = summarize_posters(photos)
    if public_only:
        if summary != json.loads((PUBLIC / "poster_summary.json").read_bytes()):
            raise ValueError("站图统计过期")
        return summary
    previous = {r["source_url"]: r["source_image_sha256"] for r in rows(archive / "october_archive")}
    for r in photos:
        if r["provider"] != "bjsubway":
            continue
        old = previous.get(unquote(r["url"]))
        expected = (
            "no_previous_url" if not old else "same_image" if old == r["sha256"] else "changed_image"
        )
        if expected != r["octoberComparison"]:
            raise ValueError(f"历史站图归类不符 {r['key']}")
    base, later = peer_report(archive)
    peer, changes = compare_versions(base, later)
    graph = json.loads((assets / "beijing_route_candidate.json").read_bytes())
    table = json.loads((assets / "network_timetable.json").read_bytes())
    gaps = list(boarding_gaps(graph, table, photos, base, later))
    validate_gaps(table, gaps)
    peer.update(warningGroups=len(gaps), warnedBoardings=sum(len(g["firstEventIds"]) for g in gaps))
    output.mkdir(parents=True, exist_ok=True)
    (output / "short_turn_events.jsonl").write_bytes(
        b"".join(map(encode, short_turn_trace(table, photos)))
    )
    (output / "boarding_gaps.jsonl").write_bytes(b"".join(map(encode, gaps)))
    (output / "peer_differences.jsonl").write_bytes(b"".join(map(encode, changes)))
    for name, data in [("peer", peer), ("poster", summary)]:
        (output / (name + "_summary.json")).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8", newline="\n"
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--output", type=Path, default=PUBLIC)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--public-only", action="store_true")
    args = parser.parse_args()
    print(run(args.archive, args.output, args.public_only, args.assets)["reviewCounts"])
