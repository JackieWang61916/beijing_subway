from collections import Counter
import json
from pathlib import Path

import pytest

from tools.data_pipeline.p0_refresh import rows

OUT = Path("data/sources/boundaries_2027-01-02")


def test_no_calendar_or_endpoint_guessing():
    from tools.data_pipeline.boundary_audit import classify

    assert classify(308, 308, 319) == "published_only"
    assert classify(308, 311, 308) == "poster_conflict"
    assert classify(1407, 1410, 1407) == "poster_conflict"
    assert classify(None, 325, 330) == "summary_only"
    with pytest.raises(ValueError):
        classify(310, 308, 319)
    with pytest.raises(ValueError):
        classify(308, 308, 308)


def test_public_boundary_set_is_complete():
    from tools.data_pipeline.boundary_audit import verify

    result = verify()
    assert result["boundaryChecks"] == 142 and result["changedMinutes"] == 0
    assert not result["productionPromotionAllowed"] and not result["sameServiceMonthProven"]
    data = rows(OUT / "boundaries.jsonl")
    assert Counter(q["decision"] for q in data) == {
        "published_only": 65,
        "poster_conflict": 37,
        "summary_only": 40,
    }
    assert len(set((q["node"], q["direction"], q["day"]) for q in data)) == 142
    assert len({(q["node"], q["direction"]) for q in data}) == 45
    assert [r["officialLast"] for r in data if r["lineId"] == "DAE"] == [1380, 1380, 1380, 1410]
    assert all(q["postedLast"] == 1407 for q in data if q["lineId"] == "DAE" and q["day"] == 7)
    assert all(
        q["officialFirst"] == q["postedFirst"] and q["candidateFirst"] > q["postedFirst"]
        for q in data
        if q["lineId"] == "L1-BT"
    )
    assert all(q["retimed"] is False for q in data)


def test_hold_is_specific_and_missing_panels_are_not_filled_from_other_lines():
    data = rows(OUT / "withheld.jsonl")
    assert Counter(r["lineId"] for r in data) == {"L1-BT": 4, "L8": 18, "L22": 2}
    assert all(not r["released"] and r["eventIds"] for r in data)
    assert all(r["leftPrinted"] == r["rightPrinted"] for r in data if r["lineId"] == "L8")
    assert all(r["missingTerminal"] == "苹果园" for r in data if r["lineId"] == "L1-BT")
    scopes = rows(OUT / "missing_panels.jsonl")
    assert Counter(q["lineId"] for q in scopes) == {"XJ": 20, "YZ-T1": 26}
    assert sum(q["boardingCount"] for q in scopes) == 5109
    assert all(q["poster"] is None and q["summaryAvailable"] == (q["lineId"] == "XJ") for q in scopes)
    assert all(q["officialFirst"] is None for q in scopes if q["station"] == "荣昌东街")
    holidays = rows(OUT / "holiday_panels.jsonl")
    assert len(holidays) == 38 and len({q["station"] for q in holidays}) == 20
    assert all(q["dateGroup"] == "节日" and q["routingEligible"] is False for q in holidays)


def test_calendar_and_queue_guards():
    data = rows(OUT.parent / "network_timetable_review_queue.jsonl")
    mapped = [r["boundaryReview"] for r in data if "boundaryReview" in r]
    assert sum(len(q["ids"]) for q in mapped) == 142 + 24 + 46
    assert len({v for q in mapped for v in q["ids"]}) == 212
    release = json.loads((OUT / "checks.json").read_bytes())
    assert release["cutoffChecks"] == 9271680 and release["mismatches"] == 0
    assert release["modeCount"] == 6 and release["dateGroups"] == [1, 5, 6, 7]
