"""Audit the full Beijing candidate timetable without promoting it to production."""
from __future__ import annotations
import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_NETWORK = ROOT / "apps/mobile/assets/beijing_route_candidate.json"
DEFAULT_TIMETABLE = ROOT / "apps/mobile/assets/network_timetable.json"
DEFAULT_V9 = ROOT / "data/staging/fastest_route/2026-12-12-v9/quality_summary.json"

def _validate_pattern(pattern: dict[str, Any], open_nodes: set[str]) -> list[str]:
    errors: list[str] = []
    line_id, nodes, runs, limit = (pattern.get(k) for k in ("lineId", "nodes", "runs", "boardLimit"))
    if not isinstance(line_id, str) or not line_id: errors.append("missing_line_id")
    if not isinstance(nodes, list) or len(nodes) < 2: errors.append("invalid_nodes")
    if not isinstance(limit, int) or not 2 <= limit <= len(nodes): errors.append("invalid_board_limit")
    if any(node not in open_nodes for node in nodes): errors.append("unknown_or_closed_node")
    if not isinstance(runs, list) or not runs:
        errors.append("empty_runs")
        return errors
    previous: list[int] | None = None
    for run in runs:
        if not isinstance(run, list) or len(run) != len(nodes) + 2:
            errors.append("run_shape"); continue
        clocks = run[2:]
        if any(not isinstance(v, int) or not 0 <= v <= 2879 for v in clocks): errors.append("clock_range")
        if any(a >= b for a, b in zip(clocks, clocks[1:])): errors.append("non_increasing_clock")
        if previous is not None and any(a > b for a, b in zip(previous, clocks)): errors.append("run_order_reversal")
        previous = clocks
    return sorted(set(errors))

def audit_documents(network: dict[str, Any], timetable: dict[str, Any],
                    v9_summary: dict[str, Any] | None = None) -> dict[str, Any]:
    open_nodes = {n["id"] for n in network.get("nodes", []) if n.get("canBoardInCandidate") is True}
    patterns, errors, ranges = timetable.get("patterns", []), [], []
    event_ids, loop_ids = Counter(), Counter()
    for index, pattern in enumerate(patterns):
        if not isinstance(pattern, dict):
            errors.append({"pattern": index, "reason": "not_object"}); continue
        for reason in _validate_pattern(pattern, open_nodes):
            errors.append({"pattern": index, "lineId": pattern.get("lineId"),
                           "direction": pattern.get("direction"), "dateGroup": pattern.get("dateGroup"),
                           "reason": reason})
        runs, nodes, passing = pattern.get("runs", []), pattern.get("nodes", []), set(pattern.get("passing", []))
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
                if run[1]: loop_ids[run[1]] += 1
    statuses = Counter(w.get("status") for w in timetable.get("walks", []))
    unknown = [{k: w.get(k) for k in ("fromNode", "toNode", "kind", "basis",
                                      "topologyStatus", "directionStatus")}
               for w in timetable.get("walks", []) if w.get("status") == "unknown_assumption"]
    duplicate_events = {str(k): v for k, v in event_ids.items() if v > 1}
    duplicate_loops = {str(k): v for k, v in loop_ids.items() if v > 1}
    day_coverage = {}
    for day in range(1, 8):
        starts, ends = set(), set()
        for p in patterns:
            if day not in p.get("weekdays", []): continue
            nodes, passing = p.get("nodes", []), set(p.get("passing", []))
            passenger = [n for i, n in enumerate(nodes) if i not in passing]
            starts.update(a for a, _ in zip(passenger, passenger[1:]))
            ends.update(b for _, b in zip(passenger, passenger[1:]))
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
        "eventIntegrity": {"duplicateFirstEventIds": duplicate_events,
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

