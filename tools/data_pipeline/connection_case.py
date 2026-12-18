"""Select and inspect the Shahe–Jiulongshan corridors, keeping each ride independent."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from itertools import groupby

from .beijing_route_candidate import find_route
from .fastest_route_quality import _format_clock, _parse_clock
from .trip_chains import Chain


def _riding_legs(graph, nodes, start, end):
    route = find_route(graph, start, end)
    if route is None:
        raise ValueError(f"基线拓扑无法连接 {start} → {end}")
    result = []
    for kind, edges in groupby(route["steps"], key=lambda step: step["kind"]):
        if kind != "ride":
            continue
        rides = list(edges)
        path = [rides[0]["from"], *(e["to"] for e in rides)]
        # Non-boarding track points never acquire fabricated departure events.
        result.append(tuple(node_id for node_id in path if nodes[node_id]["canBoardInCandidate"]))
    return tuple(result)


def _boundary(nodes, transfers, left, right):
    origin, destination = nodes[left], nodes[right]
    if origin["name"] != destination["name"] or origin["lineId"] == destination["lineId"]:
        raise ValueError(f"案例换乘站不一致: {left} → {right}")
    forward = transfers.get((left, right))
    reverse = transfers.get((right, left))
    if not forward and not reverse:
        raise ValueError(f"基线缺少换乘站证据: {left} → {right}")
    evidence = forward["evidence"] if forward else []
    return {
        "station": origin["name"], "fromNode": left, "toNode": right,
        "hasForwardTopologyEdge": bool(forward),
        "forwardEvidenceTypes": sorted({item["sourceType"] for item in evidence}),
        "hasDirectionOrTimeConditions": any(
            item.get("hasConditions") for item in (forward or reverse)["evidence"]
        ),
        "nextTrainEventId": None, "walkSeconds": None, "routingEligible": False,
        "status": "no_verified_arrival_and_transfer_window",
    }


def select_corridors(contract, graph, operator, codes, observations):
    """Merge duplicate paths only. Keep separate destination line instances."""
    nodes = {node["id"]: node for node in graph["nodes"]}
    transfers = {(edge["from"], edge["to"]): edge for edge in graph["transferEdges"]}
    by_key = defaultdict(list)
    for node_id, node in nodes.items():
        if node["canBoardInCandidate"]:
            by_key[node["lineId"], node["name"]].append(node_id)
    paths = defaultdict(list)
    for endpoint in contract["destinations"]:
        legs = _riding_legs(graph, nodes, contract["origin"], endpoint)
        paths[legs].append(f"frozen-topology:{endpoint}")
    for observed in operator["routeChecks"]:
        legs = []
        for item in observed["legs"]:
            line = codes[item["operatorLineCode"]]
            path = []
            for name in item["stations"]:
                node_id, = by_key[line, name]
                path.append(node_id)
            legs.append(tuple(path))
        paths[tuple(legs)].append(observed["id"])

    routes = []
    for paths_by_leg, sources in paths.items():
        if (paths_by_leg[0][0] != contract["origin"]
                or paths_by_leg[-1][-1] not in contract["destinations"]):
            raise ValueError("运营商方案与指定的起终点不一致")
        legs = []
        for ids in paths_by_leg:
            line = nodes[ids[0]]["lineId"]
            stations = [nodes[n]["name"] for n in ids]
            sections = [observations[line, a, b] for a, b in zip(stations, stations[1:])]
            directions = {section["timetableDirection"] for section in sections}
            if len(directions) != 1:
                raise ValueError(f"乘车段方向不唯一: {line} {stations}")
            keys = [sections[0]["fromTimetableStation"]]
            for section in sections:
                if section["fromTimetableStation"] != keys[-1]:
                    raise ValueError(f"相邻站的时刻表键断裂: {line}")
                keys.append(section["toTimetableStation"])
            legs.append({
                "lineId": line, "direction": directions.pop(),
                "fromStation": stations[0], "toStation": stations[-1],
                "nodeIds": list(ids), "timetableStations": keys,
            })
        boundaries = [
            _boundary(nodes, transfers, left[-1], right[0])
            for left, right in zip(paths_by_leg, paths_by_leg[1:])
        ]
        routes.append({
            "sources": sources, "legs": legs, "transferBoundaries": boundaries,
            "totalDurationSec": None, "routingEligible": False,
        })
    return routes


def _leg_summary(chains: list[Chain], stations: list[str]) -> dict:
    eligible = []
    at_start = 0
    for chain in chains:
        names = [event.station for event in chain.events]
        if stations[0] not in names or stations[0] in chain.pass_through:
            continue
        start = names.index(stations[0])
        if start == len(names) - 1:
            continue
        at_start += 1
        if names[start:start + len(stations)] != stations or stations[-1] in chain.pass_through:
            continue
        segment = chain.events[start:start + len(stations)]
        eligible.append((segment[0].minute, chain.key, segment))
    eligible.sort()
    return {
        "boardingChainCount": at_start,
        "continuousChainCount": len(eligible),
        "incompleteOrSkippingDestination": at_start - len(eligible),
        "firstCandidateDeparture": _format_clock(eligible[0][0]) if eligible else None,
        "lastCandidateDeparture": _format_clock(eligible[-1][0]) if eligible else None,
        "example": {
            "chainKey": eligible[0][1],
            "eventIds": [event.event_id for event in eligible[0][2]],
            "serviceTimes": [_format_clock(event.minute) for event in eligible[0][2]],
        } if eligible else None,
    }


def _station_checks(checks, by_service, days):
    results = []
    for check in checks:
        station = check["station"]
        for day in days:
            departures = []
            for chain in by_service[check["lineId"], check["direction"], day]:
                if station in chain.pass_through:
                    continue
                for event in chain.events[:-1]:
                    if event.station == station:
                        departures.append((event.minute, chain.events[-1].station))
            short_to = check["lastShortTo"]
            full_to = check["lastFullTo"]
            observed = {
                "firstDeparture": min((minute for minute, _ in departures), default=None),
                "lastFull": max((minute for minute, end in departures if end == full_to), default=None),
                "lastShort": max((minute for minute, end in departures if end == short_to), default=None),
            }
            for field, minute in observed.items():
                expected = check[field]
                if expected is None:
                    continue
                results.append({
                    "lineId": check["lineId"], "direction": check["direction"],
                    "station": station, "dateGroup": day, "field": field,
                    "terminus": {"lastFull": full_to, "lastShort": short_to}.get(field),
                    "operatorClock": expected, "serviceMinute": minute,
                    "matched": minute is not None and minute % 1440 == _parse_clock(expected),
                    "sourceUrl": check["url"],
                })
    return results


def sequence_hash(sequence):
    return hashlib.sha256(json.dumps(sequence, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _section_order(chains, routes, days):
    """Detect reversals across different patterns, including scheduled express passes."""
    sections = {
        (leg["lineId"], leg["direction"], a, b)
        for route in routes for leg in route["legs"]
        for a, b in zip(leg["timetableStations"], leg["timetableStations"][1:])
    }
    requested = {(*key, day) for key in sections for day in days}
    grouped = defaultdict(list)
    for chain in chains:
        for a, b in zip(chain.events, chain.events[1:]):
            key = a.line, a.direction, a.station, b.station, a.date_group
            grouped[key].append((a, b, b.station in chain.pass_through))
    reversals = []
    for key, links in sorted(grouped.items()):
        links.sort(key=lambda pair: pair[0].minute)
        for (a, b, _), (later, stop, passes) in zip(links, links[1:]):
            if b.minute <= stop.minute:
                continue
            reversals.append({
                "lineId": a.line, "direction": a.direction, "dateGroup": a.date_group,
                "fromStation": a.station, "toStation": b.station, "inCase": key in requested,
                "earlierOriginId": a.event_id, "earlierDestinationId": b.event_id,
                "laterOriginId": later.event_id, "laterDestinationId": stop.event_id,
                "earlierRoutes": list(a.routes), "laterRoutes": list(later.routes),
                "overtakingPassesDestination": passes,
            })
    return {
        "caseSectionCount": len(sections), "caseGroupsChecked": len(requested.intersection(grouped)),
        "caseGroupsWithoutLinks": [list(k) for k in sorted(requested.difference(grouped))],
        "caseOrderReversals": sum(r["inCase"] for r in reversals),
        "orderReversals": reversals,
    }


def check_station_tables(reference, by_service):
    """Check each chart, then the cross-station order independently of the route grouping."""
    line, direction, stations = reference["lineId"], reference["direction"], reference["stations"]
    comparisons = {}
    for day, expected in reference["dateGroups"].items():
        if [r["station"] for r in expected["tables"]] != stations:
            raise ValueError("运营商时刻表的站序不完整")
        columns = {name: [] for name in stations}
        traversals = []
        for chain in by_service[line, direction, day]:
            terminal = chain.events[-1].station
            stops = [e for e in chain.events[:-1]
                     if e.station in columns and e.station not in chain.pass_through]
            for stop in stops:
                columns[stop.station].append([stop.minute, terminal])
            if [stop.station for stop in stops] == stations:
                traversals.append([[stop.minute for stop in stops], terminal])
        checks = []
        for table in expected["tables"]:
            entries = sorted(columns[table["station"]])
            digest = sequence_hash(entries)
            checks.append({
                "station": table["station"], "eventCount": len(entries), "sequenceSha256": digest,
                "matched": digest == table["sequenceSha256"] and len(entries) == table["eventCount"],
                "pageUrl": table["pageUrl"],
            })
        digest = sequence_hash(sorted(traversals))
        counts = dict(Counter(end for _, end in traversals))
        comparisons[day] = {
            "stations": checks, "orderedRunCount": len(traversals), "terminusCounts": counts,
            "orderedRunsSha256": digest,
            "orderedRunsMatched": (
                all(c["matched"] for c in checks) and len(traversals) == expected["orderedRunCount"]
                and digest == expected["orderedRunsSha256"] and counts == expected["terminusCounts"]
            ),
        }
    return {
        "lineId": line, "direction": direction, "stations": stations, "dateGroups": comparisons,
        "isPhysicalTripEvidence": False, "orderAssumption": "same_global_rank_across_published_station_tables",
    }


def _cross_check(chain: Chain, start: int, virtual_runs, line_names):
    """Compare the whole run after reconstruction, using only the export's clock precision."""
    origin = chain.events[start]
    clock = _format_clock(origin.minute % 1440)
    references = [
        (file, row) for file in virtual_runs["files"]
        if (file["dateGroup"], file["line"], file["direction"]) == (
            origin.date_group, line_names[origin.line], origin.direction
        )
        for row in file["runs"] if (row["station"], row["clock"]) == (origin.station, clock)
    ]
    if len(references) != 1:
        raise ValueError(f"虚拟车次对照记录不唯一: {origin.event_id}")
    file, row = references[0]
    sequence = [[e.station, _format_clock(e.minute % 1440)] for e in chain.events]
    digest = sequence_hash(sequence)
    return {
        **row, "matched": digest == row["sequenceSha256"] and len(sequence) == row["stationCount"],
        "sourceUrl": file["url"], "isPhysicalTripEvidence": False,
        "sharedUpstream": virtual_runs["sharedUpstream"],
    }


