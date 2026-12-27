import json

import pytest
from pathlib import Path

from tools.data_pipeline.network_timetable_review_queue import build_queue


def test_review_queue_contains_all_withheld_l1_l8_records():
    root = Path(__file__).resolve().parents[1]
    timetable_path = root / "apps/mobile/assets/network_timetable.json"
    if not timetable_path.is_file():
        pytest.skip("Local full-network assets are not part of the public repository")
    timetable = json.loads(timetable_path.read_bytes())
    queue = build_queue(timetable)
    assert len(set(item["queueId"] for item in queue)) == len(queue)
    assert sum(item["reviewStatus"] == "withheld_confirmed_minute_no_seconds" for item in queue) == 18
    assert sum(item["issueType"] == "official_chart_conflict" for item in queue) == 2
    assert sum(item["issueType"] == "station_boundary_discrepancy" for item in queue) == 47
    assert sum(item["issueType"] == "missing_public_boundary" for item in queue) == 26
    assert (
        next(item for item in queue if item["queueId"] == "p0-l8-022")["manualReview"]["clock"]
        == "23:21"
    )
    assert sum(item["issueType"] == "transfer_direction_and_type" for item in queue) == 4
    assert sum(item["reviewStatus"] == "verified_topology_withheld_time" for item in queue) == 4
    assert sum(item["conclusion"] is None for item in queue) == 0
    assert all(item["sourceCandidates"] for item in queue)
    assert all(item["station"] and item["toStation"] for item in queue)
    assert all(
        item["lineId"] == "L8" for item in queue if item["issueType"] == "adjacent_station_same_minute"
    )
    short_turns = [item for item in queue if item["issueType"] == "short_or_partial_route_station_count"]
    assert len(short_turns) == 4
    assert all(item["eventIds"] for item in short_turns)
    assert sum(item["currentCandidate"]["recoveredCompleteRuns"] for item in short_turns) == 38
    assert all(item["manualReview"]["boundaryEvidence"] for item in short_turns)
    assert all(not item["manualReview"]["routeIdentityConfirmed"] for item in short_turns)
    assert all(item["manualReview"]["sameMonthSource"] for item in short_turns)
    assert all(not item["manualReview"]["eventScopeConfirmed"] for item in short_turns)
    transfer_items = [item for item in queue if item["issueType"] == "transfer_direction_and_type"]
    assert all(item["manualReview"]["directionConfirmed"] for item in transfer_items)
    assert all(item["manualReview"]["transferTypeConfirmed"] for item in transfer_items)
    assert all(not item["manualReview"]["sameMonthSource"] for item in transfer_items)
    assert all(item["currentCandidate"]["timingSeconds"] is None for item in transfer_items)
    assert sorted(item["currentCandidate"]["plannerGapSec"] for item in transfer_items) == [
        68,
        158,
        300,
        300,
    ]
    (dispute,) = [x for x in queue if x["issueType"] == "official_boarding_dispute"]
    assert dispute["eventIds"] == [383976]
    assert dispute["station"] == "阎村东" and dispute["toStation"] == "燕山"
    assert dispute["currentCandidate"]["chartLast"] == 1339
    assert dispute["currentCandidate"]["publishedLast"] == 1350
    assert {x["key"] for x in dispute["sourceCandidates"]} == {
        "images/m24-29.jpg",
        "images/m24-31.jpg",
        "moa/bounds-24",
    }
    assert dispute["reviewStatus"] == "warning_candidate_only"
    through = [x for x in queue if x["issueType"] == "through_station_minute_conflict"]
    assert {x["station"] for x in through} == {"白堆子", "丰台东大街", "丰台科技园"}
    assert all(x["reviewStatus"] == "withheld_through_link" for x in through)
    posted = [
        x for x in queue if x["issueType"] in ("poster_sequence_difference", "dwell_supplement_scope")
    ]
    assert len(posted) == 96
    assert all(x["sourceCandidates"][0]["sha256"] for x in posted)
    assert all(x["currentCandidate"]["retimed"] is False for x in posted)
    assert any(372296 in item["eventIds"] for item in posted)
