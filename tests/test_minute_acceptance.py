"""Public coverage must remain separable from verified operating times."""

from collections import Counter
from pathlib import Path
import json

import pytest

from tools.data_pipeline.minute_acceptance import public_gate
from tools.data_pipeline.minute_coverage import scope_key, compare_boardings
from tools.data_pipeline.minute_review import PIN, REPORTS
from tools.data_pipeline.p0_refresh import rows


def test_only_documented_panel_aliases_are_accepted():
    assert scope_key("L18", "霍营东", "西行", "工作日")[-1] == "工作日、双休日"
    assert scope_key("DAE", "大兴机场", "进城", "周日")[-1] == "双休日及周日加开"
    assert scope_key("DAE", "大兴新城", "出城", "周日")[-1] == "周六"
    assert scope_key("CAE", "3号航站楼", "出城", "星期五")[2] == "进城"
    assert scope_key("CAE", "2号航站楼", "出城", "星期五")[2] == "出城"
    assert scope_key("L13", "西直门", "东行", "双休日") == ("L13", "西直门", "东行", "双休日")


def test_no_duplicate_minute_is_silently_consumed_twice():
    # Never choose one of two simultaneous runs when the printed multiplicity differs.
    miss, extra = compare_boardings({4: 322, 9: 327}, [321, 327, 327])
    assert miss == [(4, 322)] and extra == [321, 327]
    with pytest.raises(ValueError):
        compare_boardings({4: 322, 9: 322}, [322])
    assert compare_boardings({4: 322, 9: 322}, [322, 322]) == ([], [])


def test_gate_preserves_incomplete_civil_and_operator_evidence():
    public_gate(REPORTS)
    summary = json.loads((REPORTS / "acceptance.json").read_bytes())
    assert summary["minuteReferenceSha256"] == PIN
    assert summary["candidateChecksPass"] and not summary["finalMinuteAccepted"]
    assert not summary["productionPromotionAllowed"] and not summary["sameServiceMonthProven"]
    assert summary["scopes"] == 2114 and summary["boardingEvents"] == 385915
    assert summary["disputedBoundaryBoardings"] == 6
    assert summary["unknownWalkSeconds"] == 4 and summary["pendingServiceChains"] == 24
    assert summary["physicalTripIdentity"] == "not_proven"
    assert summary["imageFreshness"] == {"downloaded": 250, "notModified": 1802, "changed": 0}
    assert summary["matches"] == 4026 and summary["boundaryDifferences"] == 142
    assert summary["noPublishedBoundaries"] == 104
    scopes = rows(REPORTS / "boarding_coverage.jsonl")
    assert len({(r["node"], r["dateGroup"], r["direction"]) for r in scopes}) == len(scopes)
    assert {r["lineId"] for r in scopes if not r["sourceKeys"]} == {"XJ", "YZ-T1"}
    assert Counter(r["lineId"] for r in scopes if not r["sourceKeys"]) == {"XJ": 20, "YZ-T1": 26}
    assert len({r["node"] for r in scopes}) == 561
    assert all(r["boardingCount"] and r["candidateSha256"] for r in scopes)
    assert len(rows(REPORTS / "network_revalidation.jsonl")) == 2686
    assert len(rows(REPORTS / "by_line.jsonl")) == 29
    assert sum(x["boardingEvents"] for x in rows(REPORTS / "by_line.jsonl")) == 385915
    assert all(r["routingEligible"] is False for r in rows(REPORTS / "by_line.jsonl"))


def test_station_checks_do_not_confuse_other_disputes_with_the_33_reviewed():
    details = rows(REPORTS / "unmatched_boardings.jsonl")
    assert {r["firstEventId"] for r in details if r["category"] == "summary_conflict"} == {
        131323,
        131528,
        131536,
        131186,
        131314,
        131322,
    }
    assert [r["firstEventId"] for r in details if r["category"] == "weekend_terminal_conflict"] == [
        383976
    ]
    assert all(not r["retimed"] and r["sourceKeys"] and not r["physicalTripConfirmed"] for r in details)
    assert not any(r["station"] in ("湾子", "双合", "郭公庄", "丰台站", "团结湖") for r in details)
    assert len({r["node"] for r in details if r["lineId"] == "L15"}) == 2
    assert not {r["firstEventId"] for r in details}.intersection(
        x["firstEventId"]
        for x in rows(REPORTS / "decisions.jsonl")
        if x["disposition"] == "use_departure"
    )


def test_december_followup_does_not_relabel_holiday_or_charts_as_regular_service():
    evidence = rows(REPORTS / "december_followup.jsonl")
    assert {r["key"] for r in evidence} >= {
        "official/getTimeinfos.json",
        "detail/150998293.json",
        "gh/bst-tree.json",
        "gh/mn-tree.json",
        "moa/bounds-24.html",
        "extra/nye.html",
        "gh/metadata.json5",
        "gh/line4.json5",
    }
    assert all(r["licenseStatus"] and r["collectedAt"].startswith("2026-12-31") for r in evidence)
    assert len([r for r in evidence if r.get("kind") == "line_schedule"]) == 29
    calendar = rows(REPORTS / "service_exceptions.jsonl")
    assert {r["lineId"] for r in calendar} == {"L1-BT", "L4-DX", "L6", "L12"}
    assert all(
        r["serviceDate"] == "2026-12-31" and r["applied"] is False and r["annual"] is False
        for r in calendar
    )
    assert all(
        r["sourceKey"] == "extra/nye.html" and r["reason"] == "no_full_station_schedule"
        for r in calendar
    )


def test_release_warnings_are_bound_to_every_unmatched_passenger_position():
    if not Path("apps/mobile/assets/network_minute_reference.json").is_file():
        pytest.skip("requires local candidate data")
    from tools.data_pipeline.minute_review import network_view

    data = network_view(Path("apps/mobile/assets"))
    covered = {(r["node"], e) for r in data["boardingGaps"] for e in r["firstEventIds"]}
    covered.update((r["node"], r["firstEventId"]) for r in data["boardingDisputes"])
    pending = {(r["node"], r["firstEventId"]) for r in rows(REPORTS / "unmatched_boardings.jsonl")}
    assert len(pending) == 251 and pending <= covered
    assert len(covered - pending) == 3
    assert (("L4-DX:code:467", 243119)) not in covered


def test_virtual_links_are_matched_only_in_the_documented_direction():
    from tools.data_pipeline.minute_acceptance import virtual_links

    docs = [
        {
            "from_station": "甲(7号线)",
            "to_station": "乙",
            "times": [{"from": "7号线", "to": "19号线", "minutes": 8.5}],
        }
    ]
    graph = {
        "nodes": [
            {"id": "L7:A", "name": "甲", "lineId": "L7"},
            {"id": "L19:B", "name": "乙", "lineId": "L19"},
        ],
        "lines": [{"id": "L7", "name": "7号线"}, {"id": "L19", "name": "19号线"}],
    }
    v = dict(
        fromNode="L7:A",
        toNode="L19:B",
        kind="virtual",
        seconds=510,
        topologyStatus="candidate",
        directionStatus="candidate",
        basis="github_candidate",
    )
    assert virtual_links([v], graph, docs)[0]["estimatedSeconds"] == 510
    for edit in (
        dict(fromNode="L19:B", toNode="L7:A"),
        dict(seconds=0),
        dict(seconds=511),
        dict(topologyStatus="official_confirmed"),
        dict(kind="in_station"),
    ):
        with pytest.raises(ValueError):
            virtual_links([{**v, **edit}], graph, docs)
