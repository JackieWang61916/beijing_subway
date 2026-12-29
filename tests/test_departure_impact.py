"""Last train and multi-objective certification for the exact installed station supplement."""

import json
from pathlib import Path

import pytest

from tools.data_pipeline.departure_review import ASSET, PIN, REPORTS
from tools.data_pipeline.p0_refresh import rows


def read(name):
    return json.loads((REPORTS / name).read_bytes())


def test_profiles_replay_the_actual_airport_and_line13_edges():
    report = read("route_quality.json")
    assert report["sourceSha256"][ASSET] == PIN
    assert report["differences"] == 0 and report["profilesCompared"] > 1992
    records = rows(REPORTS / "profile_checks.jsonl")
    assert len(records) * 2 == report["profilesCompared"]
    for place in ["三元桥", "2号航站楼", "3号航站楼", "西直门", "新街口"]:
        assert {q["day"] for q in records if q["from"] == place} == {1, 5, 6, 7}
    assert all(not q["baseline"] or q["estimated"]["end"] <= q["baseline"]["end"] for q in records)


def test_all_pairs_include_standard_and_extra_conditions():
    report = read("all_station_cutoffs.json")
    estimate = read("estimated_cutoffs.json")
    assert report["checks"] == 6181120 and estimate["checks"] == 1545280
    assert report["sourceSha256"] == estimate["sourceSha256"]
    assert report["sourceSha256"][ASSET] == PIN
    assert report["mismatches"] == estimate["mismatches"] == 0
    assert report["stationGroups"] == 440
    assert {(r["scenario"], r["day"]) for r in report["rows"]} == {
        (mode, d) for mode in ("standard", "cautious", "margin", "slow_walk") for d in (1, 5, 6, 7)
    }
    golden = json.loads(Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes())
    assert golden["departureReferenceSha256"] == PIN
    assert all(row["mismatches"] == 0 for row in golden["intervals"])


def test_impact_does_not_use_a_route_drawing_as_a_train():
    report = read("impact.json")
    assert report["operatorRequests"] == 196
    assert report["operatorReachFlags"] == 0
    assert report["verifiedDirectionPanels"] == 78
    assert report["verifiedStationEvents"] == 411 and report["correctedBoardings"] == 405
    assert report["activeWarnings"] == 33
    assert report["heldBoundaries"] == 6
    assert report["frozenV11Changed"] is False and not report["productionPromotionAllowed"]
    assert report["baseCutoffsCompared"] == 772640
    assert report["crossChecks"] == 196 * 4
    assert report["freshDateGroups"] == [1, 5, 6, 7]
    assert report["earliestArrivalChecks"] == 800
    assert len(rows(REPORTS / "route_receipts.jsonl")) == 196
    assert len(rows(REPORTS / "official_checks.jsonl")) == 196
    for mode, days in report["cutoffChanges"].items():
        assert all(sum(x.values()) == 193160 for x in days.values())
    assert sum(r["earlier"] for r in report["cutoffChanges"]["cautious"].values()) == 0


def test_every_station_event_is_routable_in_its_day_group():
    audits = rows(REPORTS / "direct_departure_checks.jsonl")
    assert len(audits) == 156
    assert sum(r["checks"] for r in audits) == 24498
    assert all(r["reachable"] == r["checks"] == r["direct"] + r["shared"] + r["otherChoice"] for r in audits)
    assert all(r["direct"] + r["shared"] > 0 for r in audits)
    assert sum(r["shared"] for r in audits) == 354
    assert {r["day"] for r in audits} == {1, 5, 6, 7}
    assert all(r["mismatches"] == 0 and r["departureReferenceSha256"] == PIN for r in audits)


def test_parallel_line_choices_are_real_and_do_not_erase_line13():
    audit = rows(REPORTS / "direct_departure_checks.jsonl")
    assert sum(r["parallelEarlier"] for r in audit) == 14
    assert sum(r["parallelTied"] for r in audit) == 184
    assert sum(r["replayedOnLine13"] for r in audit) == 198
    for r in audit:
        assert r["parallelEarlier"] + r["parallelTied"] == r["replayedOnLine13"] == r["otherChoice"]
        if r["otherChoice"]:
            assert r["station"] in ("清河站", "西二旗") and r["lineId"] == "L13"


def test_all_changed_cutoffs_reach_the_destination_with_a_verified_departure():
    report = read("change_replay.json")
    assert report["checks"] == 2 * 3572
    assert report["newlyReachable"] == report["previouslyUnreachable"] == 3572
    assert report["standard"]["sameMinuteTransfers"] == 8
    assert report["standard"]["sameMinuteStations"] == {"西直门": 8}
    assert report["standard"]["reviewedLegs"] == 108
    assert report["cautious"]["heldUsed"] == 0
    assert report["cautious"]["maxDelta"] == 25
    assert all(
        v["newOnly"] == v["reviewedLegs"]
        for v in (report[x] for x in ("standard", "cautious", "estimates", "slow_walk", "margin"))
    )


def test_cutoff_page_uses_only_reported_edges_and_correct_service_group():
    from tools.data_pipeline.p0_matrix_report import add_cutoff_notices

    data = {
        "stations": ["新街口", "朱辛庄"],
        "index": [-1, 0, 1, -1],
        "profiles": [[1406, 1392, 1380, 1380], [1390] * 4],
    }
    delta = {
        "origin": "新街口",
        "destination": "朱辛庄",
        "day": 1,
        "mode": "standard",
        "before": 1398,
        "after": 1406,
    }
    proof = {
        "origin": "新街口",
        "destination": "朱辛庄",
        "day": 1,
        "mode": "standard",
        "delta": 8,
        "waitingMarginZero": ["西直门"],
        "firstEventIds": [131534],
    }
    assert add_cutoff_notices(data, [delta], [proof]) == {4: [1398, ["西直门"]]}
    for changed in [
        dict(delta, day=5),
        dict(delta, after=1407),
        dict(delta, origin="朱辛庄", destination="新街口"),
    ]:
        with pytest.raises(ValueError):
            add_cutoff_notices(data, [changed], [proof])
    with pytest.raises(ValueError):
        add_cutoff_notices(data, [delta], [dict(proof, delta=9)])
