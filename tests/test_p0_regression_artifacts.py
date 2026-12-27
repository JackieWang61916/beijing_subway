"""Public checks work on a clean checkout; full sources and clocks remain local."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from tools.data_pipeline.last_train_reference import reverse_reachability
from tools.data_pipeline.p0_evidence import PUBLIC
from tools.data_pipeline.p0_refresh import rows
from tools.data_pipeline.p0_report import DAYS, PERIODS, SCENARIOS, EVENINGS


def test_all_partial_line_one_events_link_to_the_exact_poster_without_assuming_boarding():
    data = rows(PUBLIC / "short_turn_events.jsonl")
    assert len({r["eventId"] for r in data}) == len(data) == 61
    assert len({r["sourceKey"] for r in data}) == 31
    assert all(r["passengerBoarding"] is None and r["operatorTripId"] is None for r in data)
    assert all(r["station"] != "苹果园" and r["direction"] == "西行" for r in data)
    queued = [
        r
        for r in rows(PUBLIC.parent / "network_timetable_review_queue.jsonl")
        if r["lineId"] == "L1-BT" and r["issueType"] == "short_or_partial_route_station_count"
    ]
    assert len(queued) == 4
    for q in queued:
        proof = [r for r in data if r["firstEventId"] == q["eventIds"][0]]
        assert [r["eventId"] for r in proof] == q["eventIds"]
        assert proof[-1]["station"] == "古城" and q["manualReview"]["sameServiceMonthProven"] is False


def test_observations_cover_every_line_and_never_claim_real_last_train_reachability():
    pairs = rows(PUBLIC / "route_comparison.jsonl")
    summary = json.loads((PUBLIC / "summary.json").read_bytes())
    assert len(pairs) == summary["earliestArrivalChecks"] == 800
    assert summary["operatorLineCount"] == summary["localLineCount"] == 29
    assert len({(p["from"], p["to"], p["day"], p["minute"]) for p in pairs}) == 800
    assert len({(p["from"], p["to"]) for p in pairs}) == 40
    assert Counter((p["day"], p["minute"]) for p in pairs) == Counter(
        {(d, m): 40 for d in DAYS for m in PERIODS}
    )
    source = {
        r["key"]: r for f in ("receipts.jsonl", "additional_queries.jsonl") for r in rows(PUBLIC / f)
    }
    assert len({p["sourceKey"] for p in pairs}) == summary["operatorRequests"] == 200
    inconsistent = set()
    for r in pairs:
        assert r["officialReachable"] is None and r["sourceKey"] in source
        if not r["plannerTotalsConsistent"]:
            inconsistent.add(r["sourceKey"])
        if not r["durationComparable"]:
            assert r["elapsedDifferenceSec"] is None and r["rideGapSec"] is None
        if r["candidateReachable"]:
            assert r["candidateFirstEventIds"] and all(r["candidateFirstEventIds"])
            assert len(r["candidateLines"]) == len(r["candidateFirstEventIds"])
        else:
            assert r["candidateLines"] is None
    assert len(inconsistent) == summary["inconsistentOperatorRequests"] == 25
    assert sum(row["sameLegsWithWalk"] for row in summary["timedComparisons"].values()) == 142
    assert sum(row["sameLegsComparable"] for row in summary["timedComparisons"].values()) == 458
    assert summary["operatorPairsWithInvariantPlans"] == 40
    transfers = rows(PUBLIC / "transfers.jsonl")
    assert len(transfers) == 265 and all(r["measuredWalkSec"] is None for r in transfers)
    assert all("legacyMapCostSec" not in r for r in transfers)
    assert sum(r["legacyComparison"] == "match" for r in transfers) == 5


def test_cutoff_matrix_is_versioned_and_covers_all_date_groups_and_conditions():
    matrix = json.loads(Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes())
    assert len(matrix["cutoffs"]) == 160
    assert len(matrix["intervals"]) == len(DAYS) * len(EVENINGS)
    assert sum(r["comparisons"] for r in matrix["intervals"]) == 5_408_480
    assert all(not r["mismatches"] for r in matrix["intervals"])
    default = {(r["day"], r["from"], r["to"]): r["minute"] for r in matrix["cutoffs"]}
    assert len(default) == 160
    scenarios = set()
    for r in matrix["sensitivity"]:
        key = r["day"], r["from"], r["to"]
        assert r["baselineMinute"] == default[key]
        conditions = r["unknown"], r["buffer"], r["avoidDisputed"]
        assert conditions in SCENARIOS and (key, conditions) not in scenarios
        scenarios.add((key, conditions))
    assert len(scenarios) == 960
    current = Path("apps/mobile/assets/network_timetable.json")
    if current.is_file():
        assert hashlib.sha256(current.read_bytes()).hexdigest() == matrix["timetableSha256"]


def test_public_warning_index_has_one_source_per_affected_platform_and_direction():
    photos = {p["key"]: p for p in rows(PUBLIC / "poster_inventory.jsonl")}
    warnings = rows(PUBLIC / "boarding_gaps.jsonl")
    assert len(warnings) == 53
    seen = set()
    for r in warnings:
        src = photos[r["sourceKey"]]
        assert src["status"] == "operator_conflict" and not r["retimed"]
        assert src["peerStatus"] == "matches_later_reference"
        assert r["direction"] == src["direction"] and r["dateGroup"] == src["dateGroup"]
        for eid in r["firstEventIds"]:
            assert (r["node"], eid) not in seen
            seen.add((r["node"], eid))
    assert len(seen) == 1853
    assert sum(p.get("nonBoardingMarks", 0) for p in photos.values()) == 25


def test_all_pairs_matrix_merge_cannot_confirm_an_intermediate_transfer_only():
    table = dict(
        patterns=[
            dict(
                nodes=["A", "X"],
                weekdays=[1],
                boardLimit=2,
                passing=[],
                direction="东行",
                runs=[[1, 0, 1320, 1323], [2, 0, 1330, 1333]],
            ),
            dict(
                nodes=["Y", "B"],
                weekdays=[1],
                boardLimit=2,
                passing=[],
                direction="南行",
                runs=[[3, 0, 1335, 1340]],
            ),
        ],
        walks=[dict(fromNode="X", toNode="Y", seconds=120)],
    )
    groups = [["A"], ["X", "Y"], ["B"]]
    normal, with_extra = [], []
    reverse_reachability(table, groups, 1, [1300], all_latest=normal)
    reverse_reachability(table, groups, 1, [1300], all_latest=with_extra, margin=1)
    assert normal[0] == [None, 1330, 1330]
    assert with_extra[0] == [None, 1330, 1320]
