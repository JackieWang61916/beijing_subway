import json
from pathlib import Path

import pytest

from tools.data_pipeline.line10_impact import compare_profiles, verify_routes
from tools.data_pipeline.line10_loop import ASSET, CHECKS
from tools.data_pipeline.p0_refresh import rows, digest


def test_differences_require_an_identical_matrix_and_station_order():
    one = dict(stations=["甲", "乙"], index=[-1, 0, 1, -1], profiles=[[1200] * 16, [1198] * 16])
    two = {**one, "profiles": [[1200] * 4 + [1199] + [1200] * 11, [1198] * 16]}
    result, changes = compare_profiles(one, two)
    assert len(changes) == 1
    assert result["cautious"]["1"]["earlier"] == 1
    assert result["standard"]["7"]["same"] == 2
    with pytest.raises(ValueError):
        compare_profiles(one, {**two, "stations": ["乙", "甲"]})
    with pytest.raises(ValueError):
        compare_profiles(one, {**two, "index": [-1, 0, -1, -1]})


def test_impact_replay_distinguishes_operator_route_from_catchable_train():
    report = json.loads((CHECKS / "impact.json").read_bytes())
    assert report["operatorRequests"] == 204
    assert report["operatorReachFlags"] == 0
    assert report["samePlanPairs"] == 102
    assert report["directEdges"] == 90
    assert report["postersByDayChecked"] == 360
    assert report["lastAndNextChecked"] == 720
    assert report["candidateComparisons"] == 816
    assert report["directedChecks"] == 5408480
    assert report["earliestArrivalChecks"] == 800
    assert report["changedOD"] == 13 and report["changedDatePairs"] == 26
    assert report["maximumAdvance"] == 3
    verify_routes(rows(CHECKS / "official_route_checks.jsonl"), rows(CHECKS / "route_receipts.jsonl"))
    assert len(rows(CHECKS / "route_comparison.jsonl")) == 800
    changes = rows(CHECKS / "cutoff_changes.jsonl")
    assert len(changes) == 26
    assert all(
        r["origin"] == "三元桥"
        and r["day"] in (1, 5)
        and r["mode"] == "cautious"
        and r["before"] == 1394
        and r["after"] == 1391
        for r in changes
    )
    cert = json.loads((CHECKS / "all_station_cutoffs.json").read_bytes())
    assert cert["checks"] == 6181120 and cert["mismatches"] == 0
    assert (
        cert["sourceSha256"][ASSET] == json.loads((CHECKS / "summary.json").read_bytes())["referenceSha256"]
    )
    for k, v in cert["sourceSha256"].items():
        local = Path("apps/mobile/assets") / k
        if local.exists():
            assert digest(local) == v
