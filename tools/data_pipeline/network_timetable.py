"""Compile all lines for local departure-clock comparisons (not verified arrivals)."""
import argparse
import json
import sqlite3
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from .corridor_timetable import transfer_estimate
from .fastest_route_quality import _sha256
from .service_day import load_service_day
from .trip_chains import reconstruct_chains
from .trip_connection_audit import BASELINE, V6_INDEX, _station_keys
from .trip_connection_reconstruction import DEFAULT_OUTPUT as V9

GRAPH = Path("data/normalized/beijing_route_candidate.json")
DB = BASELINE / "data/normalized/beijing_rail_dataset.sqlite"


def _walks(graph):
    edges = {(e["from"], e["to"]): e for e in graph["transferEdges"]}
    for (a, b), edge in edges.items():
        if not edge["availableForTopologyQuery"]:
            continue
        estimate = transfer_estimate(edges, a, b)
        if estimate is None:
            # A virtual transfer is directional and may involve exiting the paid area.
            direct = [e for e in edge["evidence"] if e["sourceType"] == "github_candidate"
                      and not e["hasConditions"] and e["kind"] == "virtual"
                      and e["payload"].get("minutes", 0) > 0]
            if len(direct) == 1:
                row = direct[0]
                estimate = dict(fromNode=a, toNode=b, basis="github_candidate",
                                seconds=round(row["payload"]["minutes"] * 60),
                                sourceRowId=row["sourceRowId"])
            else:
                estimate = dict(fromNode=a, toNode=b, basis="unknown", seconds=None, sourceRowId=None)
        evidence = edge.get("evidence", [])
        topology_confirmed = any(item.get("sourceType") == "official_transfer_link"
                                 for item in evidence)
        yield {
            **estimate,
            "kind": edge["transferType"],
            "topologyStatus": "official_confirmed" if topology_confirmed else "candidate",
            "directionStatus": "official_confirmed" if topology_confirmed else "candidate",
            "evidenceSourceTypes": sorted({item.get("sourceType") for item in evidence}),
            "sourceRowIds": sorted({item["sourceRowId"] for item in evidence
                                    if item.get("sourceRowId") is not None}),
            "conditionalEvidenceCount": sum(bool(item.get("hasConditions")) for item in evidence),
            "status": "unknown_assumption" if estimate["seconds"] is None else (
                "reverse_estimate" if estimate["basis"] == "github_spec_reverse"
                else "source_estimate"
            ),
        }


def _loop_links(chains, order, rules):
    """Match a loop cut in order within one date group. Preserve both original keys."""
    starts = sorted((c for c in chains if c.events[0].station == order[0]),
                    key=lambda c: c.events[0].minute)
    ends = sorted((c for c in chains if c.events[-1].station == order[-1]
                   and all(rules[r].get("loop", True) for r in c.events[-1].routes)),
                  key=lambda c: c.events[-1].minute)
    times = [c.events[0].minute for c in starts]
    cursor = 0
    links = {}
    for chain in ends:
        cursor = bisect_right(times, chain.events[-1].minute, lo=cursor)
        if cursor == len(starts):
            break
        links[chain.key] = starts[cursor]
        cursor += 1
    return links


