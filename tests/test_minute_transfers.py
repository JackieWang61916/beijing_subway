"""No conversion from a planner's elapsed time, stairs or distance to walking speed."""

from collections import Counter
from pathlib import Path

import pytest

from tools.data_pipeline.minute_review import REPORTS, WORK, network_view
from tools.data_pipeline.minute_transfers import (
    derive_approaches,
    pair_controls,
    inspect_transfers,
    cutoff_for,
)
from tools.data_pipeline.p0_refresh import rows

ASSETS = Path("apps/mobile/assets")


def test_zero_never_becomes_free_transfer_and_reverse_is_not_measured():
    o = [
        {
            "from": "房山线",
            "from_direction": "出城",
            "to": "燕房线",
            "to_direction": "出城",
            "minutes": 0,
            "distance": 10,
            "stairs": 0,
        },
        {
            "from": "房山线",
            "from_direction": "出城",
            "to": "燕房线",
            "to_direction": "进城",
            "minutes": 1,
            "distance": 30,
            "stairs": 68,
        },
    ]
    evidence = derive_approaches(o, "房山线", "出城", "燕房线", "出城")
    assert evidence["estimateSeconds"] is None and evidence["seconds"] is None
    assert evidence["upstreamMinutes"] == 0
    assert evidence["distanceMetres"] == 10
    t1 = [
        {
            "from": "亦庄线",
            "to": "亦庄T1线",
            "to_direction": "东北行",
            "minutes": 3.5,
            "distance": 170,
            "stairs": 143,
        }
    ]
    direct = derive_approaches(t1, "亦庄线", "出城", "亦庄T1线", "东北行")
    reverse = derive_approaches(t1, "亦庄T1线", "东北行", "亦庄线", "出城")
    assert direct["estimateSeconds"] == 210 and direct["seconds"] is None
    assert reverse["seconds"] is reverse["estimateSeconds"] is None
    assert reverse["basis"] == "reverse_not_observed"
    with pytest.raises(ValueError):
        derive_approaches(t1, "亦庄线", "出城", "亦庄T1线", "西南行")


def test_only_same_minute_matching_single_legs_are_valid_controls():
    def leg(code, a, b, start, end):
        return [[code, a, str(start)], [code, b, str(end)]]

    half = leg("95", "甲", "乙", 0, 191)
    trip = [half, leg("92", "乙", "丙", 350, 543)]
    controls = {("95", "甲", "乙", 415): (191, "x"), ("92", "乙", "丙", 415): (193, "y")}
    assert pair_controls(trip, 415, controls) == (159, ["x", "y"])
    with pytest.raises(ValueError):
        pair_controls(trip, 416, controls)
    for bad in (
        trip[:1],
        [half, leg("92", "丁", "丙", 350, 543)],
        [half, leg("92", "乙", "丙", 188, 381)],
        [half, leg("92", "乙", "丙", 350, 544)],
    ):
        with pytest.raises(ValueError):
            pair_controls(bad, 415, controls)


def test_transfer_must_allow_walking_and_miss_by_one_second_is_not_sufficient():
    incoming = [(100, 104, 7), (108, 112, 9)]
    outgoing = [(109, 116, 27), (117, 124, 39)]
    assert cutoff_for(incoming, outgoing, 300) == (108, 9, 39)
    assert cutoff_for(incoming, outgoing, 301) == (100, 7, 39)
    with pytest.raises(ValueError):
        cutoff_for(incoming, outgoing, 0)


def test_all_four_directed_transfer_edges_and_ten_approaches_are_audited():
    items = rows(REPORTS / "walking_evidence.jsonl")
    assert len(items) == 10
    assert (
        len({(q["fromNode"], q["toNode"], q["fromDirection"], q["toDirection"]) for q in items}) == 10
    )
    assert Counter(q["plannerGapSeconds"] for q in items) == {158: 1, 68: 1, 300: 8}
    assert Counter(q["estimateSeconds"] for q in items) == {None: 6, 180: 2, 210: 2}
    assert all(
        q["seconds"] is None
        and not q["walkMeasured"]
        and not q["sameMonthWalk"]
        and q["requiresExit"] == (q["station"] == "荣昌东街")
        for q in items
    )
    assert all(len(q["probes"]) == 6 and len(q["controlKeys"]) == 12 for q in items)
    assert len(rows(REPORTS / "walking_receipts.jsonl")) == 132
    if (WORK / "walk-requests-full.jsonl").is_file() and (ASSETS / "network_timetable.json").is_file():
        assert inspect_transfers(WORK, network_view(ASSETS))[0] == items


def test_full_last_connection_sensitivity_has_all_settings_and_days():
    result = rows(REPORTS / "walking_sensitivity.jsonl")
    assert len(result) == 10 * 4 * 7 * 2
    for key in {(q["from"], q["to"], q["day"], q["avoidDisputed"]) for q in result}:
        series = sorted(
            (r["assumptionMinutes"], r["cutoff"])
            for r in result
            if key == (r["from"], r["to"], r["day"], r["avoidDisputed"])
        )
        assert [p[0] for p in series] == [1, 2, 3, 5, 8, 10, 15]
        assert all(t[1] >= u[1] for t, u in zip(series, series[1:]))
    assert all(r["reached"] and not r["reachedAfter"] and r["seconds"] is None for r in result)
