"""Build and query a separate Beijing directed routing candidate."""

from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .candidate_reconciliation import write_reconciliation_atomic
from .operator_route_observations import read_archive


SCHEMA = "metromind.beijing_route_candidate.v1"
_UNAVAILABLE = {"temporarily_closed", "temporarily_not_open", "non_passenger"}
_QUALIFIER = re.compile(r"[（(][^()（）]+线[）)]$")
_CONDITIONS = ("from_direction", "to_direction", "apply_time", "date_group")


def _catalog(database, review):
    lines = dict(database.execute("SELECT line_id, name FROM lines ORDER BY line_id"))
    paths = {line_id: [] for line_id in lines}
    nodes = {}
    for node_id, line_id, name, status in database.execute(
        "SELECT line_station_id, line_id, station_name, passenger_status FROM line_stations "
        "ORDER BY line_id, sequence_index"
    ):
        nodes[node_id] = {
            "id": node_id, "lineId": line_id, "name": name,
            "passengerStatus": status, "canBoardInCandidate": status not in _UNAVAILABLE,
        }
        paths[line_id].append(node_id)

    for item in review.get("trackPoints", []):
        line_id, name = item["lineId"], item["name"]
        left, right = item["between"]
        path = paths[line_id]
        for index, (origin, destination) in enumerate(zip(path, path[1:]), start=1):
            names = (nodes[origin]["name"], nodes[destination]["name"])
            if names in ((left, right), (right, left)):
                break
        else:
            raise ValueError(f"预留站前后站不符合线路站序: {line_id} {name}")
        node_id = f"{line_id}:track:{name}"
        if node_id in nodes:
            raise ValueError(f"重复的预留站位: {node_id}")
        nodes[node_id] = {
            "id": node_id, "lineId": line_id, "name": name, "passengerStatus": item["status"],
            "canBoardInCandidate": False, "sourceIds": item["sourceIds"],
        }
        path.insert(index, node_id)

    station_ids = {}
    for node in nodes.values():
        key = (node["lineId"], node["name"])
        if key in station_ids:
            raise ValueError(f"同一线路存在重名站位，需人工确认: {key}")
        station_ids[key] = node["id"]
    return lines, nodes, paths, station_ids


def _allowed_pairs(paths, station_ids, review):
    allowed = set()
    for path in paths.values():
        for origin, destination in zip(path, path[1:]):
            allowed.add((origin, destination))
            allowed.add((destination, origin))
    for link in review.get("nonAdjacentTrackLinks", []):
        line_id = link["lineId"]
        allowed.add((station_ids[line_id, link["fromStation"]],
                     station_ids[line_id, link["toStation"]]))
    return allowed


def _ride_edges(database, review, station_ids, allowed):
    aliases = {
        (item["lineId"], item["sourceName"]): item
        for item in review.get("endpointAliases", [])
    }
    grouped = defaultdict(list)
    unresolved = []
    examined_aliases = 0
    for line_id, section, row_num, origin, destination, distance_m in database.execute(
        "SELECT line_id, section_name, row_number, from_station, to_station, distance_m "
        "FROM station_distances JOIN line_sections USING(section_name) "
        "ORDER BY line_id, section_name, row_number"
    ):
        evidence = {
            "type": "operator_distance_row", "sectionName": section, "rowNumber": row_num,
            "sourceFrom": origin, "sourceTo": destination, "distanceM": distance_m,
        }
        origin_alias = aliases.get((line_id, origin))
        destination_alias = aliases.get((line_id, destination))
        if origin_alias or destination_alias:
            evidence["endpointAliases"] = [
                alias for alias in (origin_alias, destination_alias) if alias
            ]
            examined_aliases += 1
        start = station_ids.get((line_id, origin_alias["stationName"] if origin_alias else origin))
        end = station_ids.get((line_id, destination_alias["stationName"] if destination_alias else destination))
        if (start, end) not in allowed:
            unresolved.append({"lineId": line_id, **evidence, "reason": "unlinked_or_nonadjacent"})
            continue
        grouped[start, end].append(evidence)

    for link in review.get("trackLinks", []):
        pair = (station_ids[link["lineId"], link["fromStation"]],
                station_ids[link["lineId"], link["toStation"]])
        if pair not in allowed:
            raise ValueError(f"补充区间与站序或运营回环不一致: {link}")
        grouped[pair].append({"type": "reviewed_operator_link", **link})

    decisions = {
        (station_ids[item["lineId"], item["fromStation"]],
         station_ids[item["lineId"], item["toStation"]]): item
        for item in review.get("distanceDecisions", [])
    }
    if decisions.keys() - grouped.keys():
        raise ValueError("里程裁定指向不存在的区间")

    edges = []
    conflicts = []
    for (origin, destination), evidence in sorted(grouped.items()):
        seen = sorted({row["distanceM"] for row in evidence if row.get("distanceM") is not None})
        decision = decisions.get((origin, destination))
        distance_m = decision["distanceM"] if decision else seen[0] if len(seen) == 1 else None
        if len(seen) > 1:
            conflicts.append({"from": origin, "to": destination, "distanceValuesM": seen,
                              "decision": decision})
        edges.append({
            "from": origin, "to": destination, "kind": "ride", "distanceM": distance_m,
            "distanceDecision": decision, "evidence": evidence,
        })
    return edges, unresolved, conflicts, examined_aliases


