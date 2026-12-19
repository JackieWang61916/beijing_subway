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
    assert result["network"]["lineCount"] == 28
    assert result["network"]["candidateBoardingNodes"] == 540
    assert result["timetable"]["patternCount"] == 335
    assert result["timetable"]["runCount"] == 19375
    assert result["eventIntegrity"]["duplicateFirstEventIds"] == {}
    assert result["eventIntegrity"]["duplicateLoopContinuationIds"] == {}
    assert result["transferEvidence"]["statusCounts"] == {
        "source_estimate": 157,
        "reverse_estimate": 56,
        "unknown_assumption": 4,
    }
    assert result["transferEvidence"]["officialTopologyCount"] == 6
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

