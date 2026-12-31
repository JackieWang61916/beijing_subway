"""Final audit history stays usable on clean checkouts without a service bundle."""

import json
from pathlib import Path

import pytest

from tools.data_pipeline.minute_review import REPORTS, ASSET, REVIEW_DATE
from tools.data_pipeline.p0_refresh import rows

QUEUE = REPORTS.parent / "network_timetable_review_queue.jsonl"


def test_passenger_scopes_and_history_remain_distinct():
    items = rows(QUEUE)
    index = {r["queueId"]: r for r in items}
    assert len(index) == len(items)
    corrected = [r for r in items if r["reviewStatus"] == "reviewed_departure_minutes"]
    assert len(corrected) == 22
    assert sum(len(r["currentCandidate"]["resolvedWarningIds"]) for r in corrected) == 27
    assert sum(r["currentCandidate"]["appliedBoardings"] for r in corrected) == 28
    assert all(
        r["manualReview"]["checkedOn"] == REVIEW_DATE and not r["currentCandidate"]["retimed"]
        for r in corrected
    )
    tgy = index["p0-poster-mtr-z_wxKWFnl5u4_RJEBE1Pd"]
    assert tgy["currentCandidate"]["linkedEventIds"] == [241528]
    assert sorted(tgy["eventIds"]) == [241528, 241529]
    assert {r["station"] for r in items if r["reviewStatus"] == "confirmed_station_boundary"} == {
        "昌平西山口",
        "西直门",
    }
    held = [r for r in items if r["reviewStatus"] == "held_published_boundaries"]
    assert sum(len(r["currentCandidate"]["warningEventIds"]) for r in held) == 6
    assert all(r["manualReview"]["serviceMonthProven"] is False for r in held)
    scope = index["p0-poster-mtr-EubpZkd_ZTziea-wJ7sDQ"]
    assert scope["reviewStatus"] == "restrict_unproven_tail"
    assert scope["eventIds"] == [243119] and scope["currentCandidate"]["retainedTerminal"] == "公益西桥"
    assert len([r for r in items if r["reviewStatus"] == "restored_poster_through_candidate"]) == 3
    assert len([r for r in items if r["reviewStatus"] == "withheld_through_link"]) == 0
    alerts = [r for r in items if r["reviewStatus"] == "warn_unmatched_boarding"]
    assert len(alerts) == 13 and sum(len(r["eventIds"]) for r in alerts) == 244
    assert all(r["currentCandidate"]["warningAtBoarding"] for r in alerts)
    cir = [r for r in items if r["issueType"] == "loop_seam_inference" and r["lineId"] == "L2"]
    assert len(cir) == 4 and sum(len(r["eventIds"]) for r in cir) == 645
    assert sum(r["currentCandidate"]["unassignedStarts"] for r in cir) == 46
    assert len([r for r in items if r["issueType"] == "no_operator_station_chart"]) == 2


def test_four_transfer_reviews_reconcile_with_the_ten_approaches():
    transfers = rows(REPORTS.parent / "network_transfer_review_queue.jsonl")
    published = [r for r in rows(QUEUE) if r["issueType"] == "transfer_direction_and_type"]
    assert published == transfers and len(transfers) == 4
    assert sum(len(v["currentCandidate"]["approaches"]) for v in transfers) == 10
    for review in transfers:
        cp = review["currentCandidate"]
        assert cp["timingSeconds"] is None and cp["assumptionSeconds"] == 300
        assert review["manualReview"]["checkedOn"] == REVIEW_DATE
        assert review["manualReview"]["measuredWalkingTime"] is False
        assert all(r["walkMeasured"] is False for r in cp["approaches"])
        assert all(r["requiresExit"] == (review["station"] == "荣昌东街") for r in cp["approaches"])
        assert "gh/metadata.json5" in {r.get("key") for r in review["sourceCandidates"]}


def test_incomplete_assets_cannot_retire_warning_ids():
    assets = Path("apps/mobile/assets")
    if not (assets / ASSET).is_file():
        pytest.skip("requires private research assets")
    from tools.data_pipeline.network_timetable_review_queue import build_queue

    with pytest.raises(ValueError):
        build_queue(
            json.loads((assets / "network_timetable.json").read_bytes()),
            minute_reference=json.loads((assets / ASSET).read_bytes()),
        )