def _transfer_edges(database, review, lines, station_ids, nodes):
    line_ids = {name: line_id for line_id, name in lines.items()}
    line_ids.update(database.execute("SELECT section_name, line_id FROM line_sections"))
    edges = defaultdict(list)
    through_services = []
    unresolved = []
    for row_id, kind, origin, destination, a, b, payload in database.execute(
        "SELECT candidate_id, kind, from_station, to_station, from_line, to_line, payload_json "
        "FROM transfer_candidates ORDER BY candidate_id"
    ):
        raw = json.loads(payload)
        if kind == "through_train":
            through_services.append({"sourceRowId": row_id, "payload": raw})
            continue
        start = station_ids.get((line_ids.get(a), _QUALIFIER.sub("", origin)))
        end = station_ids.get((line_ids.get(b), _QUALIFIER.sub("", destination)))
        if not start or not end or start == end or not all(
            nodes[node]["canBoardInCandidate"] for node in (start, end)
        ):
            unresolved.append({
                "sourceRowId": row_id, "fromLine": a, "toLine": b,
                "fromStation": origin, "toStation": destination,
                "reason": "station_identity_or_boarding_unresolved",
            })
            continue
        edges[start, end].append({
            "sourceType": "github_candidate", "sourceRowId": row_id, "kind": kind,
            "hasConditions": any(raw.get(field) for field in _CONDITIONS), "payload": raw,
        })

    for link in review.get("transferLinks", []):
        start = station_ids[link["fromLineId"], link["fromStation"]]
        end = station_ids[link["toLineId"], link["toStation"]]
        if start == end or not all(nodes[node]["canBoardInCandidate"] for node in (start, end)):
            raise ValueError(f"核验换乘关联了不可上下客的站位: {link}")
        edges[start, end].append({
            "sourceType": "official_transfer_link", "kind": link["kind"],
            "hasConditions": False, "sourceIds": link["sourceIds"],
        })

    for (start, end), evidence in list(edges.items()):
        reversible = [item for item in evidence if item["sourceType"] == "github_candidate"
                      and item["kind"] == "in_station" and not item["hasConditions"]]
        if (end, start) not in edges and reversible:
            edges[end, start].extend({
                "sourceType": "github_spec_reverse", "sourceRowId": item["sourceRowId"],
                "kind": item["kind"], "hasConditions": False,
            } for item in reversible)

    transfers = []
    for (start, end), evidence in sorted(edges.items()):
        official = [item for item in evidence if item["sourceType"] == "official_transfer_link"]
        options = official or evidence
        transfers.append({
            "from": start, "to": end, "kind": "transfer",
            "transferType": options[0]["kind"],
            "availableForTopologyQuery": any(not item["hasConditions"] for item in options),
            "evidence": evidence,
        })
    return transfers, through_services, unresolved


def _coverage(nodes, rides, transfers):
    boardable = {node_id for node_id, node in nodes.items() if node["canBoardInCandidate"]}
    if not boardable:
        raise ValueError("候选图没有可作为查询端点的站位")
    start = min(boardable)
    forward, reverse = defaultdict(list), defaultdict(list)
    for edge in rides + [edge for edge in transfers if edge["availableForTopologyQuery"]]:
        forward[edge["from"]].append(edge["to"])
        reverse[edge["to"]].append(edge["from"])

    def reached(adjacent):
        seen = {start}
        pending = [start]
        while pending:
            for node in adjacent[pending.pop()]:
                if node not in seen:
                    seen.add(node)
                    pending.append(node)
        return boardable & seen

    mutual = reached(forward) & reached(reverse)
    return {
        "referenceNodeId": start,
        "candidateBoardingNodes": len(boardable),
        "mutuallyReachableBoardingNodes": len(mutual),
        "outsideReferenceComponent": sorted(boardable - mutual),
    }


