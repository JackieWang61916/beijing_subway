"""Candidate reproducibility may pass while real departures remain unconfirmed."""

import json
import shutil
import pytest

from tools.data_pipeline.platform_evidence import REPORTS, PIN
from tools.data_pipeline.p0_refresh import encode, rows


def test_line15_acceptance_has_no_implicit_permission_to_promote():
    from tools.data_pipeline.line15_acceptance import public_gate

    result = public_gate()
    assert result["platformEvidenceSha256"] == PIN
    assert result["candidateChecksPass"]
    assert not result["finalMinuteAccepted"]
    assert not result["sameServiceMonthProven"]
    assert not result["productionPromotionAllowed"]
    assert result["physicalTripIdentity"] == "not_proven"
    assert result["unknownWalkSeconds"] == 4
    assert result["newConfirmedWalkingTimes"] == 0
    assert result["guardedBoardings"] == 256
    assert result["retimed"] == 0
    assert result["knownVersionConflicts"] == 192
    assert result["sixScenarioChecks"] == 9_271_680
    assert result["defaultChanges"] == 0
    assert result["trialChangedDatePairs"] == 1816
    assert result["trialSlackSeconds"] == {"30": 1816}
    assert result["unknownServiceChains"] == 24 and result["inferredSeams"] == 1556


def test_public_gate_fails_for_missing_pairs_changed_trial_or_claimed_arrivals(tmp_path):
    from tools.data_pipeline.line15_acceptance import public_gate, summary

    for path in REPORTS.glob("*.json*"):
        shutil.copyfile(path, tmp_path / path.name)
    public_gate(tmp_path)
    evidence = tmp_path / "trial_change_paths.jsonl"
    contents = evidence.read_bytes()
    for change in ({"day": 7}, {"spareSeconds": 0}, {"measured": True}, {"sourceRowId": 220}):
        first, *rest = contents.splitlines(keepends=True)
        evidence.write_bytes(encode({**json.loads(first), **change}) + b"".join(rest))
        with pytest.raises(ValueError):
            summary(tmp_path)
    evidence.write_bytes(contents)
    path = tmp_path / "acceptance.json"
    path.write_bytes(encode({**json.loads(path.read_bytes()), "finalMinuteAccepted": True}))
    with pytest.raises(ValueError):
        public_gate(tmp_path)
    risk = tmp_path / "station_mode_checks.jsonl"
    records = rows(risk)
    risk.write_bytes(b"".join(encode(x) for x in records[1:] + [records[-1]]))
    with pytest.raises(ValueError):
        summary(tmp_path)
