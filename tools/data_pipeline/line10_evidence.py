"""Replay the 180 Line 10 station readings against operator files and two GitHub archives."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from .json5_adapter import parse_line_json5
from .line10_loop import (
    ARCHIVE_COMMIT,
    CHANGE,
    CHECKS,
    DATE,
    DAYS,
    EXTRAS,
    FLAGS,
    PEER,
    RAW,
    WRAPS,
    inspect_seams,
    line10_view,
    normalize_poster,
)
from .official_crosscheck import published_boundaries
from .p0_evidence import minute_digest
from .p0_refresh import ARCHIVE, PUBLIC, PENDING, digest, encode, rows
from .service_day import explicit_schedule

API = "https://www.bjsubway.com/api/guanwang/v2/"
GIT = "https://raw.githubusercontent.com/"
UPSTREAM = "Mick235711/Beijing-Subway-Tools"
HISTORY = "MuNingWang/beijing-subway-timetables"
LINE_FILE = "github/17a3c350-line10.json5"


def _load(path):
    return json.loads(path.read_bytes())


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _blob(path):
    raw = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + bytes([0]) + raw).hexdigest()


def _sources(directory):
    sources = {}
    for file in sorted(directory.rglob("*.meta")):
        record = _load(file)
        key = record["key"]
        path = file.with_suffix("")
        host = urlsplit(record["url"]).hostname
        if (
            key != path.relative_to(directory).as_posix()
            or key in sources
            or not path.resolve().is_relative_to(directory.resolve())
            or record["bytes"] != path.stat().st_size
            or digest(path) != record["sha256"]
            or host
            not in (
                "www.bjsubway.com",
                "eos-beijing-2.cmecloud.cn",
                "api.github.com",
                "raw.githubusercontent.com",
            )
            or not record["url"].startswith("https://")
            or not record["collectedAt"].startswith("2026-12-")
        ):
            raise ValueError(f"来源文件或采集日期不符 {key}")
        upstream = UPSTREAM in record["url"]
        record.update(
            licenseStatus=(
                "MIT_upstream_third_party_rights_pending_review"
                if upstream and key.endswith(".json5")
                else PENDING
            ),
            provider=UPSTREAM if upstream else HISTORY if HISTORY in record["url"] else "bjsubway",
        )
        sources[key] = record
    if sources[LINE_FILE]["sha256"] != FLAGS["peerSha256"] or sources[LINE_FILE]["url"] != (
        f"{GIT}{UPSTREAM}/{PEER}/data/beijing/line10.json5"
    ):
        raise ValueError("交路对照文件不是已复核修订")
    for key in ("lineStations", "getTimeinfos"):
        if sources[key + ".json"]["url"] != API + key:
            raise ValueError("官网线路或首末班来源不符")
    return sources


def _tree(directory, sha):
    tree = _load(directory / f"github/tree-{sha[:8]}.json")
    if tree["truncated"] or tree["sha"] != sha:
        raise ValueError("GitHub 文件树不完整或版本不符")
    return {r["path"]: r["sha"] for r in tree["tree"] if r["type"] == "blob"}


def network_versions(directory, previous=ARCHIVE):
    """Match all prior timetable inputs by Git object ID, including Line 22."""
    tree = _tree(directory, PEER)
    result = []
    for row in rows(PUBLIC / "peer_versions.jsonl"):
        key = row["sourceKey"]
        file = previous / key
        upstream = "data/beijing/" + file.name
        if digest(file) != row["sha256"] or _blob(file) != tree[upstream]:
            raise ValueError(f"上游线路时刻变动，需独立复核 {key}")
        result.append(
            dict(
                lineId=row["lineId"],
                url=f"{GIT}{UPSTREAM}/{PEER}/{upstream}",
                previousUrl=row["url"],
                gitBlob=tree[upstream],
                sha256=row["sha256"],
                licenseStatus=row["licenseStatus"],
                status="same_blob",
            )
        )
    if len({r["lineId"] for r in result}) != 29:
        raise ValueError("全网线路版本数量不符")
    return result


def _official(directory, sources, order):
    by_path = {}
    (line,) = (r for r in _load(directory / "lineStations.json")["data"] if r["lineCnName"] == "10号线")
    if Counter(s["stationName"] for s in line["stations"]) != Counter(order):
        raise ValueError("运营商车站与交路站序不一致")
    for s in line["stations"]:
        name = s["stationName"]
        loc = str(s["accLocation"])
        key = f"detail/{loc}.json"
        if sources[key]["url"] != API + "getStationDetail?accLocation=" + loc:
            raise ValueError("车站详情来源错误")
        for q in _load(directory / key)["data"]["station"]["trainSchedules"]:
            if q["lineCode"] != "10":
                continue
            f = f"images/{q['id']}.jpg"
            if (
                q["stationNameCn"] != name
                or f in by_path
                or quote(q["imagePath"], safe=":/%?&=+") != sources[f]["url"]
            ):
                raise ValueError("站图、车站及来源 URL 不匹配")
            by_path[f] = key
    if len(by_path) != 180:
        raise ValueError("缺少内外环或日期组站图")
    return by_path


def _station_name(name):
    return name if name.endswith("站") else name + "站"


def _check_photo(directory, source, proof, tree, next_stop):
    k = proof["key"]
    filename = (
        f"10号线-{_station_name(proof['station'])}-{_station_name(next_stop)}方向-{proof['dateGroup']}.jpg"
    )
    if unquote(source[k]["url"]).split("/")[-1] != filename or source[k]["sha256"] != proof["sha256"]:
        raise ValueError(f"站图方向、日期组或文件发生变化 {k}")
    path = "data/2026/2026-10/raw/bjsubway/images/" + filename
    history = "github/october/" + Path(k).name
    if (
        source[history]["url"] != f"{GIT}{HISTORY}/{ARCHIVE_COMMIT}/" + quote(path)
        or _blob(directory / history) != tree[path]
        or source[history]["sha256"] != proof["octoberSha256"]
    ):
        raise ValueError(f"历史图像版本不符 {k}")
    return history


def _read_observation(folder, proof):
    key = proof["key"]
    path = folder / (Path(key).stem + ".json")
    entry = _load(path)
    observed = entry["observed"]
    minutes = [m for m, _ in observed]
    if (
        entry["sourceKey"] != key
        or entry["sha256"] != proof["sha256"]
        or minute_digest(minutes) != proof["observedSha256"]
        or len(minutes) != proof["observedCount"]
        or entry["method"] != proof["method"]
    ):
        raise ValueError(f"原始站图转读或分钟摘要不匹配 {key}")
    markers = {m: end for m, end in observed if end}
    normalized = normalize_poster(key, minutes)
    if not set(markers) <= set(normalized):
        raise ValueError("暂扣或跨行分钟带有未经处理的色标")
    return normalized, markers, digest(path)


def _peer_minutes(payload, station, direction, day):
    spec = payload["timetable"][station][direction][day]
    routes = payload["train_routes"][direction]
    events = explicit_schedule(spec, routes)
    return [
        (m, names)
        for m, names in events.values()
        if not any(routes[r].get("ends_with") == station for r in names)
    ]


def _events(patterns, names):
    """Terminal marks refer to the next visit within one revolution, not the arbitrary graph cut."""
    index = {r[0]: (p, r) for p in patterns for r in p["runs"]}
    events = defaultdict(list)
    turns = []
    for eid, (p, r) in index.items():
        limit = p["boardLimit"]
        dr, day = p["direction"], p["dateGroup"]
        if not r[1]:
            turns.append(
                dict(
                    firstEventId=eid,
                    direction=dr,
                    dateGroup=day,
                    route=p["routeNames"][0],
                    fromNode=p["nodes"][0],
                    terminalNode=p["nodes"][limit - 1],
                    lastBoardableNode=p["nodes"][limit - 2],
                    boardingPositions=limit - 1,
                    terminalBoardable=False,
                    continuation=False,
                    status="candidate_terminal",
                )
            )
        for i, node in enumerate(p["nodes"][: min(limit, len(p["nodes"]) - 1)]):
            # A final station is neither a boarding nor a way to start another lap.
            steps = limit - i - 1
            q, row = p, r
            if steps < 45 and row[1]:
                q, row = index[row[1]]
                steps += q["boardLimit"]
            terminal = names[q["nodes"][q["boardLimit"] - 1]] if not row[1] and steps < 45 else None
            events[node, dr, day].append((r[i + 2], eid, tuple(p["routeNames"]), terminal, i))
    for clocks in events.values():
        clocks.sort()
        if len(set(r[0] for r in clocks)) != len(clocks):
            raise ValueError("同站、同方向与日期组存在不唯一发车")
    return events, index, turns


def _clock(m):
    return f"{m//60%24:02d}:{m%60:02d}"


def _boundaries(proof, node, b, minutes, markers):
    dr, day = proof["direction"], proof["dateGroup"]
    issues = []
    for kind, target, when in [
        ("full", b["fullTo"], b["officialFullLast"]),
        *(("short", stop, m) for stop, m in b["short"]),
    ]:
        if when in minutes and (kind == "full" or markers.get(when) == target):
            continue
        last = (
            max((m for m, end in markers.items() if target == end), default=None) if kind == "short" else None
        )
        label = "全程末班" if kind == "full" else f"到{target}的区间末班"
        detail = "该分钟未列在站图中" if last is None else f"站图末个对应色标为 {_clock(last)}"
        issues.append(
            dict(
                node=node,
                direction=dr,
                dateGroup=day,
                kind=kind,
                to=target,
                summaryMinute=when,
                posterLastTo=last,
                sourceKey=proof["key"],
                imageSha256=proof["sha256"],
                message=f"{dr}{label}汇总表列 {_clock(when)}，{detail}。请提前到站核对。",
            )
        )
    return issues


def _conflicts(issues, index, by_scope, markers, sources):
    output = []
    for key, record, seen, expected in issues:
        node, dr, day = key
        minute, eid, _, _, i = record
        pat, run = index[eid]
        trace = []
        # Check two upstream stations and every downstream departure, across the cut if necessary.
        for j in range(i - 2, len(pat["nodes"]) - 1):
            station = pat["nodes"][j]
            source = by_scope[station, dr, day]
            if j == i:
                continue
            if markers[source].get(run[j + 2]) != expected:
                raise ValueError(f"终点色标缺少相邻车站支持 {eid}")
            trace.append(source)
        if len(trace) < 3:
            raise ValueError("终点色标缺少相邻证据")
        name = by_scope[key]
        label = "未标终点" if seen is None else f"标到{seen}"
        output.append(
            dict(
                node=node,
                direction=dr,
                dateGroup=day,
                minute=minute,
                firstEventId=eid,
                printedTerminal=seen,
                candidateTerminal=expected,
                sourceKey=name,
                imageSha256=sources[name]["sha256"],
                corroboratingKeys=trace,
                status="conflicting_terminus_marker",
                message=f"{dr} {_clock(minute)} 站图{label}，相邻站色标指向{expected}。请核对列车终点。",
            )
        )
    return output


def _supplement(key, clocks, events, proof, prev_next):
    action, before, after = "candidate_minute", [370], [371]
    if key in WRAPS:
        action, (before, after) = "row_wrap_confirmed", WRAPS[key]
    if key in EXTRAS:
        action, before, after = "extra_print_withheld", EXTRAS[key], []
    minutes = sorted(set(before + after))
    # Nearest legitimate events, not new synthetic event IDs for the extra numbers.
    adjacent = set()
    for m in minutes:
        neighbors = [i for i, x in enumerate(clocks) if x >= m]
        if neighbors:
            n = neighbors[0]
            adjacent.update(r[1] for r in events[max(0, n - 1) : n + 2])
    return dict(
        station=proof["station"],
        direction=proof["direction"],
        dateGroup=proof["dateGroup"],
        sourceKey=key,
        imageSha256=proof["sha256"],
        action=action,
        printed=before if key != CHANGE["sourceKey"] else after,
        prior=before if key == CHANGE["sourceKey"] else None,
        accepted=after,
        adjacentEventIds=sorted(adjacent),
        adjacentPosters=prev_next,
        productionPromotionAllowed=False,
    )


def compile_review(directory, graph, table):
    root = directory / "sources"
    sources = _sources(root)
    receipt_rows = [sources[k] for k in sorted(sources)]
    document_hash = _sha(b"".join(map(encode, receipt_rows)))
    tree = _tree(root, ARCHIVE_COMMIT)
    versions = network_versions(root)
    payload = parse_line_json5(root / LINE_FILE)
    order = [s["name"] for s in payload["stations"]]
    ids = {n["name"]: n["id"] for n in graph["nodes"] if n["lineId"] == "L10" and n["canBoardInCandidate"]}
    names = {v: k for k, v in ids.items()}
    if (
        len(ids) != 45
        or set(order) != set(ids)
        or payload["clockwise_direction"] != "内环"
        or payload["train_routes"]["外环"]["双井始发空车"] != {"starts_with": "成寿寺", "real_start": "双井"}
        or {k: v["weekday"] for k, v in payload["date_groups"].items()} != DAYS
    ):
        raise ValueError("10 号线范围、始发站或日期组变更")
    by_path = _official(root, sources, order)
    bounds = published_boundaries(_load(root / "getTimeinfos.json")["data"])
    patterns = [p for p in table["patterns"] if p["lineId"] == "L10"]
    seams = inspect_seams(patterns, names, [ids[name] for name in order])
    events, index, turns = _events(patterns, names)
    photos = [r for r in rows(PUBLIC / "poster_inventory.jsonl") if r["lineId"] == "L10"]
    scope = {(ids[q["station"]], q["direction"], q["dateGroup"]): q["key"] for q in photos}
    if set(scope) != set(events) or set(scope.values()) != set(by_path) or len(photos) != 180:
        raise ValueError("站图未覆盖所有上车站位")
    unaligned = {q["key"] for q in photos if q["status"] != "sequence_aligned"}
    if unaligned != set(WRAPS) | set(EXTRAS) | {CHANGE["sourceKey"]}:
        raise ValueError("待核站图已改变")
    checks, findings, limits, issues = [], [], [], []
    markers = {}
    for photo in photos:
        key, station, dr, day = photo["key"], photo["station"], photo["direction"], photo["dateGroup"]
        node = ids[station]
        delta = 1 if dr == "内环" else -1
        pos = order.index(station)
        neighbors = [order[(pos + off) % 45] for off in (-delta, delta)]
        history = _check_photo(root, sources, photo, tree, neighbors[1])
        clocks, marks, reading = _read_observation(directory / "readings", photo)
        markers[key] = marks
        event_rows = events[node, dr, day]
        minutes = [r[0] for r in event_rows]
        if minute_digest(minutes) != photo["referenceSha256"]:
            raise ValueError(f"底表与历史复核记录不符 {key}")
        peer = _peer_minutes(payload, station, dr, day)
        proposed = []
        for m, eid, routes, terminal, i in event_rows:
            new = CHANGE["newMinute"] if key == CHANGE["sourceKey"] and eid == CHANGE["firstEventId"] else m
            proposed.append((new, routes))
            if terminal != marks.get(new):
                issues.append(((node, dr, day), (m, eid, routes, terminal, i), marks.get(new), terminal))
        if peer != proposed or clocks != [m for m, _ in peer]:
            raise ValueError(f"候选、站图与逐班交路仍有差异 {key}")
        b = bounds["L10", station, dr]
        boundary = _boundaries(photo, node, b, clocks, marks)
        limits.extend(boundary)
        proof = dict(
            node=node,
            station=station,
            direction=dr,
            dateGroup=day,
            weekdays=DAYS[day],
            nextStation=neighbors[1],
            sourceKey=key,
            detailKey=by_path[key],
            imageSha256=photo["sha256"],
            archiveKey=history,
            octoberSha256=photo["octoberSha256"],
            archiveMatch=photo["sha256"] == photo["octoberSha256"],
            transcriptionSha256=reading,
            method=photo["method"],
            printedCount=photo["observedCount"],
            printedSha256=photo["observedSha256"],
            baselineSha256=photo["referenceSha256"],
            reviewedSha256=minute_digest(clocks),
            peerSha256=minute_digest([m for m, _ in peer]),
            peerRouteSha256=_sha(encode(peer)),
            markerSha256=_sha(encode(sorted(marks.items()))),
            markerCount=len(marks),
            count=len(clocks),
            first=clocks[0],
            last=clocks[-1],
            officialFirst=b["officialFirst"],
            officialLast=b["officialLast"],
            fullTo=b["fullTo"],
            officialFullLast=b["officialFullLast"],
            fullMinutePresent=b["officialFullLast"] in clocks,
            shortCount=len(b["short"]),
            shortMatches=len(b["short"]) - sum(c["kind"] == "short" for c in boundary),
            scope="reviewed" if key in unaligned else "baseline_aligned",
        )
        checks.append(proof)
        if key in unaligned:
            findings.append(
                _supplement(key, clocks, event_rows, photo, [scope[ids[n], dr, day] for n in neighbors])
            )
    conflicts = _conflicts(issues, index, scope, markers, sources)
    for link in seams:
        dr, day = link["direction"], link["dateGroup"]
        link["sourceKeys"] = [scope[node, dr, day] for node in (link["fromNode"], link["toNode"])]
    for r in turns:
        r["sourceKey"] = scope[r["lastBoardableNode"], r["direction"], r["dateGroup"]]
    ref = dict(
        **FLAGS,
        baseTimetableSha256=_sha(encode(table)),
        receiptsSha256=document_hash,
        change=CHANGE,
        terminalConflicts=conflicts,
        boundaryIssues=limits,
    )
    active = line10_view(table, ref)
    if inspect_seams(
        [p for p in active["patterns"] if p["lineId"] == "L10"], names, [ids[name] for name in order]
    ) != [{k: v for k, v in m.items() if k != "sourceKeys"} for m in seams]:
        raise ValueError("分钟调整不应影响环线首尾")
    groups = []
    for dr in ("内环", "外环"):
        for dy in DAYS:
            group = [s for s in checks if (s["direction"], s["dateGroup"]) == (dr, dy)]
            links = [s for s in seams if (s["direction"], s["dateGroup"]) == (dr, dy)]
            groups.append(
                dict(
                    direction=dr,
                    dateGroup=dy,
                    posters=len(group),
                    boardings=sum(r["count"] for r in group),
                    reviewed=sum(r["scope"] == "reviewed" for r in group),
                    joins=len(links),
                    gaps=Counter(str(s["gapMinutes"]) for s in links),
                    outgoingRoutes=Counter(s["outgoingRoute"] for s in links),
                )
            )
    base = _sha(encode(table))
    summary = dict(
        asOf=DATE,
        observationMonth="2026-12",
        serviceMonth=None,
        baseTimetableSha256=base,
        referenceSha256=_sha(encode(ref)),
        receiptsSha256=document_hash,
        peerCommit=PEER,
        historyCommit=ARCHIVE_COMMIT,
        stations=len(names),
        posters=len(checks),
        scopes=groups,
        unchangedSinceOctober=sum(s["archiveMatch"] for s in checks),
        networkTimetableFiles=len(versions),
        printedMinutes=sum(r["printedCount"] for r in checks),
        boardings=sum(r["count"] for r in checks),
        printedMarkers=sum(r["markerCount"] for r in checks),
        terminalConflicts=len(conflicts),
        firstMatched=sum(r["first"] == r["officialFirst"] for r in checks),
        lastMatched=sum(r["last"] == r["officialLast"] for r in checks),
        fullMinuteAbsent=sum(not r["fullMinutePresent"] for r in checks),
        shortBoundaryConflicts=sum(c["kind"] == "short" for c in limits),
        shortBoundaries=sum(s["shortCount"] for s in checks),
        candidateMinuteChanges=1,
        withheldExtraMinutes=sum(map(len, EXTRAS.values())),
        rowWraps=len(WRAPS),
        shortRuns=len(turns),
        inferredJoins=len(seams),
        runs=len(index),
        routes=Counter(p["routeNames"][0] for p, _ in index.values()),
        physicalTripIdentity="not_proven",
        timePrecision="minute",
        productionPromotionAllowed=False,
        routingEligible=False,
    )
    return dict(
        reference=ref,
        summary=summary,
        stations=checks,
        seams=seams,
        turns=turns,
        findings=findings,
        receipts=receipt_rows,
        versions=versions,
    )


def write_review(review, path=CHECKS):
    path.mkdir(exist_ok=True, parents=True)
    for name, rows_ in {
        "station_checks": review["stations"],
        "loop_joins": review["seams"],
        "short_turns": review["turns"],
        "poster_decisions": review["findings"],
        "terminal_conflicts": review["reference"]["terminalConflicts"],
        "boundary_issues": review["reference"]["boundaryIssues"],
        "receipts": review["receipts"],
        "network_versions": review["versions"],
    }.items():
        (path / f"{name}.jsonl").write_bytes(b"".join(map(encode, rows_)))
    (path / "summary.json").write_text(
        json.dumps(review["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )


if __name__ == "__main__":
    import argparse
    from .line10_loop import ASSET

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=RAW)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--reports", type=Path, default=CHECKS)
    options = parser.parse_args()
    result = compile_review(
        options.archive,
        _load(options.assets / "beijing_route_candidate.json"),
        _load(options.assets / "network_timetable.json"),
    )
    write_review(result, options.reports)
    (options.archive / ASSET).write_bytes(encode(result["reference"]))
    print(result["summary"])
