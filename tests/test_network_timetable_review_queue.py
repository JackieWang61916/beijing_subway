import json

import pytest
from pathlib import Path

from tools.data_pipeline.network_timetable_review_queue import build_queue


def test_review_queue_contains_all_withheld_l1_l8_records():
    root=Path(__file__).resolve().parents[1]
    timetable_path=root/"apps/mobile/assets/network_timetable.json"
    if not timetable_path.is_file():
        pytest.skip("Local full-network assets are not part of the public repository")
    timetable=json.loads(timetable_path.read_bytes())
    queue=build_queue(timetable)
    assert len(queue)==26
    assert sum(item["lineId"]=="L8" for item in queue)==18
    assert sum(item["lineId"]=="L1-BT" for item in queue)==4
    assert sum(item["reviewStatus"]=="withheld_confirmed_minute_no_seconds" for item in queue)==16
    assert sum(item["reviewStatus"]=="withheld_archive_month_mismatch" for item in queue)==2
    assert sum(item["reviewStatus"]=="withheld_current_month_notice_scope_unresolved" for item in queue)==4
    assert sum(item["issueType"]=="transfer_direction_and_type" for item in queue)==4
    assert sum(item["reviewStatus"]=="verified_topology_withheld_time" for item in queue)==4
    assert sum(item["conclusion"] is None for item in queue)==0
    assert all(item["sourceCandidates"] for item in queue)
    assert all(item["station"] and item["toStation"] for item in queue)
    assert all(item["lineId"]=="L8" for item in queue if item["issueType"]=="adjacent_station_same_minute")
    short_turns=[item for item in queue if item["lineId"]=="L1-BT"]
    assert all(item["manualReview"]["boundaryEvidence"] for item in short_turns)
    assert all(not item["manualReview"]["routeIdentityConfirmed"] for item in short_turns)
    assert all(item["manualReview"]["sameMonthSource"] for item in short_turns)
    assert all(not item["manualReview"]["eventScopeConfirmed"] for item in short_turns)
    transfer_items=[item for item in queue if item["issueType"]=="transfer_direction_and_type"]
    assert all(item["manualReview"]["directionConfirmed"] for item in transfer_items)
    assert all(item["manualReview"]["transferTypeConfirmed"] for item in transfer_items)
    assert all(not item["manualReview"]["sameMonthSource"] for item in transfer_items)
    assert all(item["currentCandidate"]["timingSeconds"] is None for item in transfer_items)

