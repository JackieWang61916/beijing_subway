"""Audit the full Beijing candidate timetable without promoting it to production."""
from __future__ import annotations
import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__:
    from .network_timetable import _passenger_edges
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tools.data_pipeline.network_timetable import _passenger_edges

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_NETWORK = ROOT / "apps/mobile/assets/beijing_route_candidate.json"
DEFAULT_TIMETABLE = ROOT / "apps/mobile/assets/network_timetable.json"
DEFAULT_V9 = ROOT / "data/staging/fastest_route/2026-12-12-v9/quality_summary.json"

def _validate_pattern(pattern: dict[str, Any], open_nodes: set[str]) -> list[str]:
    errors: list[str] = []
    line_id, nodes, runs, limit = (pattern.get(k) for k in ("lineId", "nodes", "runs", "boardLimit"))
    if not isinstance(line_id, str) or not line_id: errors.append("missing_line_id")
    if not isinstance(nodes, list) or len(nodes) < 2 or not all(isinstance(n,str) for n in nodes):
        return errors + ["invalid_nodes"]
    if type(limit) is not int or not 2 <= limit <= len(nodes): errors.append("invalid_board_limit")
    weekdays = pattern.get("weekdays")
    if (not isinstance(weekdays,list) or not weekdays or
            any(type(d) is not int or d not in range(1,8) for d in weekdays)
            or len(set(weekdays)) != len(weekdays)):
        errors.append("invalid_weekdays")
    passing = pattern.get("passing", [])
    if (not isinstance(passing,list) or any(type(i) is not int or i not in range(len(nodes)) for i in passing)
            or len(set(passing)) != len(passing)):
        errors.append("invalid_passing")
    if not all(isinstance(pattern.get(key), str) and pattern[key] for key in ("direction","dateGroup")):
        errors.append("missing_direction_or_date_group")
    if any(node not in open_nodes for node in nodes): errors.append("unknown_or_closed_node")
    if not isinstance(runs, list) or not runs:
        errors.append("empty_runs")
        return errors
    previous: list[int] | None = None
    for run in runs:
        if not isinstance(run, list) or len(run) != len(nodes) + 2:
            errors.append("run_shape"); continue
        clocks = run[2:]
        if type(run[0]) is not int or type(run[1]) is not int or run[0] <= 0 or run[1] < 0:
            errors.append("invalid_event_id")
        if any(type(v) is not int or not 0 <= v <= 2879 for v in clocks):
            errors.append("clock_range")
            continue
        if any(a >= b for a, b in zip(clocks, clocks[1:])): errors.append("non_increasing_clock")
        if previous is not None and any(a > b for a, b in zip(previous, clocks)): errors.append("run_order_reversal")
        previous = clocks
    return sorted(set(errors))

