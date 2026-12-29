"""Cross-check routing without publishing an operator timetable."""

import json

import pytest

from tools.data_pipeline.network_route_quality import cutoff_delta
from tools.data_pipeline.transfer_profile import REPORTS, PIN
from tools.data_pipeline.p0_refresh import rows


def test_only_estimates_that_shorten_walking_can_never_advance_a_cutoff():
    prior = [[None, 1350], [1230, None]]
    assert cutoff_delta(["甲", "乙"], prior, [[None, 1353], [1230, None]]) == [("甲", "乙", 1350, 1353)]
    for wrong in [[[None, 1349], [1230, None]], [[None, None], [1230, None]], [[None, 1350]]]:
        with pytest.raises(ValueError):
            cutoff_delta(["甲", "乙"], prior, wrong)


def test_optional_transfer_report_has_four_day_certificates():
    cert = json.loads((REPORTS / "estimated_cutoffs.json").read_bytes())
    assert cert["checks"] == 1545280 and cert["mismatches"] == 0
    assert cert["transferReferenceSha256"] == PIN
    assert cert["defaultEnabled"] is False and cert["measured"] is False
    assert [q["day"] for q in cert["rows"]] == [1, 5, 6, 7]
    assert all(q["earlier"] == 0 and q["same"] + q["later"] == 193160 for q in cert["rows"])


def test_comparison_distinguishes_wait_and_walk():
    results = rows(REPORTS / "profile_checks.jsonl")
    assert len(results) >= 800
    assert all(
        (r["estimated"] is None and r["baseline"] is None)
        or (
            r["estimated"] is not None
            and (r["baseline"] is None or r["estimated"]["end"] <= r["baseline"]["end"])
        )
        for r in results
    )
    for r in results:
        for mode in ("baseline", "estimated"):
            q = r[mode]
            if q:
                assert q["end"] - r["minute"] * 60 == q["walk"] + q["wait"] + q["ride"] + q["buffer"]


def test_round_reference_keeps_later_labels_and_waits_for_a_passage():
    from tools.data_pipeline.pareto_reference import RoundReference

    def route(eid, u, v, a, b):
        return dict(
            weekdays=[1], nodes=[u, v], boardLimit=2, runs=[[eid, 0, a, b]], passing=[], direction="正向"
        )

    data = dict(
        patterns=[
            route(1, "A", "B", 100, 103),
            route(2, "A", "C", 101, 105),
            route(3, "X", "Z", 108, 110),
            route(4, "Y", "Z", 109, 112),
            route(5, "Z", "D", 113, 119),
            route(6, "A", "D", 100, 123),
        ],
        walks=[
            dict(fromNode="B", toNode="X", seconds=240),
            dict(fromNode="C", toNode="Y", seconds=60, entryWindows=[dict(startMinute=108, endMinute=120)]),
        ],
    )
    oracle = RoundReference(data, 1)
    assert oracle.frontier({"A"}, {"Z"}, 100) == [(6600, 1, 240), (6720, 1, 60)]
    assert oracle.frontier({"A"}, {"D"}, 100) == [(7140, 2, 60), (7380, 0, 0)]
    assert oracle.frontier({"A"}, {"D"}, 100, margin=61) == [(7380, 0, 0)]
    assert oracle.frontier({"D"}, {"A"}, 100) == []


def test_complete_frontier_report():
    report = json.loads((REPORTS / "route_quality.json").read_bytes())
    assert report["profilesCompared"] >= 1600 and report["differences"] == 0
    assert report["directedWalkEstimatesCovered"] == 14
    assert report["productionPromotionAllowed"] is False
