"""Station departure experiments do not authorize changing trip clocks in the app."""

import json
from pathlib import Path

import pytest

from tools.data_pipeline.line10_loop import RAW, active_view
from tools.data_pipeline.p0_refresh import digest, rows
from tools.data_pipeline.station_trials import STUDY, trial_view, load_trial, apply_findings


def test_trial_only_applies_to_the_observed_event_and_day():
    node = "L13:code:1321"
    run = dict(
        lineId="L13",
        nodes=[node, "L13:next"],
        direction="东行",
        dateGroup="工作日",
        boardLimit=2,
        passing=[],
        runs=[[9, 0, 334, 338]],
    )
    table = dict(patterns=[run], routingEligible=False, productionPromotionAllowed=False)
    shift = dict(
        sourceKey="images/514.jpg",
        node=node,
        lineId="L13",
        dateGroup="工作日",
        direction="东行",
        firstEventId=9,
        previous=334,
        observed=335,
    )
    result = trial_view(table, [shift])
    assert result["patterns"][0]["runs"][0] == [9, 0, 335, 338]
    assert table["patterns"][0]["runs"][0] == [9, 0, 334, 338]
    for fault in [
        dict(previous=333),
        dict(dateGroup="双休日"),
        dict(node="L13:next"),
        dict(observed=338),
        dict(direction="西行"),
        dict(firstEventId=999),
    ]:
        with pytest.raises(ValueError):
            trial_view(table, [{**shift, **fault}])
    with pytest.raises(ValueError):
        trial_view(table, [shift, shift])


def test_separate_replay_of_seventy_eight_sources():
    assets = Path("apps/mobile/assets")
    if not (RAW / "station-followup/images/514.jpg").exists():
        pytest.skip("local operator chart snapshots required")
    t = active_view(assets)
    base = digest(assets / "network_timetable.json")
    report = load_trial(RAW, json.loads((assets / "beijing_route_candidate.json").read_bytes()), t)
    assert len(report["stations"]) == 78
    assert len(report["edits"]) == 411
    assert sum(len(row["clocks"]) for row in report["tables"]) == 707
    assert sum(row["boardingCount"] for row in report["stations"]) == 12256
    assert all(e["observed"] - e["previous"] == 1 for e in report["edits"])
    alt = trial_view(t, report["edits"])
    assert digest(assets / "network_timetable.json") == base
    for a, b in zip(t["patterns"], alt["patterns"], strict=True):
        if a["lineId"] == "CAE" and a["direction"] == "进城":
            assert all(x[2] == y[2] and x[5:] == y[5:] for x, y in zip(a["runs"], b["runs"], strict=True))
        elif a["lineId"] == "L13" and a["nodes"][0] == "L13:code:1321":
            assert all(x[3:] == y[3:] for x, y in zip(a["runs"], b["runs"], strict=True))
        else:
            assert a == b


def test_public_record_and_queue_keep_trial_withheld():
    data = rows(STUDY / "station_replay.jsonl")
    assert len(data) == 78 and sum(x["changes"] for x in data) == 411
    assert all(x["postedSha256"] == x["peerSha256"] for x in data)
    assert sum(x["archiveMatch"] for x in data) == 62
    assert sum(x["changes"] for x in data if x["lineId"] == "L13") == 275
    report = json.loads((STUDY / "trial_impact.json").read_bytes())
    assert report["datePairs"] == 772640 and report["productionPromotionAllowed"] is False
    assert report["defaultApplied"] is False and report["physicalTripIdentity"] == "not_proven"
    assert report["changedDatePairs"] * 2 == report["forwardBoundaryChecks"]
    items = rows(Path("data/sources/network_timetable_review_queue.jsonl"))
    six = [
        r for r in items if r["lineId"] in ("L13", "CAE") and r["issueType"] == "poster_sequence_difference"
    ]
    assert len(six) == 6
    assert sum(len(r["eventIds"]) for r in six) == 411
    # Reconstruct the historic queue from its archived boarding records, not from current status flags.
    historical = {r["sourceKey"]:r["firstEventIds"] for r in rows(Path("data/sources/p0_2026-12-27/boarding_gaps.jsonl"))}
    for item in six:
        key=item["sourceCandidates"][0]["key"]
        assert historical[key]==item["eventIds"]
        item["currentCandidate"]={"warningAtBoarding":bool(historical[key])}
        item["manualReview"]={}
    apply_findings(six)
    assert all(
        r["currentCandidate"]["warningAtBoarding"] and r["manualReview"]["defaultApplied"] is False
        for r in six
    )
    assert all(r["reviewStatus"] == "station_trial_only" for r in six)
