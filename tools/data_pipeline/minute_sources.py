"""Replay independent December observations and pinned prior/current departure columns.

Only hashes, scoped observations and decisions leave the local source archive.
The collection date is never used to infer a service month.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from .json5_adapter import parse_line_json5
from .line10_evidence import API, GIT, HISTORY, UPSTREAM, _blob
from .line10_loop import ARCHIVE_COMMIT, DATE, DAYS, PEER
from .minute_review import (
    ASSET,
    FLAGS,
    PIN,
    REPORTS,
    WORK,
    FINAL_WORK,
    REVIEW_DATE,
    _edited_patterns,
    _project,
    align_departures,
    previous_view,
    review_loop,
)
from .official_crosscheck import published_boundaries
from .p0_evidence import minute_digest, service_departures
from .p0_refresh import ARCHIVE, PENDING, PUBLIC, digest, encode, rows
from .service_day import explicit_schedule

OLD = "629ce448f5b749e6d7e318af3cb57ec705a4402e"
SCOPES = {
    "L2": 72,
    "CP": 76,
    "L9": 24,
    "FS": 24,
    "L1-BT": 6,
    "L6": 5,
    "L15": 5,
    "L16": 5,
    "L4-DX": 11,
    "L13": 12,
    "YZ": 8,
    "YF": 2,
}
HOSTS = {
    "www.bjsubway.com",
    "eos-beijing-2.cmecloud.cn",
    "map.bjsubway.com",
    "www.mtr.bj.cn",
    "cdnwww.mtr.bj.cn",
    "www.bjmoa.cn",
    "www.bii.com.cn",
    "api.github.com",
    "raw.githubusercontent.com",
    "jtw.beijing.gov.cn",
    "kfqgw.beijing.gov.cn",
    "www.beijing.gov.cn",
    "jtgl.beijing.gov.cn",
    "zdb.beijing.gov.cn",
}
FILES = {
    "panels": "panels.jsonl",
    "stations": "station_evidence.jsonl",
    "decisions": "decisions.jsonl",
    "through": "through_checks.jsonl",
    "seams": "line2_seams.jsonl",
    "receipts": "receipts.jsonl",
    "versions": "upstream_revisions.jsonl",
    "turnback_receipts": "line4_receipts.jsonl",
    "coverage": "boarding_coverage.jsonl",
    "unmatched": "unmatched_boardings.jsonl",
}


def load(path):
    return json.loads(path.read_bytes())


def _sha(obj):
    return sha256(encode(obj)).hexdigest()


def _jsonl(items):
    return b"".join(map(encode, items))


def _receipts(root):
    output = {}
    for file in sorted(root.rglob("*.meta")):
        path = file.with_suffix("")
        key = path.relative_to(root).as_posix()
        if key.startswith(("gh/old-tree", "gh/l8-", "walk-probes/")):
            continue
        record = load(file)
        url = urlsplit(record["url"])
        if (
            key != record["key"]
            or key in output
            or not path.resolve().is_relative_to(root.resolve())
            or digest(path) != record["sha256"]
            or path.stat().st_size != record["bytes"]
            or url.scheme != "https"
            or url.hostname not in HOSTS
            or not record["collectedAt"].startswith(DATE)
            or datetime.fromisoformat(record["collectedAt"]).tzinfo is None
        ):
            raise ValueError(f"原始文件指纹、日期或网址不符 {key}")
        gh = url.hostname in ("raw.githubusercontent.com", "api.github.com")
        project = UPSTREAM if UPSTREAM in record["url"] else HISTORY
        provider = project if gh else url.hostname
        record.update(
            provider=provider,
            licenseStatus=(
                "MIT_upstream_third_party_rights_pending_review"
                if gh and project == UPSTREAM and path.suffix in (".json5", ".py")
                else PENDING
            ),
        )
        output[key] = record
    for api in ("lineStations", "getTimeinfos"):
        if output[f"official/{api}.json"]["url"] != API + api:
            raise ValueError("运营方接口不符")
    return output


def _git(root, rec):
    # Two independent snapshots. The October archive is only a historical comparison.
    for tag, project, version in (("bst", UPSTREAM, PEER), ("mn", HISTORY, ARCHIVE_COMMIT)):
        key = f"gh/{tag}-tree.json"
        tree = load(root / key)
        if (
            tree["truncated"]
            or tree["sha"] != version
            or load(root / f"gh/{tag}-history.json")[0]["sha"] != version
            or rec[key]["url"]
            != f"https://api.github.com/repos/{project}/git/trees/{version}?recursive=1"
        ):
            raise ValueError("GitHub 文件树不完整或版本不符")
        blobs = {x["path"]: x["sha"] for x in tree["tree"] if x["type"] == "blob"}
        prefix = f"{GIT}{project}/{version}/"
        for k, r in rec.items():
            if not r["url"].startswith(prefix):
                continue
            relative = unquote(r["url"][len(prefix) :])
            if blobs.get(relative) != _blob(root / k):
                raise ValueError(f"GitHub 原始对象不符 {k}")
            if k.startswith("gh/october/") and not relative.startswith("data/2026/2026-10/raw/"):
                raise ValueError("历史图目录不符")
    names = {r["lineId"]: Path(r["sourceKey"]).name for r in rows(PUBLIC / "peer_versions.jsonl")}
    versions = []
    for lid in sorted(set(SCOPES) | {"YZ-T1"}):
        name = names[lid]
        current, old = "gh/" + name, f"gh/versions/{OLD[:8]}-{name}"
        history = load(root / f"gh/{lid}-versions.json")
        entries = {q["sha"]: q["commit"] for q in history}
        records = []
        for k in sorted(rec):
            if k not in {current, old} and not (
                k.startswith("gh/versions/") and k.endswith("-" + name)
            ):
                continue
            commit = rec[k]["url"].split("/")[5]
            if (
                rec[k]["url"] != f"{GIT}{UPSTREAM}/{commit}/data/beijing/{name}"
                or (k == current and commit != PEER)
                or (k == old and commit != OLD)
                or (
                    k not in {current, old}
                    and (commit not in entries or not k.endswith(commit[:8] + "-" + name))
                )
            ):
                raise ValueError(f"上游交路文件与提交不符 {k}")
            records.append(
                dict(
                    key=k,
                    sha256=rec[k]["sha256"],
                    revision=commit,
                    committedAt=entries.get(commit, {}).get("committer", {}).get("date"),
                )
            )
        if not {old, current} <= {r["key"] for r in records}:
            raise ValueError("缺少一端快照")
        if not any(
            r["revision"] == history[0]["sha"] and r["sha256"] == rec[current]["sha256"]
            for r in records
        ):
            raise ValueError(f"文件末次修改与当前文件不符 {name}")
        match = re.search(r"数据截止\s*([0-9/-]+)", (root / current).read_text(encoding="utf8")[:128])
        versions.append(
            dict(
                lineId=lid,
                oldKey=old,
                peerKey=current,
                lastFileCommit=history[0]["sha"],
                declaredCutoff=match.group(1) if match else None,
                serviceMonth=None,
                revisions=records,
            )
        )
    return versions


def _links(root, rec, images):
    details = {}
    mtr = []
    for k in rec:
        if k.startswith("detail/"):
            if rec[k]["url"] != API + "getStationDetail?accLocation=" + Path(k).stem:
                raise ValueError("站点详情地址不符")
            for item in load(root / k)["data"]["station"]["trainSchedules"] or []:
                details.setdefault(item["id"], (k, item))
        elif k.startswith("mtr-stations/"):
            mtr.append((k, (root / k).read_bytes()))
    links = {}
    for k, q in images.items():
        if (
            q["url"] != rec[k]["url"]
            or q["sha256"] != rec[k]["sha256"]
            or not set(q.get("linkedPanels", [])) <= images.keys()
        ):
            raise ValueError(f"站图内容变化或附图缺失，需要重新读图 {k}")
        if q["provider"] == "bjsubway":
            doc, item = details[Path(k).stem]
            if unquote(q["url"]) != item["imagePath"] or q["station"] not in item["stationNameCn"]:
                raise ValueError(f"站图未与车站关联 {k}")
            archived = "gh/october/" + Path(k).name
            if (
                rec[archived]["sha256"] != q["octoberSha256"]
                or not rec[archived]["url"].startswith(f"{GIT}{HISTORY}/{ARCHIVE_COMMIT}/")
                or unquote(rec[archived]["url"].split("/")[-1]) != unquote(q["url"].split("/")[-1])
            ):
                raise ValueError(f"10 月图未与现行图同名对应 {k}")
        else:
            name = q["url"].split("/")[-1].encode()
            archived = None
            if q["provider"] == "mtr":
                (doc,) = [f for f, html in mtr if name in html]
                archived = "gh/october/line-" + ("4" if q["lineId"] == "L4-DX" else "16") + ".html"
            else:
                doc = "moa/stations-24.html"
                if name not in (root / doc).read_bytes():
                    raise ValueError("燕房线站图未出现在运营方入口")
        links[k] = doc, archived
    return links


def _norm(s):
    return re.sub(r"^(大钟寺|木樨地)\(\d+号线\)$", r"\1", s).replace("通州北关", "运河商务区")


def _column(q, data, side):
    dr, st, dy = q["direction"], q["station"], q["dateGroup"]
    (station,) = [n for n in data["timetable"] if _norm(n) == st]
    rules = data["train_routes"][dr]
    raw = explicit_schedule(data["timetable"][station][dr][dy], rules)
    excluded = set(q.get("excludedFrom" + side, []))
    found = set()
    chart, passenger = [], []
    for minute, roles in raw.values():
        event = minute, list(roles)
        terminal = any(
            role == st + "回库车" or _norm(rules[role].get("ends_with", "")) == st for role in roles
        )
        if minute in excluded:
            if not terminal and not any(rules[r].get("skip_timetable") for r in roles):
                raise ValueError(f"无通过不停或回库依据 {q['key']}")
            found.add(minute)
            continue
        if not terminal:
            passenger.append(event)
        if q["scope"] == "through_posted_on_fangshan" and "房-9跨线车" in roles:
            if q["lineId"] == "FS":
                chart.append(event)
            continue
        # Some charts include arrivals that cannot be used for boarding. Only
        # remove a terminal from the *chart* where it is absent on the poster.
        if terminal and q["key"] in {
            "images/1016.jpg",
            "images/1215.jpg",
            "images/258.jpg",
            "images/1555.jpg",
            "images/1556.jpg",
            "images/1723.jpg",
            "images/319.jpg",
            "images/730.jpg",
        }:
            continue
        chart.append(event)
    if found != excluded:
        raise ValueError("待排除时刻没有对应的原始标记")
    if q["key"] == "images/m24-31.jpg" and side == "Peer":
        if [e[0] for e in chart[-2:]] != [1339, 1350]:
            raise ValueError("阎村东双休日边界有变化")
        chart = chart[:-1]
    field = "reference" if side == "Base" else "observed"
    if minute_digest([m for m, _ in chart]) != q[field + "Sha256"] or len(chart) != q[field + "Count"]:
        raise ValueError(
            f"核验后整列发车分钟与站图不符 {q['key']} {side} {len(chart)} / {q[field+'Count']}"
        )
    return passenger, chart


def _labels(images, links, rec, versions, root, parser):
    panels, cols, by_stop = [], {}, {}
    for version in versions:
        lid = version["lineId"]
        if lid not in SCOPES:
            continue
        first, peer = [parser(root / version[k]) for k in ("oldKey", "peerKey")]
        version.update(oldParsedSha256=_sha(first), peerParsedSha256=_sha(peer))
        for k in sorted(images):
            q = images[k]
            if q["lineId"] != lid:
                continue
            url_key, archive_key = links[k]
            a = rec[archive_key] if archive_key else {}
            row = {
                field: q[field] for field in ("lineId", "station", "direction", "dateGroup", "provider")
            }
            row.update(
                sourceKey=k,
                imageSha256=q["sha256"],
                detailKey=url_key,
                archiveKey=archive_key,
                historicalType=(
                    "october_image"
                    if q["provider"] == "bjsubway"
                    else "october_line_page" if archive_key else "not_archived"
                ),
                historySameImage=(
                    a.get("sha256") == q["sha256"] if q["provider"] == "bjsubway" else None
                ),
                oldKey=version["oldKey"],
                peerKey=version["peerKey"],
                linkedPanels=q.get("linkedPanels", []),
                previousStatus=q["status"],
                evidenceMonth="2026-12",
                serviceMonth=None,
            )
            if q["status"] != "supplemental_panel":
                cols[k] = _column(q, first, "Base"), _column(q, peer, "Peer")
                (before, old_chart), (after, chart) = cols[k]
                match = (q["lineId"], q["station"], q["direction"], q["dateGroup"])
                if match in by_stop:
                    raise ValueError("重复方向图")
                by_stop[match] = k
                row.update(
                    printedCount=len(chart),
                    oldCount=len(old_chart),
                    printedSha256=q["observedSha256"],
                    oldMinutesSha256=q["referenceSha256"],
                    excludesFromOld=q.get("excludedFromBase", []),
                    excludesFromPeer=q.get("excludedFromPeer", []),
                    oldPassengerCount=len(before),
                    peerPassengerCount=len(after),
                    scope=q["scope"],
                    peerAligned=k != "images/m24-31.jpg",
                )
            panels.append(row)
    return sorted(panels, key=lambda r: r["sourceKey"]), cols, by_stop


def _bounds(q, official, measured, index, names):
    # Only these changing service boundaries have independent summary fields.
    line, origin, dr, day = (q[k] for k in ("lineId", "station", "direction", "dateGroup"))
    if (line, origin) not in {("CP", "昌平西山口"), ("L13", "西直门"), ("L2", "西直门")}:
        return {}
    published = official[line, origin, dr]
    result = {measured[0][1]: ("first", published["officialFirst"])}
    if line != "L2":
        for dest, m in [(published["fullTo"], published["officialFullLast"]), *published["short"]]:
            last = max(
                (clock, eid)
                for clock, eid, _ in measured
                if names[index[line, dr, day, eid][0]["nodes"][-1]] == dest
            )
            result[last[1]] = ("full_last" if dest == published["fullTo"] else "short_last", m)
    return result


def _neighbor(stop, row, pos, names, by_stop, cols, key):
    others = []
    for j in (pos - 1, pos + 1):
        if j < 0:
            continue
        station = names[stop["nodes"][j]]
        info = (stop["lineId"], station, stop["direction"], stop["dateGroup"])
        # Guogongzhuang has a common time at the line change. Verify the
        # onward departure on the Fangshan poster, not a fabricated arrival.
        if key == "images/856.jpg" and station == "郭公庄" and j == len(stop["nodes"]) - 1:
            info = ("FS", station, "出城", "工作日")
        adjacent = by_stop[info]
        matches = [roles for m, roles in cols[adjacent][1][1] if m == row[j + 2]]
        if len(matches) != 1 or ("房-9跨线车" in stop["routeNames"] and matches[0] != ["房-9跨线车"]):
            raise ValueError(f"缺相邻站证据或跨线标记 {adjacent}")
        others.append(adjacent)
    return others


def _review(previous, rec, panels, cols, by_stop, official, names, readings):
    runs = {
        (p["lineId"], p["direction"], p["dateGroup"], r[0]): (p, r)
        for p in previous["patterns"]
        for r in p["runs"]
    }
    boards = service_departures(previous)
    catalog = {r["sourceKey"]: r for r in panels}
    observations = {r["sourceKey"]: r for r in readings}
    if len(observations) != len(readings) or observations.keys() != {
        q["sourceKey"] for q in previous["boardingGaps"]
    }:
        raise ValueError("读图记录未覆盖全部原始争议")
    scopes, decisions = [], []
    for gap in previous["boardingGaps"]:
        key, node, dr, day = (gap[k] for k in ("sourceKey", "node", "direction", "dateGroup"))
        panel = catalog[key]
        line = panel["lineId"]
        mark = observations[key]
        if (
            panel["station"] != names[node]
            or (panel["direction"], panel["dateGroup"]) != (dr, day)
            or panel["imageSha256"] != mark["imageSha256"]
            or mark["checkedOn"] != DATE
            or mark["method"] != "visual_row_review"
        ):
            raise ValueError("独立读图未与方向、日期组和图片指纹匹配")
        scope = dict(
            lineId=line,
            node=node,
            station=names[node],
            direction=dr,
            dateGroup=day,
            weekdays=DAYS[day],
            sourceKey=key,
            imageSha256=panel["imageSha256"],
            linkedPanels=panel["linkedPanels"],
            peerSha256=rec[panel["peerKey"]]["sha256"],
        )
        events = sorted(
            (m, e, runs[line, dr, day, e][0]["routeNames"]) for e, m in boards[node, dr, day].items()
        )
        (before, _), (after, _) = cols[key]
        if [r[0] for r in events] != [r[0] for r in before] and line != "L13":
            raise ValueError(f"旧表可乘时刻不符 {key}")
        bounds = _bounds(panel, official, events, runs, names)
        changes = align_departures(
            events, before, after, gap["firstEventIds"], mark["observations"], bounds
        )
        for edit in changes:
            p, r = runs[line, dr, day, edit["firstEventId"]]
            i = p["nodes"].index(node, 0, p["boardLimit"])
            edit["adjacentKeys"] = _neighbor(p, r, i, names, by_stop, cols, key)
            edit["nextNode"] = p["nodes"][i + 1]
            edit["terminalNode"] = p["nodes"][-1] if not r[1] else None
            edit["position"] = i
            if (
                (i > 0 and r[i + 1] >= edit["posted"])
                or edit["posted"] >= r[i + 3]
                or i in p["passing"]
                or p["weekdays"] != DAYS[day]
            ):
                raise ValueError("新发车时间或停站范围不成立")
            decisions.append(
                dict(
                    **scope,
                    **edit,
                    physicalTripConfirmed=False,
                    serviceMonth=None,
                    clockBasis="posted_departure",
                    timePrecision="minute",
                    checkedOn=DATE,
                    retimed=False,
                    detailKey=panel["detailKey"],
                    oldKey=panel["oldKey"],
                    peerKey=panel["peerKey"],
                    archiveKey=panel["archiveKey"],
                )
            )
        scopes.append(dict(**scope, decisions=changes))
    return scopes, decisions


def _connections(previous, decisions):
    approved = {
        d["sourceKey"]: d
        for d in decisions
        if d["lineId"] == "L9" and d["disposition"] == "use_departure"
    }
    connections = []
    for held in previous["withheldThroughServices"]:
        (conflict,) = held["conflicts"]
        change = approved.pop(conflict["sourceKey"])
        if (
            change["previous"] != conflict["candidateMinute"]
            or change["posted"] != conflict["chartMinute"]
            or change["firstEventId"] != held["firstEventId"]
            or change["node"] != conflict["node"]
        ):
            raise ValueError("跨线争议未与发车分钟一一对应")
        connections.append(
            dict(
                firstEventId=held["firstEventId"],
                nextEventId=held["nextEventId"],
                seamMinute=held["seamMinute"],
                conflictEventId=conflict["eventId"],
                node=change["node"],
                sourceKey=change["sourceKey"],
                posted=change["posted"],
            )
        )
    if approved or len(connections) != 3:
        raise ValueError("跨线争议覆盖不完整")
    return connections


def _verify_through(table, cols, names, restored):
    """Replay all 18 chains, both directions, with all 23 boarding-point marker columns."""
    manual = {r["sourceKey"]: r for r in rows(PUBLIC / "through_charts.jsonl")}
    if len(manual) != 46:
        raise ValueError("跨线站图不完整")
    used = set()
    runs = {
        r[0]: (p, r, rank)
        for p in table["patterns"]
        if p["routeNames"] == ["房-9跨线车"]
        for rank, r in enumerate(p["runs"])
    }
    results = []
    for link in table["throughServices"]:
        a, x, rank = runs[link["firstEventId"]]
        b, y, other = runs[link["nextEventId"]]
        if (
            rank != other
            or not (x[-1] == y[2] == link["seamMinute"])
            or link["status"] != "poster_matched_candidate"
            or names[a["nodes"][-1]] != names[b["nodes"][0]]
            or names[b["nodes"][0]] != "郭公庄"
        ):
            raise ValueError("房九贯通顺序或衔接不符")
        boarding = [(p, j, r) for p, r in ((a, x), (b, y)) for j in range(len(p["nodes"]) - 1)]
        for (p, j, r), k in zip(boarding, link["sourceKeys"], strict=True):
            marker = manual[k]
            chart = [m for m, roles in cols[k][1][1] if roles == ["房-9跨线车"]]
            if (
                len(chart) != 9
                or marker["markerMinutesSha256"] != minute_digest(chart)
                or chart[rank] != r[2 + j]
                or p["passing"]
                or p["weekdays"] != DAYS["工作日"]
                or marker["station"] != names[p["nodes"][j]]
                or marker["lineId"] != ("FS" if marker["station"] == "郭公庄" else p["lineId"])
                or marker["startLine"] != a["lineId"]
            ):
                raise ValueError(f"跨线车站图色标与序号不符 {k}")
            used.add(k)
        results.append(
            dict(
                firstEventId=x[0],
                nextEventId=y[0],
                ordinal=rank + 1,
                startLine=a["lineId"],
                endLine=b["lineId"],
                dateGroup="工作日",
                seamNode="郭公庄",
                seamMinute=link["seamMinute"],
                sourceKeys=link["sourceKeys"],
                matchedStops=len(boarding),
                restored=x[0] in restored,
                status=link["status"],
                physicalTripConfirmed=False,
            )
        )
    if used != manual.keys():
        raise ValueError("遗漏跨线站位")
    return results


def _confirmed_boundaries(previous, decisions):
    hit = defaultdict(set)
    for d in decisions:
        if d["boundary"] is not None and d["disposition"] == "use_departure":
            if d["summary"] != d["posted"]:
                raise ValueError("无法确认变更后的首末车")
            for day in d["weekdays"]:
                hit[d["node"], d["direction"], day].add((d["boundary"], d["posted"]))
    result = []
    for old in previous["boundaryReferences"]:
        keys = [(old["node"], old["direction"], day) for day in old["weekdays"]]
        if not any(k in hit for k in keys):
            continue
        if old["status"] == "first_diff":
            expected = {("first", old["first"])}
        elif old["status"] == "last_diff+full_last_diff":
            expected = {("full_last", old["fullLast"]), *(("short_last", v) for _, v in old["short"])}
        else:
            raise ValueError("未覆盖该边界差异类型")
        if any(hit.pop(k, None) != expected for k in keys):
            raise ValueError("日期组或首末车边界未完整核对")
        result.append(old)
    if hit or len(result) != 2:
        raise ValueError("站点汇总与发车时刻未能双向匹配")
    return result


def _line4(previous, root, parser):
    """Only the passenger endpoint is narrowed; no intermediate stamp is derived."""
    readings = rows(REPORTS / "line4_observations.jsonl")
    if len(readings) != 25 or len({q["sourceKey"] for q in readings}) != 25:
        raise ValueError("4 号线沿线 25 个站位未逐个核验")
    ((p, r),) = [
        (p, r)
        for p in previous["patterns"]
        if p["lineId"] == "L4-DX"
        for r in p["runs"]
        if r[0] == 243119
    ]
    old = parser(root / "gh/versions/629ce448-line4.json5")
    peer = parser(root / "gh/line4.json5")
    inventory = {q["key"]: q for q in rows(PUBLIC / "poster_inventory.jsonl")}
    receipts = []
    for n, (obs, node, clock) in enumerate(zip(readings, p["nodes"], r[2:], strict=True), 1):
        key = obs["sourceKey"]
        q = inventory[key]
        file = FINAL_WORK / "line4" / key
        receipt = load(Path(str(file) + ".meta"))
        marker, legend = (
            ("green", "新宫")
            if n < 3
            else ("purple", "公益西桥") if n <= 23 else ("no_departure", None)
        )
        if (
            q["lineId"] != "L4-DX"
            or q["station"] != obs["station"]
            or q["dateGroup"] != "工作日"
            or q["direction"] != "南行"
            or q["sha256"] != obs["imageSha256"]
            or obs["checkedOn"] != REVIEW_DATE
            or not receipt["collectedAt"].startswith(REVIEW_DATE)
            or receipt["url"] != q["url"]
            or q["url"] != obs["url"]
            or receipt["sha256"] != q["sha256"]
            or digest(file) != q["sha256"]
            or obs["ordinal"] != n
            or obs["minute"] != clock
            or obs["node"] != node
            or (obs["marker"], obs["legend"]) != (marker, legend)
        ):
            raise ValueError("4 号线色标、站表或站序不符")
        for doc, role in ((old, "新宫小交路"), (peer, "公益西桥回库车")):
            dr = p["direction"]
            spec = doc["timetable"][q["station"]][dr][p["dateGroup"]]
            times = explicit_schedule(spec, doc["train_routes"][dr])
            here = [list(routes) for m, routes in times.values() if m == clock]
            if here != ([] if doc is peer and n == 25 else [[role]]):
                raise ValueError(f"4 号线交路与 GitHub 版本不匹配 {node}")
        # A colour disagreement at the first two stations cannot establish
        # a passenger departure from the final station.
        receipts.append(dict(**receipt, provider="mtr", licenseStatus=PENDING))
    section = dict(
        lineId="L4-DX",
        direction="南行",
        dateGroup="工作日",
        firstEventId=r[0],
        originalNodes=p["nodes"],
        originalRunSha256=minute_digest(r),
        lastBoardableNode=p["nodes"][-3],
        retainedTerminal=p["nodes"][-2],
        heldTerminal=p["nodes"][-1],
        conflictingMarkers=p["nodes"][:2],
        confirmedMarkers=p["nodes"][2:-2],
        checkedOn=REVIEW_DATE,
        evidenceSha256=digest(REPORTS / "line4_observations.jsonl"),
        sourceReceiptSha256=sha256(_jsonl(receipts)).hexdigest(),
        peerKey="gh/line4.json5",
        retimed=False,
        physicalTripConfirmed=False,
        status="withhold_unproven_tail",
    )
    return section, receipts


def _additional_alerts(view, graph):
    from .minute_coverage import _coverage

    inventory = {q["key"]: q for q in rows(PUBLIC / "poster_inventory.jsonl")}
    scopes, unmatched = _coverage(view, graph, ARCHIVE, inventory)
    known = {(q["node"], eid) for q in view["boardingGaps"] for eid in q["firstEventIds"]}
    known.update((q["node"], q["firstEventId"]) for q in view["boardingDisputes"])
    grouped = defaultdict(list)
    warnings = []
    for item in unmatched:
        if (item["node"], item["firstEventId"]) in known:
            continue
        grouped[item["sourceKeys"][0]].append(item)
    for key, items in sorted(grouped.items()):
        pairs = sorted((v["firstEventId"], v["minute"]) for v in items)
        q = items[0]
        if len({(i["node"], i["direction"], i["dateGroup"]) for i in items}) != 1:
            raise ValueError("一个站图预警包含不同站位")
        warnings.append(
            dict(
                sourceKey=key,
                node=q["node"],
                lineId=q["lineId"],
                direction=q["direction"],
                dateGroup=q["dateGroup"],
                firstEventIds=[e for e, _ in pairs],
                eventMinutesSha256=minute_digest(pairs),
                imageSha256=inventory[key]["sha256"],
                category=q["category"],
                retimed=False,
                status="missing_from_matched_poster",
            )
        )
    return warnings, scopes, unmatched


def build(work, previous, *, parser=parse_line_json5):
    root = work / "sources"
    rec = _receipts(root)
    keys = {k for k in rec if k.startswith("images/")}
    photos = {q["key"]: q for q in rows(PUBLIC / "poster_inventory.jsonl") if q["key"] in keys}
    if photos.keys() != keys or Counter(r["lineId"] for r in photos.values()) != SCOPES:
        raise ValueError("站图范围或数量有变化")
    versions = _git(root, rec)
    panels, cols, by_stop = _labels(photos, _links(root, rec, photos), rec, versions, root, parser)
    boundaries = published_boundaries(load(root / "official/getTimeinfos.json")["data"])
    graph = load(Path("apps/mobile/assets/beijing_route_candidate.json"))
    names = {r["id"]: r["name"] for r in graph["nodes"]}
    scopes, edits = _review(
        previous, rec, panels, cols, by_stop, boundaries, names, rows(REPORTS / "readings.jsonl")
    )
    _, copies = _edited_patterns(previous["patterns"], scopes)
    receipts = list(rec.values())
    ref = dict(
        **FLAGS,
        previousViewSha256=_sha(previous),
        receiptsSha256=sha256(_jsonl(receipts)).hexdigest(),
        readingsSha256=digest(REPORTS / "readings.jsonl"),
        stations=scopes,
        connections=_connections(previous, edits),
        loopCopies=copies,
        matchedBoundaries=_confirmed_boundaries(previous, edits),
    )
    ref["turnback"], turnback_receipts = _line4(previous, root, parser)
    ref["additionalCautions"] = []
    preliminary = _project(previous, ref)
    alerts, coverage, unmatched = _additional_alerts(preliminary, graph)
    ref["additionalCautions"] = alerts
    ref["coverageSha256"] = sha256(_jsonl(coverage)).hexdigest()
    ref["withoutStationCharts"] = sorted({r["lineId"] for r in coverage if not r["sourceKeys"]})
    ref["walkEvidenceSha256"] = digest(REPORTS / "walking_evidence.jsonl")
    view = _project(previous, ref)
    seams = review_loop(view)
    if [(i["firstEventId"], i["nextEventId"]) for i in seams] != [
        (i["firstEventId"], i["nextEventId"]) for i in review_loop(previous)
    ]:
        raise ValueError("环线前后接续编号发生变化")
    through = _verify_through(view, cols, names, {r["firstEventId"] for r in ref["connections"]})
    records = dict(
        panels=panels,
        stations=scopes,
        decisions=edits,
        receipts=receipts,
        turnback_receipts=turnback_receipts,
        coverage=coverage,
        unmatched=unmatched,
        through=through,
        versions=versions,
        seams=seams,
    )
    used = [e for e in edits if e["disposition"] == "use_departure"]
    totals = dict(
        schema="metromind.minute_review.v1",
        checkedOn=REVIEW_DATE,
        serviceMonth=None,
        physicalTripConfirmed=False,
        productionPromotionAllowed=False,
        asOf=REVIEW_DATE,
        referenceSha256=_sha(ref),
        previousViewSha256=_sha(previous),
        projectedViewSha256=_sha(view),
        baseTimetableSha256=FLAGS["baseTimetableSha256"],
        reports={fn: sha256(_jsonl(records[tag])).hexdigest() for tag, fn in FILES.items()},
        receipts=len(receipts),
        images=len(panels),
        printedMinutes=sum(p.get("printedCount", 0) for p in panels),
        historicalImages=sum(p["historySameImage"] is not None for p in panels),
        historicalDifferent=sum(p["historySameImage"] is False for p in panels),
        posterGroups=len(scopes),
        passengerMinutes=sum(len(cols[s["sourceKey"]][1][0]) for s in scopes),
        originalFlags=sum(e["flagged"] for e in edits),
        confirmedFlags=sum(e["flagged"] for e in used),
        linkedChanges=sum(not e["flagged"] for e in used),
        used=len(used),
        held=len(edits) - len(used),
        byLine={
            k: dict(
                used=sum(e["lineId"] == k for e in used),
                held=sum(e["lineId"] == k and e["disposition"] != "use_departure" for e in edits),
            )
            for k in sorted({d["lineId"] for d in edits})
        },
        earlier=sum(e["previous"] > e["posted"] for e in used),
        later=sum(e["previous"] < e["posted"] for e in used),
        distinctRuns=len({e["firstEventId"] for e in used}),
        matchedBoundaries=len(ref["matchedBoundaries"]),
        loopCopies=len(copies),
        ringConnections=len(seams),
        throughConnections=len(through),
        restoredConnections=len(ref["connections"]),
        walkingSecondsConfirmed=False,
        line4ObservationsSha256=ref["turnback"]["evidenceSha256"],
        truncatedCandidateLegs=1,
        additionalCautions=sum(len(q["firstEventIds"]) for q in alerts),
        withoutCharts=ref["withoutStationCharts"],
    )
    return dict(**records, totals=totals, reference=ref)


def write(work, output, report):
    if _sha(report["reference"]) != PIN:
        raise ValueError(f"需核对独立发车资料的版本 {_sha(report['reference'])}")
    output.mkdir(exist_ok=True, parents=True)
    for k, fn in FILES.items():
        (output / fn).write_bytes(_jsonl(report[k]))
    (output / "summary.json").write_bytes(encode(report["totals"]))
    (work / ASSET).write_bytes(encode(report["reference"]))
    verify_public(output)


def verify_public(output):
    data = load(output / "summary.json")
    if (
        data["referenceSha256"] != PIN
        or data["productionPromotionAllowed"] is not False
        or data["serviceMonth"] is not None
        or data["physicalTripConfirmed"] is not False
        or data["line4ObservationsSha256"] != digest(output / "line4_observations.jsonl")
        or data["reports"] != {f: digest(output / f) for f in FILES.values()}
    ):
        raise ValueError("公开报告不匹配")
    receipts = {r["key"]: r for r in rows(output / FILES["receipts"])}
    for k, r in receipts.items():
        if (
            urlsplit(r["url"]).hostname not in HOSTS
            or not r["url"].startswith("https://")
            or not r["licenseStatus"]
            or not r["collectedAt"].startswith(DATE)
            or not re.fullmatch(r"[0-9a-f]{64}", r["sha256"])
        ):
            raise ValueError(f"公开来源不完整 {k}")
    stations = rows(output / FILES["stations"])
    readings = {r["sourceKey"]: r for r in rows(output / "readings.jsonl")}
    events = {}
    for s in stations:
        key = s["sourceKey"]
        if (
            receipts[key]["sha256"] != s["imageSha256"]
            or readings[key]["imageSha256"] != s["imageSha256"]
            or readings[key]["observations"]
            != [[e["firstEventId"], e["posted"]] for e in s["decisions"]]
        ):
            raise ValueError("图上发车记录与回执不一致")
        for r in s["decisions"]:
            events[key, r["firstEventId"]] = r
    diffs = rows(output / FILES["decisions"])
    if len(events) != len(diffs) or len(receipts) != data["receipts"]:
        raise ValueError("事件或回执重复")
    for d in diffs:
        e = events.pop((d["sourceKey"], d["firstEventId"]))
        keys = {
            d["sourceKey"],
            d["detailKey"],
            d["oldKey"],
            d["peerKey"],
            *d["linkedPanels"],
            *d["adjacentKeys"],
        }
        if (
            not keys <= receipts.keys()
            or any(d[k] != v for k, v in e.items())
            or d["imageSha256"] != receipts[d["sourceKey"]]["sha256"]
            or d["peerSha256"] != receipts[d["peerKey"]]["sha256"]
            or d["retimed"] is not False
        ):
            raise ValueError("事件来源未闭合")
    if events or len(stations) != 24 or len(diffs) != 34:
        raise ValueError("缺少原始事件或关联变更")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path, default=WORK)
    cli.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    cli.add_argument("--public-only", action="store_true")
    args = cli.parse_args()
    if args.public_only:
        verify_public(REPORTS)
    else:
        report = build(args.work, previous_view(args.assets))
        write(args.work, REPORTS, report)
        print({k: v for k, v in report["totals"].items() if k != "reports"})