def build_candidate(database, review):
    lines, nodes, paths, station_ids = _catalog(database, review)
    rides, unresolved_rows, conflicts, alias_rows = _ride_edges(
        database, review, station_ids, _allowed_pairs(paths, station_ids, review)
    )
    transfers, through_services, unresolved_transfers = _transfer_edges(
        database, review, lines, station_ids, nodes
    )
    return {
        "schema": SCHEMA,
        "asOf": review.get("asOf"),
        "sources": review["sources"],
        "lines": [{"id": line_id, "name": name, "orderedNodeIds": paths[line_id]}
                  for line_id, name in lines.items()],
        "nodes": list(nodes.values()),
        "rideEdges": rides,
        "transferEdges": transfers,
        "throughServices": through_services,
        "unresolvedDistances": unresolved_rows,
        "distanceConflicts": conflicts,
        "unresolvedTransfers": unresolved_transfers,
        "reachability": _coverage(nodes, rides, transfers),
        "summary": {
            "lines": len(lines), "nodes": len(nodes), "rideEdges": len(rides),
            "transferEdges": len(transfers), "unlinkedDistanceRows": len(unresolved_rows),
            "aliasDistanceRows": alias_rows, "distanceConflicts": len(conflicts),
            "unresolvedTransfers": len(unresolved_transfers),
        },
    }


def _unique_observed_path(start, end, adjacent, nodes):
    if end in adjacent[start]:
        return (start, end)
    found = []
    pending = [(start,)]
    while pending:
        path = pending.pop()
        for next_id in adjacent[path[-1]]:
            if next_id == end:
                found.append((*path, end))
                if len(found) > 1:
                    return None
            elif next_id not in path and not nodes[next_id]["canBoardInCandidate"]:
                pending.append((*path, next_id))
    return found[0] if found else None


def attach_planner_observations(graph, operator_codes, archive):
    """Attach elapsed-time differences between observed stops to a verified track path."""
    nodes = {node["id"]: node for node in graph["nodes"]}
    by_station = {(node["lineId"], node["name"]): node_id for node_id, node in nodes.items()}
    adjacent = defaultdict(set)
    for edge in graph["rideEdges"]:
        adjacent[edge["from"]].add(edge["to"])

    grouped = defaultdict(list)
    unmatched = []
    for observation in archive["observations"]:
        code = observation["expectedLineCode"]
        line_id = operator_codes.get(code) or operator_codes.get(code.lstrip("0"))
        for edge in observation["edges"]:
            origin = by_station.get((line_id, edge["fromStation"]))
            destination = by_station.get((line_id, edge["toStation"]))
            track = _unique_observed_path(origin, destination, adjacent, nodes) if origin and destination else None
            evidence = {"url": observation["url"], "sha256": observation["sha256"], **edge}
            if track:
                grouped[track].append(evidence)
            else:
                unmatched.append({"lineCode": code, **evidence})

    edges = []
    for track, evidence in sorted(grouped.items()):
        times = {entry["plannerDeltaSec"] for entry in evidence}
        edges.append({
            "from": track[0], "to": track[-1], "viaTrackNodeIds": list(track[1:-1]),
            "plannerDeltaSec": next(iter(times)) if len(times) == 1 else None, "evidence": evidence,
        })
    graph["operatorPlannedEdges"] = edges
    graph["unmatchedPlannerObservations"] = unmatched
    graph["plannerObservationSource"] = archive.get("source", {})
    graph["summary"]["operatorPlannedEdges"] = len(edges)
    graph["summary"]["unmatchedPlannerObservations"] = len(unmatched)
    graph["summary"]["conflictingPlannerTimes"] = sum(edge["plannerDeltaSec"] is None for edge in edges)


def _planned_ride_time(graph, steps):
    observations = defaultdict(list)
    for observation in graph.get("operatorPlannedEdges", []):
        if observation["plannerDeltaSec"] is not None:
            path = (*observation["viaTrackNodeIds"], observation["to"])
            observations[observation["from"]].append((path, observation["plannerDeltaSec"]))
    for options in observations.values():
        options.sort(key=lambda option: -len(option[0]))

    total, unknown = 0, 0
    index = 0
    while index < len(steps):
        step = steps[index]
        if step["kind"] != "ride":
            index += 1
            continue
        for path, seconds in observations[step["from"]]:
            following = steps[index:index + len(path)]
            if all(edge["kind"] == "ride" for edge in following) and tuple(
                edge["to"] for edge in following
            ) == path:
                total += seconds
                index += len(path)
                break
        else:
            unknown += 1
            index += 1
    return {"operatorPlannedRideSec": None if unknown else total, "unobservedRideEdges": unknown}