def audit_documents(network: dict[str, Any], timetable: dict[str, Any],
                    v9_summary: dict[str, Any] | None = None) -> dict[str, Any]:
    open_nodes = {n["id"] for n in network.get("nodes", []) if n.get("canBoardInCandidate") is True}
    patterns, errors, ranges = timetable.get("patterns", []), [], []
    event_ids, loop_ids = Counter(), Counter()
    originals, continuations = {}, []
    valid_patterns = []
    node_lines = {n["id"]: n["lineId"] for n in network["nodes"]}
    rides = set(_passenger_edges(network))
    for index, pattern in enumerate(patterns):
        if not isinstance(pattern, dict):
            errors.append({"pattern": index, "reason": "not_object"}); continue
        reasons = _validate_pattern(pattern, open_nodes)
        for reason in reasons:
            errors.append({"pattern": index, "lineId": pattern.get("lineId"),
                           "direction": pattern.get("direction"), "dateGroup": pattern.get("dateGroup"),
                           "reason": reason})
        if reasons:
            continue
        valid_patterns.append(pattern)
        runs, nodes, passing = pattern.get("runs", []), pattern.get("nodes", []), set(pattern.get("passing", []))
        if any(node_lines.get(n) != pattern.get("lineId") for n in nodes):
            errors.append({"pattern": index, "reason": "wrong_line"})
        if any(pair not in rides for pair in zip(nodes, nodes[1:])):
            errors.append({"pattern": index, "reason": "missing_directed_ride"})
        scope = (pattern.get("lineId"), pattern.get("direction"), pattern.get("dateGroup"),
                 tuple(pattern.get("weekdays", [])))
        limit = pattern["boardLimit"]
        clocks = [r[2:] for r in runs if isinstance(r, list) and len(r) >= 3]
        if clocks:
            ranges.append({"lineId": pattern.get("lineId"), "direction": pattern.get("direction"),
                "dateGroup": pattern.get("dateGroup"), "weekdays": pattern.get("weekdays"),
                "runCount": len(runs), "nodeCount": len(nodes), "boardLimit": pattern.get("boardLimit"),
                "passingCount": len(passing), "firstDepartureMinute": min(c[0] for c in clocks),
                "lastDepartureMinute": max(c[0] for c in clocks),
                "firstStationNode": nodes[0] if nodes else None})
        for run in runs:
            if isinstance(run, list) and len(run) >= 2:
                event_ids[run[0]] += 1
                originals[run[0]] = (scope, nodes[:limit], run[2:limit + 2])
                if bool(run[1]) != (limit < len(nodes)):
                    errors.append({"pattern": index, "reason": "missing_continuation_evidence"})
                if run[1]:
                    loop_ids[run[1]] += 1
                    continuations.append((index, run[1], (scope, nodes[limit:], run[limit + 2:])))
    for index, eid, expected in continuations:
        if originals.get(eid) != expected:
            errors.append({"pattern": index, "eventId": eid,
                           "reason": "loop_continuation_mismatch" if eid in originals else "unknown_loop_event"})
    names = {n["id"]: n.get("name") for n in network["nodes"]}
    through = timetable.get("throughServices", [])
    held = timetable.get("withheldThroughServices", [])
    if through or held or timetable.get("auditStatus") == "p0_crosschecked_2026-12-27":
        marked = {r[0] for p in valid_patterns if p.get("routeNames") == ["房-9跨线车"] for r in p["runs"]}
        paired = set()
        for entry in through + held:
            a, b = entry.get("firstEventId"), entry.get("nextEventId")
            valid = a != b and {a,b} <= marked and not paired.intersection({a,b})
            if valid:
                left, x, first = originals[a]
                right, y, second = originals[b]
                valid = (left[0] != right[0] and left[2:] == right[2:] and
                         left[2] == entry.get("dateGroup") == "工作日" and left[3] == (1,2,3,4,5) and
                         x[-1] == entry.get("fromNode") and y[0] == entry.get("toNode") and
                         names[x[-1]] == names[y[0]] == "郭公庄" and first[-1] == second[0] == entry.get("seamMinute")
                         and entry.get("routeName") == "房-9跨线车"
                         and len(set(entry.get("sourceKeys", []))) == len(x)+len(y)-2)
                if entry in held:
                    valid = (valid and entry.get("status")=="withheld_station_minute_conflict"
                             and bool(entry.get("conflicts")))
                else:
                    valid = valid and entry.get("status")=="poster_matched_candidate" and "conflicts" not in entry
            if not valid:
                errors.append({"reason": "invalid_through_service", "eventId": a})
            paired.update((a,b))
        if paired != marked:
            errors.append({"reason":"invalid_through_service", "missingOrExtraEventIds":sorted(marked ^ paired)})
    allowed = {(e["from"], e["to"]): e for e in network["transferEdges"]
               if e["availableForTopologyQuery"]}
    seen_walks = set()
    for w in timetable.get("walks", []):
        pair = w["fromNode"], w["toNode"]
        reasons = []
        if pair not in allowed or not set(pair) <= open_nodes:
            reasons.append("unavailable_transfer")
        elif w.get("kind") != allowed[pair].get("transferType"):
            reasons.append("transfer_type_mismatch")
        if pair in seen_walks:
            reasons.append("duplicate_transfer")
        seen_walks.add(pair)
        seconds = w.get("seconds")
        if ((seconds is None) != (w.get("basis") == "unknown") or
                (seconds is not None and (type(seconds) is not int or seconds <= 0))):
            reasons.append("invalid_walk_seconds")
        for window in w.get("entryWindows", []):
            if not 0 <= window["startMinute"] < window["endMinute"] <= 2880 or not window.get("sourceKey"):
                reasons.append("invalid_transfer_window")
        errors.extend({"edge": list(pair), "reason": why} for why in reasons)
    for pair in sorted(set(allowed) - seen_walks):
        errors.append({"edge": list(pair), "reason": "missing_transfer"})
    statuses = Counter(w.get("status") for w in timetable.get("walks", []))
    unknown = [{k: w.get(k) for k in ("fromNode", "toNode", "kind", "basis",
                                      "topologyStatus", "directionStatus")}
               for w in timetable.get("walks", []) if w.get("status") == "unknown_assumption"]
    duplicate_events = {str(k): v for k, v in event_ids.items() if v > 1}
    duplicate_loops = {str(k): v for k, v in loop_ids.items() if v > 1}
    day_coverage = {}
    for day in range(1, 8):
        starts, ends = set(), set()
        for p in valid_patterns:
            if day not in p.get("weekdays", []): continue
            nodes, passing = p.get("nodes", []), set(p.get("passing", []))
            passenger = [(i, n) for i, n in enumerate(nodes) if i not in passing]
            for (i, a), (_, b) in zip(passenger, passenger[1:]):
                if i < p["boardLimit"]:
                    starts.add(a)
                    ends.add(b)
        day_coverage[str(day)] = {"boardingNodesWithOutgoingRide": len(starts),
            "boardingNodesWithIncomingRide": len(ends),
            "missingOutgoingNodes": sorted(open_nodes - starts),
            "missingIncomingNodes": sorted(open_nodes - ends)}
    v9_checks = None
    if v9_summary:
        v9_checks = {k: v9_summary.get(k) for k in
            ("operatorBoundaryMatches", "operatorTimetableTablesMatched", "operatorTimetableTablesChecked",
             "duplicateOriginAssignments", "duplicateDestinationAssignments", "candidateChains",
             "candidateConnections", "productionPromotionAllowed", "routingEligible", "physicalTripIdentity")}
    for day, coverage in day_coverage.items():
        if coverage["missingOutgoingNodes"] or coverage["missingIncomingNodes"]:
            errors.append({"day": day, "reason": "missing_passenger_coverage"})
    valid = not errors and not duplicate_events and not duplicate_loops
    return {"schema": "metromind.network_timetable_audit.v1",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "sourceTimetableSchema": timetable.get("schema"),
        "candidateStatus": "structurally_valid_withheld_evidence" if valid else "structural_errors",
        "productionPromotionAllowed": False, "routingEligible": False,
        "physicalTripIdentity": timetable.get("physicalTripIdentity"),
        "network": {"lineCount": len(network.get("lines", [])), "candidateBoardingNodes": len(open_nodes),
                    "candidateTransferEdges": len(network.get("transferEdges", []))},
        "timetable": {"patternCount": len(patterns), "runCount": sum(r["runCount"] for r in ranges),
            "eventCount": sum(r["runCount"] * r["boardLimit"] for r in ranges),
            "withheld": timetable.get("withheld", {}), "withheldDetails": timetable.get("withheldDetails", [])},
        "transferEvidence": {"statusCounts": dict(statuses), "unknownAssumptionCount": len(unknown),
                             "officialTopologyCount": sum(w.get("topologyStatus") == "official_confirmed"
                                                           for w in timetable.get("walks", [])),
                             "unknownAssumptions": unknown},
        "eventIntegrity": {"loopLinksChecked": len(continuations),
                           "throughLinksChecked": len(through),
                           "throughLinksWithheld": len(held),
                           "duplicateFirstEventIds": duplicate_events,
                           "duplicateLoopContinuationIds": duplicate_loops},
        "dayCoverage": day_coverage,
        "departureRanges": sorted(ranges, key=lambda x: (x["lineId"] or "", x["direction"] or "", x["dateGroup"] or "")),
        "structuralErrors": errors, "v9EvidenceChecks": v9_checks}

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, default=DEFAULT_NETWORK)
    parser.add_argument("--timetable", type=Path, default=DEFAULT_TIMETABLE)
    parser.add_argument("--v9-summary", type=Path, default=DEFAULT_V9)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    n, t = json.loads(args.network.read_text(encoding="utf8")), json.loads(args.timetable.read_text(encoding="utf8"))
    v9 = json.loads(args.v9_summary.read_text(encoding="utf8")) if args.v9_summary.is_file() else None
    result = audit_documents(n, t, v9)
    output = json.dumps(result, ensure_ascii=False, indent=2) + chr(10)
    if args.output: args.output.write_text(output, encoding="utf8", newline=chr(10))
    else: print(output, end="")
    return int(result["candidateStatus"] != "structurally_valid_withheld_evidence")

if __name__ == "__main__": raise SystemExit(main())