def _patterns(payload, line_id, events, node, rides, audit, audit_details, missing_terminals=()):
    grouped = defaultdict(list)
    for event in events.values():
        grouped[event.direction, event.date_group].append(event)
    for (direction, day), rows in sorted(grouped.items()):
        rules = payload["train_routes"][direction]
        order = [s["name"] for s in payload["stations"]]
        if rules.get("reversed"):
            order.reverse()
        source = payload
        if rules.get("end_circle"):
            # At the terminal loop the line's listed return order is also the
            # outbound order beyond the split. Validate against directed rides.
            cut = order.index(rules["end_circle_start"]) + 1
            order[cut:] = reversed(order[cut:])
            source = dict(payload, stations=[{"name": n} for n in order],
                          train_routes={direction: dict(rules, reversed=False, end_circle=False)})
        chains, issues = reconstruct_chains(source, rows, missing_terminals=missing_terminals)
        audit.update(i["reason"] for i in issues)
        audit_details.extend({"lineId": line_id, "direction": direction,
                              "dateGroup": day, **issue} for issue in issues)
        links = _loop_links(chains, order, rules) if payload.get("loop") else {}
        groups = defaultdict(list)
        for chain in chains:
            next_chain = links.get(chain.key)
            stops = chain.events + (next_chain.events if next_chain else ())
            ids = tuple(node[e.station] for e in stops)
            passing = tuple(i for i, e in enumerate(stops) if e.station in chain.pass_through)
            for a, b in zip(ids, ids[1:]):
                if (a, b) not in rides:
                    raise ValueError(f"表列站序缺少正向区间 {a} → {b}")
            key = (ids, passing, len(chain.events), chain.events[0].routes)
            groups[key].append([chain.events[0].event_id,
                                next_chain.events[0].event_id if next_chain else 0,
                                *(e.minute for e in stops)])
        for (ids, passing, limit, _), runs in groups.items():
            runs.sort(key=lambda row: row[2])
            if any(any(x > y for x, y in zip(a[2:], b[2:])) for a, b in zip(runs, runs[1:])):
                raise ValueError("班序不一致，不能按同一交路二分查找")
            yield dict(lineId=line_id, direction=direction, dateGroup=day,
                       weekdays=payload["date_groups"][day]["weekday"],
                       routeNames=list(_),
                       nodes=list(ids), passing=list(passing), boardLimit=limit, runs=runs)


def _passenger_edges(graph):
    # Skip track-only vertices, keeping every directed ride constraint.
    open_ids = {n["id"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    outgoing = defaultdict(set)
    for edge in graph["rideEdges"]:
        outgoing[edge["from"]].add(edge["to"])
    for start in open_ids:
        pending = outgoing[start].copy()
        visited = set()
        while pending:
            end = pending.pop()
            visited.add(end)
            if end in open_ids:
                yield start, end
            else:
                pending.update(outgoing[end] - visited)


def compile_base():
    summary = json.loads((V9 / "quality_summary.json").read_bytes())
    for path in (DB, V6_INDEX):
        if _sha256(path) != summary["inputSha256"][path.as_posix()]:
            raise ValueError(f"时刻表输入指纹不符 {path}")
    graph = json.loads(GRAPH.read_bytes())
    names = {(n["lineId"], n["name"]): n["id"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    rides = set(_passenger_edges(graph))
    patterns, audit, audit_details = [], Counter(), []
    with closing(sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)) as db, \
            closing(sqlite3.connect(V6_INDEX.resolve().as_uri() + "?mode=ro", uri=True)) as index:
        roster = json.loads(db.execute("SELECT value_json FROM dataset_metadata WHERE key='roster'").fetchone()[0])
        overrides = {l["id"]: {s["candidateName"]: s["officialName"] for s in l.get("stationOverrides", [])}
                     for l in roster["lines"]}
        for line, raw in db.execute("SELECT line_id,payload_json FROM service_candidates ORDER BY line_id"):
            payload = json.loads(raw)
            node = {source: names[line, official]
                    for official, source in _station_keys(payload, overrides.get(line, {})).items()
                    if (line, official) in names}
            events, changes = load_service_day(index, line, payload)
            patterns.extend(_patterns(payload, line, events, node, rides, audit,
                                      audit_details, changes))
    return dict(schema="metromind.network_timetable.v11", auditStatus="p0_scope_reviewed_2026-12-19",
                routingEligible=False,
                productionPromotionAllowed=False, physicalTripIdentity="not_proven",
                timeBasis="station_departure_minutes", evidenceLevel="candidate",
                sourceId="beijing_v6_service_day_replay", asOf=graph["asOf"],
                licenseStatus="local_research_pending_review", withheld=dict(audit),
                withheldDetails=audit_details,
                inputSha256={p.name: _sha256(p) for p in (GRAPH, DB, V6_INDEX)},
                patterns=patterns, walks=list(_walks(graph)))


def compile_timetable():
    """The active bundle must include the reviewed December supplement."""
    from .p0_refresh import refresh
    return refresh()[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    output = parser.parse_args().output
    result = compile_timetable()
    with output.open("x", encoding="utf8", newline="\n") as target:
        json.dump(result, target, ensure_ascii=False, separators=(",", ":"))
        target.write("\n")
    print(len(result["patterns"]), len(result["walks"]), result["withheld"])