def find_route(graph, start, end):
    nodes = {node["id"]: node for node in graph["nodes"]}
    for node_id in (start, end):
        if node_id not in nodes or not nodes[node_id]["canBoardInCandidate"]:
            raise ValueError(f"无候选上下客站位: {node_id}")

    adjacent = defaultdict(list)
    for edge in graph["rideEdges"]:
        adjacent[edge["from"]].append(edge)
    for edge in graph["transferEdges"]:
        if edge["availableForTopologyQuery"]:
            adjacent[edge["from"]].append(edge)

    best = {start: (0, 0, 0)}
    previous = {}
    queue = [(best[start], start)]
    while queue:
        cost, node = heapq.heappop(queue)
        if best[node] != cost:
            continue
        if node == end:
            steps = []
            while node in previous:
                edge = previous[node]
                steps.append(edge)
                node = edge["from"]
            steps.reverse()
            return {"transferCount": cost[0], "rideStops": cost[1], "steps": steps,
                    **_planned_ride_time(graph, steps)}
        for edge in adjacent[node]:
            destination = edge["to"]
            ride = edge["kind"] == "ride"
            next_cost = (cost[0] + int(not ride), cost[1] + int(ride and nodes[destination]["canBoardInCandidate"]),
                         cost[2] + 1)
            if destination not in best or next_cost < best[destination]:
                best[destination] = next_cost
                previous[destination] = edge
                heapq.heappush(queue, (next_cost, destination))
    return None


def _lookup(graph, line_id, name):
    matches = [node["id"] for node in graph["nodes"]
               if node["lineId"] == line_id and node["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"线路与站名没有唯一候选: {line_id} {name}")
    return matches[0]


def main(argv=None):
    root = Path(__file__).resolve().parents[2]
    default_graph = root / "data/normalized/beijing_route_candidate.json"
    observation_root = root / "data/raw/bjsubway_route_observations"
    default_observations = next(
        (path for path in (observation_root / "full", observation_root) if (path / "source.json").is_file()),
        None,
    )
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    build = subcommands.add_parser("build")
    build.add_argument("--database", type=Path, default=root / "data/normalized/beijing_rail_dataset.sqlite")
    build.add_argument("--review", type=Path, default=root / "data/sources/beijing_route_reconciliation_2026-12-08.json")
    build.add_argument("--observations", type=Path, default=default_observations)
    build.add_argument("--output", type=Path, default=default_graph)
    query = subcommands.add_parser("query")
    query.add_argument("--graph", type=Path, default=default_graph)
    query.add_argument("--from-line", required=True)
    query.add_argument("--from-station", required=True)
    query.add_argument("--to-line", required=True)
    query.add_argument("--to-station", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            output = args.output.resolve()
            if output.suffix != ".json" or output in (args.review.resolve(), args.database.resolve()) or (
                (root / "data/beijing") in output.parents or (root / "data/releases") in output.parents
            ):
                raise ValueError("请选择与正式数据及输入文件分开的 JSON 输出路径")
            with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as database:
                graph = build_candidate(database, json.loads(args.review.read_text(encoding="utf-8")))
                if args.observations:
                    operator_codes = dict(database.execute("SELECT operator_map_code, line_id FROM lines"))
                    attach_planner_observations(graph, operator_codes, read_archive(args.observations))
            graph["inputs"] = {
                role: {"filename": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                for role, path in (("sqlite", args.database), ("review", args.review))
            }
            if args.observations:
                manifest = args.observations / "source.json"
                graph["inputs"]["plannerObservations"] = {
                    "archive": args.observations.name,
                    "manifestSha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                }
            write_reconciliation_atomic(graph, output)
            print(json.dumps(graph["summary"], ensure_ascii=False))
        else:
            graph = json.loads(args.graph.read_text(encoding="utf-8"))
            result = find_route(graph, _lookup(graph, args.from_line, args.from_station),
                                _lookup(graph, args.to_line, args.to_station))
            print(json.dumps(result, ensure_ascii=False))
            return int(result is None)
    except (KeyError, ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
