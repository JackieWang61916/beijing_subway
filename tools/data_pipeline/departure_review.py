"""Replay the December station evidence without changing the frozen V11 timetable.

The six posters describe departures, not measured arrivals. Only the reviewed
service scope may change. Conflicting first/full/short boundaries stay flagged.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from html import unescape
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from .json5_adapter import parse_line_json5
from .line10_evidence import API, GIT, HISTORY, UPSTREAM, _blob
from .line10_loop import ARCHIVE_COMMIT, DATE, PEER
from .official_crosscheck import published_boundaries, service_clock
from .p0_evidence import minute_digest, service_departures, validate_gaps
from .p0_refresh import PENDING, digest, encode, rows
from .station_trials import FILES, IMAGES, OLD, REVISIONS, STUDY, _departures

WORK = Path("data/staging/p0-13-airport-2026-12-29")
REPORTS = Path("data/sources/line13_airport_2026-12-29")
ASSET = "line13_airport_reference.json"
BASE = "78943fddade9899706b7dbd41c260a5e59f4ca4f3748abc2258be85fc5edbbb2"
CODES = {"13": ("L13", "13号线", "东行", "西行"), "98": ("CAE", "首都机场线", "出城", "进城")}
FLAGS = dict(
    schema="metromind.line13_airport_reference.v1",
    sourceId="bjsubway_13_cae_station_departures_20261229",
    asOf=DATE,
    observationMonth="2026-12",
    serviceMonth=None,
    operatorTripId=None,
    physicalTripIdentity="not_proven",
    timePrecision="minute",
    clockBasis="posted_departure",
    arrivalSemantics="not_proven",
    outboundTerminalChanged=False,
    baseTimetableSha256=BASE,
    peerCommit=PEER,
    licenseStatus="local_research_pending_review",
    routingEligible=False,
    productionPromotionAllowed=False,
)
# A change of source files, passenger events, disposition, or service scope requires review.
PIN = "fd0ff7092388ef3b81ce94782f5a83444482ddc9411bf22b599807ed0081440d"


def _load(path):
    return json.loads(path.read_bytes())


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def resolve_reading(events, minutes, peer, boundaries):
    """Compare complete ordered columns, including full and depot-bound services."""
    if (
        len(events) != len(minutes)
        or not events
        or [m for m, _ in peer] != minutes
        or [roles for _, roles in peer] != [[r[2]] for r in events]
        or any(type(m) is not int or not 0 <= m < 2880 for m in minutes)
        or len({r[1] for r in events}) != len(events)
        or any(x >= y for x, y in zip(minutes, minutes[1:]))
        or any(x[0] >= y[0] for x, y in zip(events, events[1:]))
    ):
        raise ValueError("站图、上游、站数、方向或交路班序不符")
    protected = {0: ("first", boundaries["officialFirst"])}
    for kind, target, minute in [
        ("full_last", boundaries["fullTo"], boundaries["officialFullLast"]),
        *(("short_last", station, value) for station, value in boundaries["short"]),
    ]:
        final = max((i for i, e in enumerate(events) if e[-1] == target), default=None)
        if final is None or final in protected:
            raise ValueError("首班与分终点末班范围不唯一")
        protected[final] = (kind, minute)
    changes = []
    for i, ((old, first, route, _), new) in enumerate(zip(events, minutes, strict=True)):
        status = "use_departure"
        if i in protected:
            kind, official = protected[i]
            if official not in (old, new):
                raise ValueError("汇总首末班与新旧时刻均不匹配")
            if official != new:
                status = "hold_" + kind
        if old != new:
            changes.append(
                dict(
                    ordinal=i + 1,
                    firstEventId=first,
                    route=route,
                    previous=old,
                    posted=new,
                    disposition=status,
                )
            )
    return changes


def _gather(archive):
    receipts = {}
    for log in sorted(archive.rglob("*.meta")):
        path = log.with_suffix("")
        key = path.relative_to(archive).as_posix()
        if key.startswith("operator-pages/") or key.startswith("github/issue32"):
            continue
        row = _load(log)
        url = urlsplit(row["url"])
        if (
            row["key"] != key
            or key in receipts
            or not path.resolve().is_relative_to(archive.resolve())
            or row["bytes"] != path.stat().st_size
            or digest(path) != row["sha256"]
            or row["collectedAt"][:7] != "2026-12"
            or url.scheme != "https"
            or url.hostname
            not in (
                "www.bjsubway.com",
                "eos-beijing-2.cmecloud.cn",
                "api.github.com",
                "raw.githubusercontent.com",
            )
        ):
            raise ValueError(f"站图采集范围或文件指纹错误 {key}")
        gh = key.startswith("github/")
        provider = HISTORY if HISTORY in row["url"] else UPSTREAM if gh else "bjsubway"
        license_status = (
            "MIT_upstream_third_party_rights_pending_review" if gh and path.suffix == ".json5" else PENDING
        )
        receipts[key] = {**row, "provider": provider, "licenseStatus": license_status}
    for name in ("lineStations", "getTimeinfos"):
        if receipts[name + ".json"]["url"] != API + name:
            raise ValueError("运营方接口不符")
    return receipts


def _source_tree(root, receipts, alias, project, revision):
    key = f"github/{alias}-tree.json"
    tree = _load(root / key)
    if (
        tree["truncated"]
        or tree["sha"] != revision
        or receipts[key]["url"] != f"https://api.github.com/repos/{project}/git/trees/{revision}?recursive=1"
    ):
        raise ValueError("GitHub 原始资料树被截断或版本不符")
    return {o["path"]: o["sha"] for o in tree["tree"] if o["type"] == "blob"}


def _versions(root, receipts):
    tree = _source_tree(root, receipts, "Bst", UPSTREAM, PEER)
    versions = {}
    for lid, file in FILES.items():
        for commit in (OLD, REVISIONS[lid], PEER):
            name = f"github/{commit[:8]}-{file}"
            if receipts[name]["url"] != f"{GIT}{UPSTREAM}/{commit}/data/beijing/{file}":
                raise ValueError(f"上游来源错误 {name}")
            if commit == PEER and tree["data/beijing/" + file] != _blob(root / name):
                raise ValueError(f"上游对象错误 {name}")
            doc = parse_line_json5(root / name)
            if doc["name"] != ("13号线" if lid == "L13" else "首都机场线"):
                raise ValueError("线路文件内容错误")
            versions[lid, commit] = doc
    return versions


def _html_boundaries(html, lid, station):
    raw = html.read_bytes().decode("gb18030", "replace")
    raw = re.sub(r"<(script|style).*?</\1>", " ", raw, flags=re.S | re.I)
    text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", raw)))
    section = re.search(r"站内一卡通网点\s+列车时刻表\s*(.*?)\s*服务设施", text)
    if not section or station not in text[: section.start()]:
        raise ValueError(f"未找到本站首末班表 {html.name}")
    headings = (
        {"西行": "13号线 东直门—西直门", "东行": "13号线 西直门—东直门"}
        if lid == "L13"
        else {"进城": "首都机场线 上行—市区", "出城": "首都机场线 下行—机场"}
    )
    result = {}
    source = section.group(1).strip()
    for dr, heading in reversed(list(headings.items())):
        leading, found, body = source.rpartition(heading)
        if not found:
            raise ValueError(f"公告方向无法识别 {html.name}")
        times = [service_clock(x) for x in re.findall(r"\d{1,2}:\d{2}", body)]
        if times:
            result[dr] = times
        source = leading.strip()
    return result


def _operator(root, receipts):
    bounds = published_boundaries(_load(root / "getTimeinfos.json")["data"])
    indexes, panels = {}, {}
    for line in _load(root / "lineStations.json")["data"]:
        if line["lineCnName"] not in ("13号线", "首都机场线"):
            continue
        code = "13" if line["lineCnName"] == "13号线" else "98"
        lid, _, up, down = CODES[code]
        for st in line["stations"]:
            name, loc = st["stationName"], str(st["accLocation"])
            detail = f"detail/{loc}.json"
            page = f"station-pages/{loc}" + ("-98" if code == "98" and name == "东直门" else "") + ".html"
            if (
                receipts[detail]["url"] != API + "getStationDetail?accLocation=" + loc
                or ("/line13/" if lid == "L13" else "/linejc/") not in receipts[page]["url"]
            ):
                raise ValueError("未关联正确车站页面")
            rendered = _html_boundaries(root / page, lid, name)
            data = _load(root / detail)["data"]
            for idx, dr in enumerate((up, down), 1):
                official = bounds.get((lid, name, dr))
                entries = [
                    r
                    for r in data["lines"]
                    if r["lineCode"] == code and r["direction"] == idx and r["firstTime"]
                ]
                if not official:
                    if entries or dr in rendered:
                        raise ValueError("官方站表方向缺失")
                    continue
                expect = {
                    (official["fullTo"], official["officialFullLast"]),
                    *(tuple(r) for r in official["short"]),
                }
                observed = {
                    (r["terminalStationName"], service_clock(r["lastTime"])) for r in entries if r["lastTime"]
                }
                values = rendered.get(dr, [])
                if (
                    not entries
                    or observed != expect
                    or any(service_clock(r["firstTime"]) != official["officialFirst"] for r in entries)
                    or values[:2] != [official["officialFirst"], official["officialFullLast"]]
                    or sorted(values[2:]) != sorted(v for _, v in official["short"])
                ):
                    raise ValueError(f"站点详情、HTML 与全线首页不一致 {name} {dr}")
                indexes[lid, name, dr] = dict(**official, detailKey=detail, stationPage=page)
            for o in data["station"]["trainSchedules"]:
                if o["lineCode"] != code:
                    continue
                k = f"images/{o['id']}.jpg"
                if (
                    o["stationNameCn"] != name
                    or k in panels
                    or unquote(receipts[k]["url"]) != unquote(o["imagePath"])
                ):
                    raise ValueError(f"方向图和车站映射不符 {k}")
                panels[k] = (lid, name)
    if len(indexes) != 40 or len(panels) != 78:
        raise ValueError("缺少方向站位或站图")
    return indexes, panels


def _expected_name(lid, station, dr, day):
    if lid == "L13":
        end = "东直门" if dr == "东行" else "西直门"
        return f"13号线-{station}站-{end}站方向-{day}.jpg"
    end = "北新桥" if dr == "进城" else "首都机场"
    suffix = "-周五" if day == "星期五" else ""
    return f"首都机场线-{station}站-{end}方向{suffix}.jpg"


def _events(table, names):
    events = {}
    by_id = {}
    for p in table["patterns"]:
        if p["lineId"] not in FILES:
            continue
        if p["boardLimit"] != len(p["nodes"]) or p["passing"] or len(p["routeNames"]) != 1:
            raise ValueError("新的停站模式需重新核对")
        for run in p["runs"]:
            if run[0] in by_id or run[1] != 0:
                raise ValueError("源事件重复或含意外接续")
            by_id[run[0]] = p, run
        for pos, node in enumerate(p["nodes"][:-1]):
            key = (node, p["direction"], p["dateGroup"])
            group = events.setdefault(key, [])
            group.extend(
                (run[pos + 2], run[0], p["routeNames"][0], names[p["nodes"][-1]]) for run in p["runs"]
            )
    return {k: sorted(v) for k, v in events.items()}, by_id


def _panel(src, proof, old, tree):
    key = old["sourceKey"]
    line, st, dr, day = (old[k] for k in ("lineId", "station", "direction", "dateGroup"))
    fname = _expected_name(line, st, dr, day)
    # Qinghe is the only station name in this audit that already ends in 站.
    if st.endswith("站"):
        fname = fname.replace(st + "站-", st + "-")
    path = "data/2026/2026-10/raw/bjsubway/images/" + fname
    archive_key = old["archiveKey"]
    if (
        unquote(proof[key]["url"]).split("/")[-1] != fname
        or proof[key]["sha256"] != old["imageSha256"]
        or proof[archive_key]["url"] != f"{GIT}{HISTORY}/{ARCHIVE_COMMIT}/" + quote(path)
        or proof[archive_key]["sha256"] != old["archiveSha256"]
        or tree[path] != _blob(src / archive_key)
    ):
        raise ValueError(f"日期组、原图或历史归档不匹配 {key}")


def _check_chain(lookup, stop, rows_, index):
    """Tie every affected position to the actual adjacent poster ordinals, including the next short stop."""
    k = stop["sourceKey"]
    for event in rows_:
        eid = event["firstEventId"]
        p, r = index[eid]
        i = p["nodes"].index(stop["node"])
        refs = []
        for j in (i - 1, i + 1):
            if not 0 <= j < len(p["nodes"]) - 1:
                continue
            row = lookup[p["nodes"][j], p["direction"], p["dateGroup"]]
            adj = row["boardings"][eid]
            if (j < i and adj >= event["posted"]) or (j > i and adj <= event["posted"]):
                raise ValueError(f"无法通过前后站图复核 {eid} {k}")
            refs.append(row["sourceKey"])
        if len(refs) != (1 if stop["lineId"] == "L13" else 2):
            raise ValueError("相邻站缺图")
        event["adjacentKeys"] = refs


def _verify_shared_segment(base):
    """T3 and T2 clocks are copied in the old source. Overlap does not prove same-train service."""
    scopes = {(p["direction"], p["dateGroup"]): p for p in base["patterns"] if p["lineId"] == "CAE"}
    checked = 0
    for day in ("平常日", "星期五"):
        towards, airport = scopes["进城", day], scopes["出城", day]
        if (
            towards["nodes"][:2] != airport["nodes"][-2:]
            or towards["nodes"][:2] != ["CAE:code:9827", "CAE:code:9825"]
            or towards["weekdays"] != airport["weekdays"]
        ):
            raise ValueError("首都机场线共享区间或日期组不一致")
        for a, b in zip(towards["runs"], airport["runs"], strict=True):
            if a[2:4] != b[-2:]:
                raise ValueError("航站楼旧表重叠范围不符")
            checked += 1
    if checked != 178:
        raise ValueError("航站楼重叠序号缺失")
    return checked


def _decision_record(station, change):
    record = {
        k: station[k]
        for k in ("lineId", "node", "station", "direction", "dateGroup", "sourceKey", "imageSha256")
    }
    # No full transcription of the operator chart in public Git.
    return {
        **record,
        **{k: change[k] for k in ("ordinal", "firstEventId", "route", "adjacentKeys", "disposition")},
        "deltaMinutes": change["posted"] - change["previous"],
        "eventSha256": _sha(encode(change)),
        "frozenRetimed": False,
    }


def build_review(work, graph, base):
    if _sha(encode(base)) != BASE:
        raise ValueError("未匹配冻结的 V11 时刻底表")
    root = work / "sources"
    sources = _gather(root)
    boundaries, links = _operator(root, sources)
    history = _source_tree(root, sources, "MN", HISTORY, ARCHIVE_COMMIT)
    versions = _versions(root, sources)
    prior = rows(STUDY / "station_replay.jsonl")
    if len(prior) != len(links) or set(k["sourceKey"] for k in prior) != set(links):
        raise ValueError("日期组、方向或车站缺失")
    names = {n["id"]: n["name"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    events, by_id = _events(base, names)
    lookup = {}
    for old in sorted(prior, key=lambda q: q["sourceKey"]):
        key = old["sourceKey"]
        lid, node, st, dr, day = (old[k] for k in ("lineId", "node", "station", "direction", "dateGroup"))
        _panel(root, sources, old, history)
        b = boundaries[lid, st, dr]
        if links[key] != (lid, st) or names[node] != st or b["detailKey"] != old["detailKey"]:
            raise ValueError(f"站位或方向未对齐 {key}")
        ordered = events[node, dr, day]
        original, revision, current = (
            _departures(versions[lid, h], st, dr, day) for h in (OLD, REVISIONS[lid], PEER)
        )
        if original != [(a, [role]) for a, _, role, _ in ordered] or revision != current:
            raise ValueError(f"新旧交路版本未逐站对齐 {key}")
        days = versions[lid, PEER]["date_groups"][day]["weekday"]
        if old["weekdays"] != days or any(by_id[eid][0]["weekdays"] != days for _, eid, _, _ in ordered):
            raise ValueError("运行图星期不符")
        if key in IMAGES:
            file = work / "transcriptions" / (Path(key).stem + ".json")
            transcript = _load(file)
            if (
                digest(file) != old["transcriptSha256"]
                or transcript["sourceKey"] != key
                or transcript["sourceSha256"] != old["imageSha256"]
                or [tuple(q) for q in transcript["observed"]] != current
            ):
                raise ValueError(f"转读、修订与本站原图不一致 {key}")
            minutes = [r[0] for r in transcript["observed"]]
        else:
            minutes = [t for t, _, _, _ in ordered]
        peer_minutes = [m for m, _ in current]
        if (
            minute_digest(minutes) != old["postedSha256"]
            or minute_digest(peer_minutes) != old["peerSha256"]
            or minute_digest([x[0] for x in ordered]) != old["baselineSha256"]
        ):
            raise ValueError(f"原图分钟摘要不符 {key}")
        differences = resolve_reading(ordered, minutes, current, b)
        if len(differences) != old["changes"]:
            raise ValueError("既有差异未逐条对应")
        row = dict(
            lineId=lid,
            station=st,
            node=node,
            direction=dr,
            dateGroup=day,
            weekdays=days,
            sourceKey=key,
            imageSha256=sources[key]["sha256"],
            archiveKey=old["archiveKey"],
            historicalImageSha256=old["archiveSha256"],
            detailKey=b["detailKey"],
            stationPage=b["stationPage"],
            peerKey=f"github/{PEER[:8]}-{FILES[lid]}",
            revisionKey=f"github/{REVISIONS[lid][:8]}-{FILES[lid]}",
            oldKey=f"github/{OLD[:8]}-{FILES[lid]}",
            boardingCount=len(ordered),
            observedMinutesSha256=minute_digest(minutes),
            peerMinutesSha256=minute_digest(peer_minutes),
            baselineMinutesSha256=old["baselineSha256"],
            roleSha256=_sha(encode(current)),
            officialFirst=b["officialFirst"],
            officialFullLast=b["officialFullLast"],
            officialLast=b["officialLast"],
            postedFirst=minutes[0],
            postedFullLast=max(m for m, (_, _, _, to) in zip(minutes, ordered) if to == b["fullTo"]),
            postedLast=minutes[-1],
            shortLastCount=len(b["short"]),
            decisions=differences,
            boardings={eid: m for m, (_, eid, _, _) in zip(minutes, ordered, strict=True)},
        )
        lookup[node, dr, day] = row
    clean, regions, decisions = [], [], []
    for row in lookup.values():
        changes = row["decisions"]
        _check_chain(lookup, row, changes, by_id)
        used = sum(d["disposition"] == "use_departure" for d in changes)
        clean.append(
            {k: v for k, v in row.items() if k not in ("boardings", "decisions")}
            | dict(differences=len(changes), used=used, held=len(changes) - used)
        )
        if changes:
            record = {
                k: row[k]
                for k in (
                    "lineId",
                    "station",
                    "node",
                    "direction",
                    "dateGroup",
                    "weekdays",
                    "sourceKey",
                    "imageSha256",
                    "boardingCount",
                    "observedMinutesSha256",
                    "baselineMinutesSha256",
                    "decisions",
                )
            }
            regions.append(record)
            decisions.extend(_decision_record(row, e) for e in changes)
    receipts = [sources[k] for k in sorted(sources)]
    ref = dict(**FLAGS, receiptsSha256=_sha(b"".join(map(encode, receipts))), stations=regions)
    used = sum(q["disposition"] == "use_departure" for q in decisions)
    summary = dict(
        asOf=DATE,
        serviceMonth=None,
        productionPromotionAllowed=False,
        routingEligible=False,
        baseTimetableSha256=BASE,
        receiptsSha256=ref["receiptsSha256"],
        referenceSha256=_sha(encode(ref)),
        posters=len(clean),
        matchedTerminalPairs=_verify_shared_segment(base),
        publicDirectionRows=len(boundaries),
        boardingCount=sum(r["boardingCount"] for r in clean),
        differences=len(decisions),
        used=used,
        held=len(decisions) - used,
        priorChartMatch=sum(q["imageSha256"] == q["historicalImageSha256"] for q in clean),
        distinctChangedRuns=len(set(r["firstEventId"] for r in decisions)),
        usedByLine=Counter(q["lineId"] for q in decisions if q["disposition"] == "use_departure"),
        activeRuns=len(set(r["firstEventId"] for r in decisions if r["disposition"] == "use_departure")),
    )
    result = dict(stations=clean, reference=ref, summary=summary, decisions=decisions, receipts=receipts)
    result["origin"] = check_origin_markers(base, result)
    validate_evidence(result)
    return result


def validate_evidence(result):
    ref, summary = result["reference"], result["summary"]
    changes = result["decisions"]
    scopes = {(r["lineId"], r["direction"], r["dateGroup"], r["node"]) for r in result["stations"]}
    if (
        len(scopes) != 78
        or summary["boardingCount"] != 12256
        or len(ref["stations"]) != 6
        or summary["usedByLine"] != {"L13": 269, "CAE": 136}
        or summary["matchedTerminalPairs"] != 178
        or summary["referenceSha256"] != _sha(encode(ref))
        or summary["receiptsSha256"] != _sha(b"".join(map(encode, result["receipts"])))
        or summary["receiptsSha256"] != ref["receiptsSha256"]
        or Counter(r["disposition"] for r in changes)
        != {"use_departure": 405, "hold_first": 2, "hold_short_last": 2, "hold_full_last": 2}
    ):
        raise ValueError("核验覆盖、状态或文件指纹不符")
    if len({(e["firstEventId"], e["node"]) for e in changes}) != 411:
        raise ValueError("核验事件重复")
    for day, count in (("平常日", 32), ("星期五", 36)):
        ids = Counter(e["firstEventId"] for e in changes if e["lineId"] == "CAE" and e["dateGroup"] == day)
        if len(ids) != count or set(ids.values()) != {2}:
            raise ValueError("航站楼与三元桥必须成对复核")


def write_review(work, report, output=REPORTS):
    output.mkdir(exist_ok=True, parents=True)
    validate_evidence(report)
    for file, key in [
        ("event_decisions", "decisions"),
        ("receipts", "receipts"),
        ("station_evidence", "stations"),
        ("origin_trace", "origin"),
    ]:
        (output / (file + ".jsonl")).write_bytes(b"".join(map(encode, report[key])))
    (output / "summary.json").write_text(
        json.dumps(report["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    (work / ASSET).write_bytes(encode(report["reference"]))


def apply_reference(base, reference, active):
    """Compose exact departures in memory; immutable V11 and previous references are inputs."""
    from .station_trials import trial_view

    if _sha(encode(base)) != BASE or _sha(encode(reference)) != PIN:
        raise ValueError("发车补充表或 V11 底表与核验版本不符")
    if any(
        k not in reference or type(reference[k]) is not type(value) or reference[k] != value
        for k, value in FLAGS.items()
    ):
        raise ValueError("时刻证据语义或适用范围不正确")
    if [p for p in base["patterns"] if p["lineId"] in FILES] != [
        p for p in active["patterns"] if p["lineId"] in FILES
    ]:
        raise ValueError("先前的视图已改动同一线路")
    gaps = {r["sourceKey"]: r for r in active["boardingGaps"] if r["lineId"] in FILES}
    if set(gaps) != IMAGES:
        raise ValueError("待核事件与本次范围不匹配")
    changes = []
    retained = {}
    for station in reference["stations"]:
        key = station["sourceKey"]
        old = gaps[key]
        records = station["decisions"]
        if (
            any(old[k] != station[k] for k in ("lineId", "dateGroup", "node", "direction"))
            or sorted(r["firstEventId"] for r in records) != old["firstEventIds"]
            or minute_digest(sorted((r["firstEventId"], r["previous"]) for r in records))
            != old["eventMinutesSha256"]
        ):
            raise ValueError("撤销的预警与原始事件或时钟不符")
        pending = []
        for entry in records:
            if entry["disposition"] == "use_departure":
                changes.append(
                    dict(
                        sourceKey=key,
                        node=station["node"],
                        direction=station["direction"],
                        dateGroup=station["dateGroup"],
                        lineId=station["lineId"],
                        firstEventId=entry["firstEventId"],
                        previous=entry["previous"],
                        observed=entry["posted"],
                    )
                )
            else:
                pending.append((entry["firstEventId"], entry["previous"]))
        if pending:
            retained[key] = {
                **old,
                "firstEventIds": sorted(e for e, _ in pending),
                "eventMinutesSha256": minute_digest(sorted(pending)),
            }
    result = trial_view(active, changes)
    result["boardingGaps"] = [
        retained.get(q["sourceKey"], q)
        for q in active["boardingGaps"]
        if q["sourceKey"] not in gaps or q["sourceKey"] in retained
    ]
    validate_gaps(result, result["boardingGaps"])
    return result


def network_view(assets):
    from .line10_loop import active_view

    previous = active_view(assets)
    if not (assets / ASSET).exists():
        return previous
    return apply_reference(_load(assets / "network_timetable.json"), _load(assets / ASSET), previous)


def check_origin_markers(base, report):
    """Route marker presence is orthogonal to departure-minute evidence."""
    keys = {s["sourceKey"]: s for s in report["stations"] if s["lineId"] == "L13"}
    readings = rows(REPORTS / "marker_readings.jsonl")
    if len(readings) != 64 or {s["sourceKey"] for s in readings} != set(keys):
        raise ValueError("始发色标未覆盖所有站图")
    events = service_departures(base)
    roles = {r[0]: p["routeNames"][0] for p in base["patterns"] if p["lineId"] == "L13" for r in p["runs"]}
    result = []
    for reading in readings:
        panel = keys[reading["sourceKey"]]
        if (
            any(panel[k] != reading[k] for k in ("station", "direction", "dateGroup", "imageSha256"))
            or panel["boardingCount"] != reading["count"]
        ):
            raise ValueError("始发标记检查与站图不匹配")
        lines = events[panel["node"], panel["direction"], panel["dateGroup"]]
        sequence = sorted((when, eid) for eid, when in lines.items())
        selected = {r["ordinal"]: r for r in reading["selected"]}
        expected = []
        for i, (when, eid) in enumerate(sequence, 1):
            if i in selected:
                observed = selected[i]
                if (
                    observed["firstEventId"] != eid
                    or roles[eid] != "霍营出库车"
                    or panel["direction"] != "西行"
                ):
                    raise ValueError("霍营始发色标对应的班次序号错误")
                result.append(
                    dict(
                        firstEventId=eid,
                        sourceKey=panel["sourceKey"],
                        imageSha256=panel["imageSha256"],
                        dateGroup=panel["dateGroup"],
                        station=panel["station"],
                        minute=when,
                        marker=observed["marker"],
                        timeChanged=False,
                        identity="inferred",
                    )
                )
            if (
                reading["hasRouteLegend"]
                and roles[eid] != "全程车"
                and not (i in selected and selected[i]["marker"] == "not_shown")
            ):
                expected.append(i)
        if (
            reading["screenedColored"] != len(expected)
            or minute_digest(expected) != reading["coloredOrdinalsSha256"]
        ):
            raise ValueError("图例与候选交路仍有未解释的色标差异")
    if Counter(r["marker"] for r in result) != {"huoying_origin": 4, "not_shown": 13, "no_key": 1}:
        raise ValueError("色标证据不全")
    return sorted(result, key=lambda r: (r["firstEventId"], r["minute"]))


def _origin_findings(queue, sources):
    findings = rows(REPORTS / "origin_trace.jsonl")
    for eid in sorted(set(r["firstEventId"] for r in findings)):
        chain = [r for r in findings if r["firstEventId"] == eid]
        (longze,) = (r for r in chain if r["station"] == "龙泽")
        queue.append(
            dict(
                queueId=f"p0-l13-origin-{eid}",
                lineId="L13",
                direction="西行",
                dateGroup=longze["dateGroup"],
                station="龙泽",
                toStation="西直门",
                eventIds=[eid],
                issueType="missing_train_origin_marker",
                currentCandidate=dict(
                    fromMinute=longze["minute"],
                    inferredOrigin="霍营",
                    retimed=False,
                    warningAtBoarding=False,
                    markerMissing=sum(r["marker"] == "not_shown" for r in chain),
                ),
                sourceCandidates=[
                    sources[k]
                    for k in [
                        *(r["sourceKey"] for r in chain),
                        "github/TODO.md",
                        "github/17a3c350-line13.json5",
                    ]
                ],
                reviewStatus="inferred_origin_no_time_change",
                conclusion="preserve_minute_and_station_scope_no_inferred_extra_service",
                manualReview=dict(
                    checkedOn=DATE,
                    physicalTripConfirmed=False,
                    secondsEvidence=False,
                    note="霍营、回龙观可见霍营始发色标，龙泽及后续部分站图没有相同标记。不增开班次。",
                ),
            )
        )


def apply_to_queue(queue, base, ref):
    """Keep exact historical event IDs and distinguish retained warnings from usable departures."""
    apply_reference(base, ref, base)
    if digest(REPORTS / "receipts.jsonl") != ref["receiptsSha256"]:
        raise ValueError("公开证据与安装包版本不一致")
    panels = {p["sourceKey"]: p for p in rows(REPORTS / "station_evidence.jsonl")}
    sources = {q["key"]: q for q in rows(REPORTS / "receipts.jsonl")}
    waiting = {r["sourceKey"]: r for r in ref["stations"]}
    for item in queue:
        if item["lineId"] not in FILES or item["issueType"] != "poster_sequence_difference":
            continue
        key = item["sourceCandidates"][0]["key"]
        review = waiting.pop(key)
        doc = panels[key]
        if (
            sorted(item["eventIds"]) != sorted(c["firstEventId"] for c in review["decisions"])
            or doc["imageSha256"] != review["imageSha256"]
            or any(item[k] != review[k] for k in ("station", "lineId", "direction", "dateGroup"))
        ):
            raise ValueError("复核事件编号、站图或日期组不匹配")
        held = [q for q in review["decisions"] if q["disposition"] != "use_departure"]
        item["reviewStatus"] = "held_published_boundaries" if held else "adopted_station_minutes"
        item["conclusion"] = (
            "use_reviewed_departures_except_first_full_and_short_boundaries"
            if held
            else "use_inbound_departures_only_preserve_outbound_terminal"
        )
        item["currentCandidate"].update(
            retimed=False,
            appliedBoardings=doc["used"],
            warningAtBoarding=bool(held),
            warningEventIds=[c["firstEventId"] for c in held],
            retainedBoundaries=[
                dict(
                    firstEventId=c["firstEventId"],
                    summary=c["previous"],
                    poster=c["posted"],
                    reason=c["disposition"],
                )
                for c in held
            ],
        )
        item["manualReview"] = dict(
            checkedOn=DATE,
            serviceMonthProven=False,
            physicalTripConfirmed=False,
            secondsEvidence=False,
            terminalArrivalConfirmed=False,
            confirmedPosterOrder=True,
            defaultApplied=True,
            minuteViewOnly=True,
            observedImageSha256=doc["imageSha256"],
            note=(
                "东行普通发车按站图试算，首班及两个终点的末班保留较早值和预警。"
                if held
                else "仅核对进城发车分钟，不把 2 号航站楼进城发车替代出城终点到达。"
            ),
        )
        keys = [
            key,
            doc["detailKey"],
            doc["stationPage"],
            "getTimeinfos.json",
            doc["archiveKey"],
            doc["oldKey"],
            doc["revisionKey"],
            doc["peerKey"],
        ]
        keys.extend(neighbor for r in review["decisions"] for neighbor in r["adjacentKeys"])
        item["sourceCandidates"] = [sources[k] for k in dict.fromkeys(keys)]
    if waiting:
        raise ValueError("站图差异未关联原队列")

    _origin_findings(queue, sources)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--output", type=Path, default=REPORTS)
    args = parser.parse_args()
    base = _load(args.assets / "network_timetable.json")
    results = build_review(args.work, _load(args.assets / "beijing_route_candidate.json"), base)
    apply_reference(base, results["reference"], base)
    write_review(args.work, results, args.output)
    print(results["summary"])