def evaluate_case(contract, routes, operator, chains, observations, virtual_runs, line_names, charts):
    by_service = defaultdict(list)
    by_event = {}
    for chain in chains:
        first = chain.events[0]
        by_service[first.line, first.direction, first.date_group].append(chain)
        for event in chain.events:
            if event.event_id in by_event:
                raise ValueError(f"跨列车链重复使用发车事件: {event.event_id}")
            by_event[event.event_id] = chain
    for route in routes:
        for leg in route["legs"]:
            leg["dateGroups"] = {
                day: _leg_summary(by_service[leg["lineId"], leg["direction"], day],
                                  leg["timetableStations"])
                for day in contract["dateGroups"]
            }
    first_leg = routes[0]["legs"][0]
    line, direction = first_leg["lineId"], first_leg["direction"]
    origin, destination = first_leg["timetableStations"][:2]
    first_pair = observations[line, direction, origin, destination]
    comparison = {}
    for day in contract["dateGroups"]:
        old = first_pair["dateGroups"][day]
        links = [
            (a, b, flag) for chain in by_service[line, direction, day]
            for a, b, flag in zip(chain.events, chain.events[1:], chain.swappable_links)
            if (a.station, b.station) == (origin, destination)
        ]
        comparison[day] = {
            "fromStation": origin, "toStation": destination,
            "v8OriginCount": old["originEventCount"], "v8AlignedCount": old["alignedEventCount"],
            "v8DistinctDestinations": old["uniqueDestinationEventCount"],
            "v8OriginsSharingDestination": old["originsSharingDestinationEvent"],
            "v9MatchedCount": len(links), "v9DistinctDestinations": len({b.event_id for _, b, _ in links}),
            "v9DistinctOrigins": len({a.event_id for a, _, _ in links}),
            "v9LinksWithAdjacentAlternative": sum(flag for _, _, flag in links),
        }
    regressions = []
    for sample in contract["regressions"]:
        start_id = sample["eventIds"][0]
        chain = by_event.get(start_id)
        if not chain:
            raise ValueError(f"未找到回归案例的起点事件: {start_id}")
        start = next(i for i, event in enumerate(chain.events) if event.event_id == start_id)
        segment = chain.events[start:start + len(sample["eventIds"])]
        if ([event.event_id for event in segment] != sample["eventIds"]
                or [event.station for event in segment] != sample["stations"]
                or [_format_clock(event.minute) for event in segment] != sample["serviceTimes"]
                or segment[0].date_group != sample["dateGroup"]
                or sample.get("terminatesAt", chain.events[-1].station) != chain.events[-1].station):
            raise ValueError(f"回归案例的站序、服务日或事件不一致: {sample['name']}")
        first, second = segment[:2]
        record = observations[first.line, first.direction, first.station, second.station]
        old = next((row for row in record["dateGroups"][first.date_group]["samples"]
                    if row["originEventId"] == start_id), None)
        if "v8DestinationId" in sample and (not old or old["destinationEventId"] != sample["v8DestinationId"]):
            raise ValueError(f"V8 反例未能在原报告中回查: {start_id}")
        regressions.append({
            **sample, "chainKey": chain.key, "ordinal": chain.ordinal,
            "routeNames": list(segment[0].routes), "lineId": segment[0].line,
            "direction": segment[0].direction,
            "dayOffsets": [e.minute // 1440 for e in segment],
            "chainEndsAt": chain.events[-1].station,
            "plannerDeltaSec": record["plannerRunSeconds"],
            "v8ResidualSec": old["scheduleAlignmentGapSeconds"] if old else None,
            "v9ResidualSec": (second.minute - first.minute) * 60 - record["plannerRunSeconds"],
            "virtualReference": _cross_check(chain, start, virtual_runs, line_names),
        })
    return {
        "schema": "metromind.v9.corridor_audit.v1",
        "origin": contract["origin"], "destinations": contract["destinations"],
        "firstSectionComparison": comparison,
        "sectionOrderAudit": _section_order(chains, routes, contract["dateGroups"]),
        "routes": routes, "regressions": regressions,
        "operatorBoundaryChecks": _station_checks(operator["stationChecks"], by_service, contract["dateGroups"]),
        "operatorTimetableChecks": check_station_tables(charts, by_service),
        "physicalTripIdentity": "not_proven", "productionPromotionAllowed": False, "routingEligible": False,
    }
