"""Rebuild the December 27 research layer from pinned, local public-source snapshots.

No downloads during builds. The V6/V9 inputs remain immutable. A matching
station minute is not a dated arrival, nor a physical vehicle identifier.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .beijing_route_candidate import _coverage, attach_planner_observations
from .json5_adapter import parse_json5, parse_line_json5
from .network_timetable import GRAPH, _passenger_edges, _patterns, _walks, compile_base
from .official_crosscheck import LINES, compare_boundaries, operator_plan, service_clock
from .operator_map import build_operator_map
from .operator_route_observations import read_archive
from .service_day import Departure, explicit_schedule

ARCHIVE = Path("data/staging/p0-2026-12-27")
PUBLIC = Path("data/sources/p0_2026-12-27")
DATE = "2026-12-27"
UPSTREAM = "2094b51c96880e24ba1ceaca97dad3a79d23bb65"
CODE_IDS = {k: v[0] for k, v in LINES.items()}
PENDING = "publicly_viewable_reuse_permission_pending_review"


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(document):
    return (
        json.dumps(document, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode("utf8")


def verified_sources(directory):
    receipts = {}
    for row in rows(PUBLIC / "receipts.jsonl"):
        key = row["key"]
        if key in receipts or not (directory / key).resolve().is_relative_to(directory.resolve()):
            raise ValueError(f"重复或越界的原始资料 {key}")
        if digest(directory / key) != row["sha256"]:
            raise ValueError(f"原始资料指纹不符 {key}")
        if key.startswith("github/") and f"/{UPSTREAM}/" not in row["url"]:
            raise ValueError("开源版本不一致")
        receipts[key] = row
    return receipts


def _new_events(payload, line_id, base):
    """Supplemental event IDs use a reserved range and deterministic station order."""
    if set(payload["date_groups"]) != {"工作日", "双休日"}:
        raise ValueError("补充时刻日期组变化")
    events = {}
    for stop in payload["stations"]:
        name = stop["name"]
        for direction, rule in payload["timetable"][name].items():
            derived = rule.get("derive_from")
            if derived:
                if set(derived) != {"station", "offset"}:
                    raise ValueError("未复核的终点派生规则")
                rule = payload["timetable"][derived["station"]][direction]
            for group, spec in rule.items():
                schedule = explicit_schedule(spec, payload["train_routes"][direction])
                for minute, routes in schedule.values():
                    eid = base + len(events)
                    events[eid] = Departure(
                        eid,
                        line_id,
                        name,
                        direction,
                        group,
                        minute + (derived["offset"] if derived else 0),
                        routes,
                        "inherited" if derived else "explicit",
                    )
    return events


def _verify_charts(events, line, checks):
    # Terminal stamps are excluded: a train arriving at its terminus is
    # not a passenger departure on the chart at that station.
    values = defaultdict(list)
    for event in events.values():
        if event.derivation != "explicit":
            continue
        if line == "L14":
            if event.station != "红庙":
                continue
            marker = (
                "G"
                if "丽泽商务区小交路" in event.routes
                else "Y" if "大瓦窑回库车" in event.routes else ""
            )
        else:
            if event.station + "回库车" in event.routes:
                continue
            marker = int(any(name.endswith("回库车") for name in event.routes))
        values[event.station, event.direction, event.date_group].append(
            (event.minute, marker, event.event_id)
        )
    withheld = {}
    for row in checks:
        if row["lineId"] != line:
            continue
        key = row["station"], row["direction"], row["dateGroup"]
        entries = values.pop(key)
        reading = [(m, mark) for m, mark, _ in entries]
        for m, mark in row["unmatchedCandidate"]:
            reading.remove((m, mark))
            (eid,) = [eid for value, color, eid in entries if (value, color) == (m, mark)]
            withheld[eid] = row["sourceKey"]
        # Reconstruct the independent reading for verification only. Never
        # copy the unmatched minutes into a chain.
        reading.extend(map(tuple, row["unmatchedChart"]))
        encoded = json.dumps(sorted(reading), separators=(",", ":")).encode()
        if len(reading) != row["count"] or hashlib.sha256(encoded).hexdigest() != row["readingSha256"]:
            raise ValueError(f"逐站时刻与复核记录不符 {key}")
    if values:
        raise ValueError(f"缺少逐站时刻图 {line}")
    return withheld


def _insert_hongmiao(originals, updated):
    """Keep every existing L14 minute and V6 origin ID, only insert the new stop."""

    def signature(p, run):
        pairs = tuple(
            (node, value)
            for node, value in zip(p["nodes"], run[2:], strict=True)
            if node != "L14:track:红庙"
        )
        return p["direction"], p["dateGroup"], tuple(p["routeNames"]), pairs

    old = {}
    for p in originals:
        if p["lineId"] == "L14":
            for run in p["runs"]:
                key = signature(p, run)
                if key in old:
                    raise ValueError("14号线原班次有歧义")
                old[key] = run[:2]
    for p in updated:
        for run in p["runs"]:
            run[:2] = old.pop(signature(p, run))
    if old:
        raise ValueError("14号线存在未对齐的原班次")


def _supplement(graph, timetable, directory):
    checks = rows(PUBLIC / "chart_checks.jsonl")
    rides = set(_passenger_edges(graph))
    held = timetable["withheldDetails"]
    added = []
    for line, base in (("L14", 1000000), ("L22", 2000000)):
        payload = parse_line_json5(directory / "github" / f"line{line[1:]}.json5")
        events = _new_events(payload, line, base)
        invalid = _verify_charts(events, line, checks)
        nodes = {
            s["name"]: s["id"]
            for s in graph["nodes"]
            if s["lineId"] == line and s["canBoardInCandidate"]
        }
        issues = []
        patterns = list(_patterns(payload, line, events, nodes, rides, Counter(), issues))
        if issues:
            raise ValueError(f"新增交路不完整 {issues[0]}")
        if line == "L14":
            if invalid:
                raise ValueError("红庙逐站记录存在冲突")
            _insert_hongmiao(timetable["patterns"], patterns)
        else:
            # An uncertain intermediate minute quarantines the entire run.
            lookup = {(e.station, e.direction, e.date_group, e.minute): e for e in events.values()}
            names = {v: k for k, v in nodes.items()}
            for pattern in patterns:
                retained = []
                for run in pattern["runs"]:
                    stops = [
                        lookup[names[node], pattern["direction"], pattern["dateGroup"], minute]
                        for node, minute in zip(pattern["nodes"], run[2:], strict=True)
                    ]
                    conflicts = [e for e in stops if e.event_id in invalid]
                    if conflicts:
                        held.append(
                            dict(
                                lineId=line,
                                direction=pattern["direction"],
                                dateGroup=pattern["dateGroup"],
                                routeNames=pattern["routeNames"],
                                reason="official_chart_conflict",
                                firstMinute=run[2],
                                fromStation=stops[0].station,
                                toStation=stops[-1].station,
                                heldEventIds=[e.event_id for e in stops],
                                conflicts=[
                                    dict(
                                        eventId=e.event_id,
                                        station=e.station,
                                        minute=e.minute,
                                        sourceKey=invalid[e.event_id],
                                    )
                                    for e in conflicts
                                ],
                            )
                        )
                    else:
                        retained.append(run)
                pattern["runs"] = retained
        added.extend(patterns)
    timetable["patterns"] = [p for p in timetable["patterns"] if p["lineId"] != "L14"] + added
    timetable["withheld"] = dict(Counter(r["reason"] for r in held))


def _current_network(graph, directory, receipts, boundaries):
    archive = read_archive(directory / "routes-full")
    if archive["source"]["map_sha256"] != receipts["xml"]["sha256"]:
        raise ValueError("查询站序与地图版本不一致")
    for obs in archive["observations"]:
        source = receipts["routes-full/" + obs["rawFile"]]
        if (
            obs["status"] != "matched"
            or source["url"] != obs["url"]
            or source["sha256"] != obs["sha256"]
        ):
            raise ValueError("官方站序观测未通过复核")
    by_id = {n["id"]: n for n in graph["nodes"]}
    renamed = by_id["L6:code:665"]
    if renamed["name"] != "通州北关":
        raise ValueError("需要冻结版 6 号线")
    renamed.update(name="运河商务区", aliases=["通州北关"], sourceId="rename")
    by_id["L14:track:红庙"].update(
        canBoardInCandidate=True, passengerStatus="in_service", sourceId="notice"
    )
    (line,) = [l for l in boundaries if l["lineCode"] == "22"]
    ordered = {}
    for row in line["flTimes"]:
        station = row["stationName"]
        node = f"L22:code:{row['stationCode']}"
        ordered[station] = node
        graph["nodes"].append(
            dict(
                id=node,
                name=station,
                lineId="L22",
                passengerStatus="in_service",
                canBoardInCandidate=True,
                sourceId="getTimeinfos",
            )
        )
    graph["lines"].append(dict(id="L22", name="22号线", orderedNodeIds=list(ordered.values())))
    # Each direction must appear independently in the planner archive.
    observed = set()
    for obs in archive["observations"]:
        if obs["expectedLineCode"] != "22":
            continue
        for s in obs["edges"]:
            pair = ordered[s["fromStation"]], ordered[s["toStation"]]
            if pair in observed:
                continue
            observed.add(pair)
            graph["rideEdges"].append(
                {
                    "from": pair[0],
                    "to": pair[1],
                    "kind": "ride",
                    "distanceM": None,
                    "evidence": [
                        dict(type="operator_observed_order", url=obs["url"], sha256=obs["sha256"])
                    ],
                }
            )
    if len(ordered) != 20 or len(observed) != 38:
        raise ValueError("22 号线站序覆盖不完整")
    graph["asOf"] = DATE
    for key in [
        "notice",
        "rename",
        "getTimeinfos",
        "bjmoa",
        "mtr-red",
        "tr22",
        "official/pingguoyuan",
        "official/universal",
        "official/beixinqiao",
        "official/through-announcement",
        "official/muxidi",
    ]:
        item = receipts[key]
        graph["sources"].append(
            dict(
                id=key,
                url=item["url"],
                sha256=item["sha256"],
                collectedAt=item["collectedAt"],
                licenseStatus=PENDING,
                evidenceLevel="A",
            )
        )
    graph["inputs"]["plannerObservations"] = dict(
        manifestSha256=digest(directory / "routes-full/source.json"),
        mapSha256=receipts["xml"]["sha256"],
        observationCount=len(archive["observations"]),
    )
    attach_planner_observations(graph, CODE_IDS, archive)
    if graph["unmatchedPlannerObservations"] or graph["summary"]["conflictingPlannerTimes"]:
        raise ValueError("官方路径与候选路网不匹配")


def planner_transfers(directory, receipts):
    hits = defaultdict(list)
    for key in sorted(receipts):
        if not key.startswith(("transfer/", "more/", "od/")):
            continue
        answer = json.loads((directory / key).read_bytes())
        if answer["result"] != "success":
            continue
        for f in answer["fangan"]:
            for step in operator_plan(f)["transfers"]:
                a, b = step["from"], step["to"]
                hits[a, b].append(dict(sourceKey=key, plannerGapSec=step["plannerGapSec"]))
    return hits


def _link_transfers(graph, hits, directory):
    station_ids = {(s["lineId"], s["name"]): s["id"] for s in graph["nodes"]}
    edges = {(e["from"], e["to"]): e for e in graph["transferEdges"]}
    new_links = {"红庙": "14", "管庄": "01", "北运河东": "06", "运河商务区": "06"}
    # Only lift conditional topology when *that direction* appears in the
    # operator's plan. No symmetric station-name matching.
    for ((a, station), (b, dest)), observations in sorted(hits.items()):
        if dest != station:
            continue
        x, y = station_ids[CODE_IDS[a], station], station_ids[CODE_IDS[b], dest]
        existing = edges.get((x, y)) or edges.get((y, x))
        new = {a, b} == {"22", new_links.get(station)}
        if not new and (not existing or existing["transferType"] != "in_station"):
            continue
        if (x, y) not in edges:
            edge = {
                "from": x,
                "to": y,
                "kind": "transfer",
                "transferType": "in_station",
                "availableForTopologyQuery": True,
                "evidence": [],
            }
            graph["transferEdges"].append(edge)
            edges[x, y] = edge
        edge = edges[x, y]
        edge["availableForTopologyQuery"] = True
        edge["evidence"].append(
            dict(
                sourceType="official_transfer_link",
                kind="in_station",
                hasConditions=False,
                sourceIds=[observations[0]["sourceKey"]],
            )
        )
    # Parallel lines can transfer at more than one site. Shortest-path
    # queries need not expose a transfer at their common terminus.
    for station, a, b, publication, text in [
        ("苹果园", "L6", "S1", "official/pingguoyuan", "三线无缝换乘"),
        ("环球度假区", "L1-BT", "L7", "official/universal", "通过共用站厅与相邻线形成换乘"),
    ]:
        if text not in (directory / publication).read_text("utf8"):
            raise ValueError(f"换乘说明未通过校验 {station}")
        for start, end in ((a, b), (b, a)):
            edge = edges[station_ids[start, station], station_ids[end, station]]
            if edge["transferType"] != "in_station":
                raise ValueError(f"换乘类型不匹配 {station}")
            edge["evidence"].append(
                dict(
                    sourceType="official_transfer_link",
                    kind="in_station",
                    hasConditions=False,
                    sourceIds=[publication],
                    scope="station_interchange",
                )
            )
    # Direct estimates from the fixed MIT source; the row range is distinct
    # from the original SQLite IDs. No observed planner gap becomes a walk.
    metadata = parse_json5(directory / "github/metadata.json5")
    for i, (station, code) in enumerate(new_links.items()):
        x, y = station_ids[CODE_IDS[code], station], station_ids["L22", station]
        if (x, y) not in edges or (y, x) not in edges:
            raise ValueError(f"缺少独立换乘证据 {station}")
        for j, payload in enumerate(metadata["transfers"][station]):
            key = (x, y) if payload["to"] == "22号线" else (y, x)
            edges[key]["evidence"].append(
                dict(
                    sourceType="github_candidate",
                    kind="in_station",
                    sourceRowId=22000 + 10 * i + j,
                    sourceIds=["github/metadata.json5"],
                    hasConditions="from_direction" in payload or "to_direction" in payload,
                    payload=payload,
                )
            )
    graph["reachability"] = _coverage(
        {s["id"]: s for s in graph["nodes"]}, graph["rideEdges"], graph["transferEdges"]
    )
    for key in ("nodes", "lines", "rideEdges", "transferEdges"):
        graph["summary"][key] = len(graph[key])


def _reviewed_walks(graph):
    walks = list(_walks(graph))
    by_pair = {(w["fromNode"], w["toNode"]): w for w in walks}
    edges = {(e["from"], e["to"]): e["evidence"] for e in graph["transferEdges"]}
    for (a, b), w in by_pair.items():
        if w["seconds"] is not None or w["topologyStatus"] != "official_confirmed":
            continue
        if {a.split(":")[0], b.split(":")[0]} in ({"FS", "YF"}, {"YZ", "YZ-T1"}):
            continue  # Pending same-month measurement, never turn 0 into a free transfer.
        for reverse in (False, True):
            source = edges.get((b, a) if reverse else (a, b), [])
            choices = []
            for item in source:
                if item["sourceType"] != "github_candidate" or item["kind"] != "in_station":
                    continue
                p = item["payload"]
                if p.get("apply_time") or p["minutes"] <= 0:
                    continue
                seconds = p["minutes"] * 60
                if int(seconds) != seconds:
                    raise ValueError("换乘估值精度不支持")
                choice = dict(seconds=int(seconds), sourceRowId=item["sourceRowId"])
                for attr, key in (
                    ("from_direction", "toDirection" if reverse else "fromDirection"),
                    ("to_direction", "fromDirection" if reverse else "toDirection"),
                ):
                    if attr in p:
                        choice[key] = p[attr]
                choices.append(choice)
            if choices:
                basis = "github_spec_reverse" if reverse else "github_candidate"
                # A positive upper estimate is used for unmatched/zero cases,
                # not a claim that the actual walk has been measured.
                w.update(
                    max(choices, key=lambda x: x["seconds"]),
                    basis=basis,
                    status="reverse_estimate" if reverse else "source_estimate",
                    sourceRowIds=sorted(c["sourceRowId"] for c in choices),
                    evidenceSourceTypes=sorted(set(w["evidenceSourceTypes"]) | {basis}),
                )
                w.pop("fromDirection", None)
                w.pop("toDirection", None)
                if any("fromDirection" in c or "toDirection" in c for c in choices):
                    w["directionEstimates"] = choices
                break
    nodes = {(s["lineId"], s["name"]): s["id"] for s in graph["nodes"]}
    for source, station, a, b, start, end, *optional in json.loads(
        (PUBLIC / "transfer_windows.json").read_bytes()
    )["rules"]:
        window = dict(
            startMinute=service_clock(start),
            endMinute=service_clock(end),
            sourceKey=source,
            basis=optional[1] if len(optional) > 1 else "published",
        )
        if optional and optional[0]:
            window["toDirection"] = optional[0]
        w = by_pair[nodes[a, station], nodes[b, station]]
        w.setdefault("entryWindows", []).append(window)
    return walks


def boundary_references(graph, checks):
    nodes = {(s["lineId"], s["name"]): s["id"] for s in graph["nodes"]}
    grouped = {}
    for r in checks:
        if r["status"] in {"no_public_boundary", "terminal_only", "no_candidate_boarding"}:
            continue
        if r["status"] == "match" and not r["short"] and r["sourceKey"] == "getTimeinfos":
            continue
        node = nodes[r["lineId"], r["station"]]
        ref = dict(
            node=node,
            direction=r["direction"],
            first=r["officialFirst"],
            fullLast=r["officialFullLast"],
            fullTo=r["fullTo"],
            short=list(map(list, r["short"])),
            sourceKey=r["sourceKey"],
            status=r["status"],
        )
        key = encode(ref)
        grouped.setdefault(key, dict(ref, weekdays=[]))["weekdays"].extend(
            [1, 2, 3, 4] if r["day"] == 1 else [r["day"]]
        )
    return list(grouped.values())


def through_services(graph, table, receipts):
    """Only match services labelled at both ends and across the shared station.

    The 2023 notice explains the service, not its current train count. Match
    today's chart markers to the two existing sets of original run IDs. No
    virtual walk, new timetable event or interpolated arrival is created.
    """
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    observations = rows(PUBLIC / "through_charts.jsonl")
    patterns = [p for p in table["patterns"] if p["routeNames"] == ["房-9跨线车"]]
    for line, other in (("FS", "L9"), ("L9", "FS")):
        (first,) = [p for p in patterns if p["lineId"] == line and names[p["nodes"][-1]] == "郭公庄"]
        (second,) = [p for p in patterns if p["lineId"] == other and names[p["nodes"][0]] == "郭公庄"]
        if any(
            p["dateGroup"] != "工作日"
            or p["weekdays"] != [1, 2, 3, 4, 5]
            or p["passing"]
            or len(p["nodes"]) != p["boardLimit"]
            for p in (first, second)
        ):
            raise ValueError("跨线交路日期或站序不符")
        markers = [r for r in observations if r["startLine"] == line]
        sites = [(p, i) for p in (first, second) for i in range(len(p["nodes"]) - 1)]
        keys = []
        conflicts = defaultdict(list)
        for row, (p, i) in zip(markers, sites, strict=True):
            minutes = [run[i + 2] for run in p["runs"]]
            for conflict in row["conflicts"]:
                rank = conflict["ordinal"] - 1
                if (
                    rank < 0
                    or rank >= len(minutes)
                    or minutes[rank] != conflict["candidateMinute"]
                    or conflict["candidateMinute"] == conflict["chartMinute"]
                ):
                    raise ValueError(f"跨线差异未对应原始时刻 {row['station']}")
                minutes[rank] = conflict["chartMinute"]
                conflicts[rank].append(
                    {
                        **conflict,
                        "node": p["nodes"][i],
                        "station": row["station"],
                        "sourceKey": row["sourceKey"],
                    }
                )
            measured = hashlib.sha256(json.dumps(minutes, separators=(",", ":")).encode()).hexdigest()
            if (
                row["sourceKey"] not in receipts
                or row["station"] != names[p["nodes"][i]]
                or row["dateGroup"] != p["dateGroup"]
                or row["routeName"] not in p["routeNames"]
                or row["markerMinutesSha256"] != measured
                or row["count"] != len(minutes)
            ):
                raise ValueError(f"跨线图例与原始表不符 {row['station']}")
            keys.append(row["sourceKey"])
        for rank, (a, b) in enumerate(zip(first["runs"], second["runs"], strict=True)):
            if a[-1] != b[2]:
                raise ValueError("跨线衔接时刻不符")
            row = dict(
                firstEventId=a[0],
                nextEventId=b[0],
                fromNode=first["nodes"][-1],
                toNode=second["nodes"][0],
                seamMinute=b[2],
                routeName="房-9跨线车",
                dateGroup="工作日",
                sourceKeys=keys,
                status="poster_matched_candidate",
            )
            if conflicts[rank]:
                row.update(status="withheld_station_minute_conflict", conflicts=conflicts[rank])
            yield row


def refresh(directory=ARCHIVE):
    from .p0_evidence import validate_gaps, verify_inventory

    receipts = verified_sources(directory)
    boundaries = json.loads((directory / "getTimeinfos").read_bytes())["data"]
    schematic = build_operator_map(directory / "xml")
    schematic["generatedAt"] = receipts["xml"]["collectedAt"]
    graph = json.loads(GRAPH.read_bytes())
    _current_network(graph, directory, receipts, boundaries)
    _link_transfers(graph, planner_transfers(directory, receipts), directory)
    table = compile_base()
    _supplement(graph, table, directory)
    table["walks"] = _reviewed_walks(graph)
    table["auditStatus"] = "p0_crosschecked_2026-12-27"
    table["sourceId"] = "beijing_p0_replay_20261227"
    table["baseAsOf"] = "2026-12-08"
    table["asOf"] = DATE
    table["inputSha256"]["base_graph"] = table["inputSha256"][GRAPH.name]
    table["inputSha256"][GRAPH.name] = hashlib.sha256(encode(graph)).hexdigest()
    table["inputSha256"].update(
        {
            p.name: digest(p)
            for p in (
                PUBLIC / "receipts.jsonl",
                PUBLIC / "chart_checks.jsonl",
                PUBLIC / "transfer_windows.json",
                PUBLIC / "boarding_disputes.jsonl",
                PUBLIC / "through_charts.jsonl",
                PUBLIC / "poster_inventory.jsonl",
                PUBLIC / "boarding_gaps.jsonl",
                PUBLIC / "peer_versions.jsonl",
                directory / "github/metadata.json5",
                directory / "github/line14.json5",
                directory / "github/line22.json5",
                directory / "getTimeinfos",
            )
        }
    )
    checks = list(compare_boundaries(graph, table, boundaries))
    table["boundaryReferences"] = boundary_references(graph, checks)
    table["entryAdvice"] = []
    for line, key in (("L19", "moa/bounds-16"), ("YF", "moa/bounds-24"), ("L22", "bjmoa")):
        publication = re.sub(r"\s+|<[^>]+>", "", (directory / key).read_text("utf8"))
        if key not in receipts or "请在末班车离站前10分钟入闸" not in publication:
            raise ValueError(f"入闸提示缺少原文 {line}")
        table["entryAdvice"].append(dict(lineId=line, leadMinutes=10, enforced=False, sourceKey=key))
    links = list(through_services(graph, table, receipts))
    table["throughServices"] = [r for r in links if not r.get("conflicts")]
    table["withheldThroughServices"] = [r for r in links if r.get("conflicts")]
    photos = rows(PUBLIC / "poster_inventory.jsonl")
    verify_inventory(photos, directory)
    index = {p["key"]: p for p in photos}
    table["boardingGaps"] = rows(PUBLIC / "boarding_gaps.jsonl")
    validate_gaps(table, table["boardingGaps"])
    for row in table["boardingGaps"]:
        evidence = index[row["sourceKey"]]
        if (
            evidence.get("peerStatus") != "matches_later_reference"
            or evidence["status"] != "operator_conflict"
            or any(evidence[k] != row[k] for k in ("lineId", "direction", "dateGroup"))
        ):
            raise ValueError(f"上车分钟预警缺少站图和对照来源 {row['sourceKey']}")
    table["boardingDisputes"] = rows(PUBLIC / "boarding_disputes.jsonl")
    for row in table["boardingDisputes"]:
        if not set(row["sourceKeys"]) <= receipts.keys():
            raise ValueError("争议班次缺少原文指纹")
        (pattern,) = [
            p
            for p in table["patterns"]
            if p["dateGroup"] == row["dateGroup"]
            and p["direction"] == row["direction"]
            and p["nodes"][0] == row["node"]
            and p["runs"][-1][0] == row["firstEventId"]
        ]
        if [run[2] for run in pattern["runs"][-2:]] != [row["chartLast"], row["publishedLast"]]:
            raise ValueError("争议班次与候选时刻不对应")
    if any(r["status"] != "match" for r in checks if r["lineId"] in {"L14", "L22"}):
        raise ValueError("新增线路首末班不一致")
    return graph, table, schematic


def build_bundle(directory: Path, output: Path):
    """Verify all sources and publish to a new local directory, never over a live app."""
    import tempfile
    from .build_candidate_sqlite_release import build
    from .network_timetable_audit import audit_documents

    if output.exists():
        raise FileExistsError(f"请选择新目录，保留历史快照 {output}")
    graph, table, schematic = refresh(directory)
    audit = audit_documents(graph, table)
    if audit["candidateStatus"] != "structurally_valid_withheld_evidence":
        raise ValueError(audit["structuralErrors"][:2] or audit["eventIntegrity"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "bundle"
        assets = staging / "assets"
        assets.mkdir(parents=True)
        for name, doc in (
            ("beijing_route_candidate", graph),
            ("official_operator_map", schematic),
            ("network_timetable", table),
        ):
            path = assets / (name + ".json")
            path.write_bytes(encode(doc))
        build(
            assets / "beijing_route_candidate.json",
            assets / "network_timetable.json",
            staging / "sqlite",
            f"beijing-p0-{DATE}",
            schematic_path=assets / "official_operator_map.json",
        )
        (staging / "audit.json").write_bytes(encode(audit))
        manifest = {
            p.relative_to(staging).as_posix(): {"sha256": digest(p), "sizeBytes": p.stat().st_size}
            for p in sorted(staging.rglob("*"))
            if p.is_file()
        }
        (staging / "bundle.json").write_bytes(
            encode(
                dict(
                    files=manifest,
                    asOf=DATE,
                    baseAsOf=table["baseAsOf"],
                    productionPromotionAllowed=False,
                    routingEligible=False,
                )
            )
        )
        staging.rename(output)
    return audit


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build_bundle(args.archive, args.output)
    print(report["network"], report["candidateStatus"])
