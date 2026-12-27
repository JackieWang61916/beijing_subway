import json

import pytest
from pathlib import Path

from tools.data_pipeline.network_timetable_audit import audit_documents


def test_full_network_audit_has_no_structural_errors():
    root = Path(__file__).resolve().parents[1]
    network_path = root / "apps/mobile/assets/beijing_route_candidate.json"
    timetable_path = root / "apps/mobile/assets/network_timetable.json"
    if not network_path.is_file() or not timetable_path.is_file():
        pytest.skip("Local full-network assets are not part of the public repository")
    result = audit_documents(
        json.loads(network_path.read_bytes()),
        json.loads(timetable_path.read_bytes()),
    )
    assert result["candidateStatus"] == "structurally_valid_withheld_evidence"
    assert result["network"]["lineCount"] == 29
    assert result["network"]["candidateBoardingNodes"] == 561
    assert result["timetable"]["patternCount"] == 348
    assert result["timetable"]["runCount"] == 20018
    assert result["eventIntegrity"]["loopLinksChecked"] == 1556
    assert result["eventIntegrity"]["duplicateFirstEventIds"] == {}
    assert result["eventIntegrity"]["duplicateLoopContinuationIds"] == {}
    assert result["transferEvidence"]["statusCounts"] == {
        "source_estimate": 182,
        "reverse_estimate": 79,
        "unknown_assumption": 4,
    }
    assert result["transferEvidence"]["officialTopologyCount"] == 260
    assert all(row["topologyStatus"] == "official_confirmed"
               and row["directionStatus"] == "official_confirmed"
               for row in result["transferEvidence"]["unknownAssumptions"])
    assert all(not row["missingOutgoingNodes"] and not row["missingIncomingNodes"]
               for row in result["dayCoverage"].values())


def test_audit_rejects_a_non_monotonic_pattern():
    root = Path(__file__).resolve().parents[1]
    network_path = root / "apps/mobile/assets/beijing_route_candidate.json"
    timetable_path = root / "apps/mobile/assets/network_timetable.json"
    if not network_path.is_file() or not timetable_path.is_file():
        pytest.skip("Local full-network assets are not part of the public repository")
    network = json.loads(network_path.read_bytes())
    timetable = json.loads(timetable_path.read_bytes())
    timetable["patterns"][0]["runs"][0][3] = timetable["patterns"][0]["runs"][0][2]
    result = audit_documents(network, timetable)
    assert result["candidateStatus"] == "structural_errors"
    assert any(item["reason"] == "non_increasing_clock"
               for item in result["structuralErrors"])


def test_audit_detects_unavailable_walks_and_mismatched_continuation_events():
    network = {
        "lines": [{"id": "L2"}],
        "nodes": [{"id": s, "lineId": "L2", "canBoardInCandidate": True} for s in "AB"],
        "rideEdges": [{"from": "A", "to": "B"}, {"from": "B", "to": "A"}],
        "transferEdges": [{"from": "A", "to": "B", "availableForTopologyQuery": False}],
    }
    pattern = {"lineId": "L2", "direction": "内环", "dateGroup": "全日",
               "weekdays": [1, 2, 3, 4, 5, 6, 7], "passing": [],
               "boardLimit": 2, "nodes": ["A", "B", "A", "B"],
               "runs": [[1, 9, 300, 303, 306, 309]]}
    table = {"patterns": [pattern], "walks": [{"fromNode": "A", "toNode": "B",
              "seconds": 60, "basis": "github_candidate", "status": "source_estimate"}]}
    reasons = lambda: {e["reason"] for e in audit_documents(network, table)["structuralErrors"]}
    assert {"unknown_loop_event", "unavailable_transfer"} <= reasons()
    table["walks"] = []
    table["patterns"].append({**pattern, "nodes": ["A", "B"], "runs": [[9, 0, 305, 309]]})
    assert "loop_continuation_mismatch" in reasons()
    table["patterns"][-1]["runs"][0][2] = 306
    assert not reasons()


@pytest.mark.parametrize("corrupt,reason", [
    ({"weekdays":[1,2,3,4,5,6,8]}, "invalid_weekdays"),
    ({"passing":[2]}, "invalid_passing"),
    ({"nodes":None}, "invalid_nodes"),
    ({"runs":[[1,0,300,None]]}, "clock_range"),
    ({"runs":[[0,0,300,303]]}, "invalid_event_id"),
    ({"boardLimit":-1}, "invalid_board_limit"),
])
def test_audit_returns_structured_errors_for_bad_clock_inputs(corrupt, reason):
    net = {"lines":[{"id":"C"}],
           "nodes":[{"id":s,"lineId":"C","canBoardInCandidate":True} for s in "ab"],
           "rideEdges":[{"from":"a","to":"b"}],"transferEdges":[]}
    row = {"lineId":"C","direction":"东行","dateGroup":"全日",
           "weekdays":[1,2,3,4,5,6,7],"nodes":["a","b"],"boardLimit":2,
           "passing":[], "runs":[[1,0,300,303]], **corrupt}
    result = audit_documents(net, {"patterns":[row],"walks":[]})
    assert reason in {r["reason"] for r in result["structuralErrors"]}

