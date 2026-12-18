"""Export a local, non-routable V9 timetable comparison fixture. No arrival inference."""
from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .fastest_route_quality import _sha256
from .trip_connection_audit import BASELINE
from .trip_connection_reconstruction import DATABASE, DEFAULT_OUTPUT as V9

GRAPH = BASELINE / "data/normalized/beijing_route_candidate.json"
CASE = "shahe_jiulongshan.json"
DAYS = ("工作日", "双休日")


def transfer_estimate(edges, start, end):
    """Only follow an explicit forward edge. A reverse estimate needs its named source row."""
    edge = edges.get((start, end))
    if not edge or not edge["availableForTopologyQuery"]:
        return None
    choices = []
    for item in edge["evidence"]:
        basis = item["sourceType"]
        if item["hasConditions"] or item["kind"] != "in_station":
            continue
        if basis == "github_spec_reverse":
            sources = [e for e in edges.get((end, start), {}).get("evidence", [])
                       if e["sourceType"] == "github_candidate"
                       and e["sourceRowId"] == item["sourceRowId"]
                       and not e["hasConditions"] and e["kind"] == item["kind"]]
            if len(sources) != 1:
                continue
            item = sources[0]
        elif basis != "github_candidate":
            continue
        minutes = item["payload"].get("minutes")
        if type(minutes) in (int, float) and minutes > 0 and float(minutes * 60).is_integer():
            choices.append(dict(basis=basis, seconds=int(minutes * 60),
                                sourceRowId=item["sourceRowId"], fromNode=start, toNode=end))
    return choices[0] if len(choices) == 1 else None


def _runs(db, leg, day):
    stations = leg["timetableStations"]
    rows = db.execute("""
        SELECT chain_key, station, service_minute, event_id, time_kind
        FROM chains JOIN events USING (chain_key)
        WHERE line_id=? AND direction=? AND date_group=? AND physical_trip_identity='not_proven'
        ORDER BY chain_key, position
    """, (leg["lineId"], leg["direction"], day))
    runs = []
    for key, events in groupby(rows, key=lambda row: row[0]):
        trip = list(events)
        for i, first in enumerate(trip):
            if first[1] != stations[0] or first[4] != "scheduled_departure":
                continue
            section = trip[i:i + len(stations)]
            if [row[1] for row in section] != stations or section[-1][4] != "scheduled_departure":
                continue
            if any(a[2] >= b[2] for a, b in zip(section, section[1:])):
                raise ValueError("非递增列车链")
            last = section[-1]
            runs.append([first[2], last[2], key, first[3], last[3]])
            break
    if len(runs) != leg["dateGroups"][day]["continuousChainCount"]:
        raise ValueError("与 V9 连续车次审计计数不符")
    return sorted(runs)


def compile_corridor():
    summary = json.loads((V9 / "quality_summary.json").read_bytes())
    inputs = {V9 / name: summary["artifactSha256"][name] for name in (CASE, DATABASE)}
    inputs[GRAPH] = summary["inputSha256"][GRAPH.as_posix()]
    if any(_sha256(path) != expected for path, expected in inputs.items()):
        raise ValueError("V9 输入指纹不匹配")
    case = json.loads((V9 / CASE).read_bytes())
    if (case["routingEligible"] is not False or case["physicalTripIdentity"] != "not_proven"
            or not all(row["matched"] for row in case["operatorBoundaryChecks"])
            or not all(row["orderedRunsMatched"] for row in
                       case["operatorTimetableChecks"]["dateGroups"].values())):
        raise ValueError("V9 证据状态变化，须复核")
    graph = json.loads(GRAPH.read_bytes())
    edges = {(e["from"], e["to"]): e for e in graph["transferEdges"]}
    paths, excluded = [], []
    with closing(sqlite3.connect((V9 / DATABASE).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for route in case["routes"]:
            legs = route["legs"]
            transfers, missing = [], []
            for a, b in zip(legs, legs[1:]):
                estimate = transfer_estimate(edges, a["nodeIds"][-1], b["nodeIds"][0])
                if estimate is None:
                    missing.append(a["toStation"])
                else:
                    transfers.append(estimate)
            if missing:
                excluded.append(dict(stations=missing, reason="missing_directed_transfer"))
                continue
            paths.append(dict(transfers=transfers, legs=[
                dict(lineId=leg["lineId"], direction=leg["direction"], nodeIds=leg["nodeIds"],
                     fromStation=leg["fromStation"], toStation=leg["toStation"],
                     runs={day: _runs(db, leg, day) for day in DAYS}) for leg in legs]))
    return dict(schema="metromind.corridor_preview.v10", routingEligible=False,
                productionPromotionAllowed=False, physicalTripIdentity="not_proven",
                timeBasis="station_departure_minutes", licenseStatus="local_research_pending_review",
                sourceId="v9_shahe_jiulongshan", evidenceLevel="candidate",
                asOf=summary["generatedAt"], inputSha256={p.name: h for p, h in inputs.items()},
                paths=paths, excluded=excluded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    content = json.dumps(compile_corridor(), ensure_ascii=False, separators=(",", ":"))
    with args.output.open("x", encoding="utf8", newline="\n") as target:
        target.write(content + "\n")
