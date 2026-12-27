import json
from pathlib import Path

import pytest

from tools.data_pipeline.p0_refresh import refresh, ARCHIVE
from tools.data_pipeline.official_crosscheck import compare_boundaries


@pytest.fixture(scope="module")
def updated():
    if not (ARCHIVE / "getTimeinfos").exists():
        pytest.skip("Private P0 archive is required for the full reconstruction")
    return refresh(ARCHIVE)


def test_official_opening_and_timetables_are_reconciled(updated):
    graph, table, schematic = updated
    assert len(graph["lines"]) == len(schematic["lines"]) == 29
    assert graph["reachability"]["mutuallyReachableBoardingNodes"] == 561
    assert graph["unmatchedPlannerObservations"] == []
    assert all(item["plannerDeltaSec"] for item in graph["operatorPlannedEdges"])
    stations = {s["id"]: s for s in graph["nodes"]}
    assert stations["L6:code:665"]["name"] == "运河商务区"
    assert "通州北关" in stations["L6:code:665"]["aliases"]
    assert stations["L14:track:红庙"]["canBoardInCandidate"]
    assert not stations["L14:code:1447"]["canBoardInCandidate"]
    official = json.loads((ARCHIVE / "getTimeinfos").read_bytes())["data"]
    checks = list(compare_boundaries(graph, table, official))
    assert all(row["status"] == "match" for row in checks if row["lineId"] in ("L14", "L22"))
    assert sum(len(p["runs"]) for p in table["patterns"] if p["lineId"] == "L22") == 605
    assert {r["firstMinute"] for r in table["withheldDetails"] if r["lineId"] == "L22"} == {976, 1165}
    assert table["productionPromotionAllowed"] is table["routingEligible"] is False


def test_transfer_directions_require_planner_proof_and_never_use_elapsed_gap_as_walk(updated):
    graph, table, _ = updated
    edges = {(e["from"], e["to"]): e for e in graph["transferEdges"] if e["availableForTopologyQuery"]}
    walks = {(w["fromNode"], w["toNode"]): w for w in table["walks"]}
    assert edges.keys() == walks.keys()
    guomao = ("L1-BT:code:122", "L10:code:1039")
    assert guomao in edges and guomao[::-1] in edges
    assert walks[guomao]["topologyStatus"] == "official_confirmed"
    assert {v["toDirection"]: v["seconds"] for v in walks[guomao]["directionEstimates"]} == {
        "外环": 270,
        "内环": 240,
    }
    assert walks[guomao[::-1]]["basis"] == "github_spec_reverse"
    assert walks["FS:code:9543", "YF:code:9237"]["seconds"] is None
    assert walks["YZ-T1:code:7929", "YZ:code:9637"]["seconds"] is None
    assert walks["L6:code:671", "L22:code:2241"]["entryWindows"][0]["endMinute"] == 1390
    assert walks["L22:code:2241", "L6:code:671"]["entryWindows"][0]["endMinute"] == 1410
    assert walks["L19:code:1925", "L2:code:218"]["entryWindows"][0]["endMinute"] == 1373
    assert {w["kind"] for w in walks.values() if w["topologyStatus"] != "official_confirmed"} == {
        "virtual"
    }
    assert walks["L5:code:545", "CAE:code:9819"]["seconds"] == 150
    for pair in (("L1-BT:code:9716", "L7:code:779"), ("S1:code:9135", "L6:code:611")):
        assert all(walks[p]["topologyStatus"] == "official_confirmed" for p in (pair, pair[::-1]))


def test_official_boundary_notes_are_independent_of_minute_chains(updated):
    _, table, _ = updated
    refs = table.get("boundaryReferences", [])

    def find(node, direction, day):
        return next(
            r for r in refs if r["node"] == node and r["direction"] == direction and day in r["weekdays"]
        )

    assert refs, "Station details require published bounds separate from inferred services"
    east = find("L22:code:2225", "东行", 1)
    assert east["fullTo"] == "平谷" and east["fullLast"] == 1320
    assert list(map(tuple, east["short"])) == [("潞源东", 1380)]
    assert find("L1-BT:code:114", "西行", 1)["first"] == 308
    sunday = find("DAE:code:8827", "进城", 7)
    assert sunday["fullLast"] == 1410 and sunday["sourceKey"] == "moa/bounds-26"
    assert not any(r["node"] == "XJ:code:8931" and r["direction"] == "进城" for r in refs)


def test_weekend_yancundong_dispute_is_local_to_one_boarding(updated):
    _, table, _ = updated
    (conflict,) = [r for r in table.get("boardingDisputes", []) if r["node"] == "YF:code:9237"]
    assert conflict["firstEventId"] == 383976
    assert conflict["publishedLast"] == 1350
    assert conflict["chartLast"] == 1339
    assert conflict["sourceKeys"] == ["moa/bounds-24", "images/m24-31.jpg", "images/m24-29.jpg"]
    assert "22:19" in conflict["message"] and "22:30" in conflict["message"]


def test_recommended_entry_lead_is_scoped_to_operator_and_separate_from_walks(updated):
    _, table, _ = updated
    notices = table.get("entryAdvice", [])
    assert {r["lineId"]: r["leadMinutes"] for r in notices} == {"YF": 10, "L19": 10, "L22": 10}
    assert {r["sourceKey"] for r in notices} == {"moa/bounds-24", "moa/bounds-16", "bjmoa"}
    assert all(r["enforced"] is False for r in notices)


def test_only_marked_guogongzhuang_weekday_trains_continue(updated):
    from tools.data_pipeline.network_timetable_audit import audit_documents

    graph, table, _ = updated
    services = table.get("throughServices", [])
    assert len(services) == 15
    assert len({s["nextEventId"] for s in services}) == 15
    assert {(s["firstEventId"], s["nextEventId"], s["seamMinute"]) for s in services} >= {
        (28882, 372485, 474),
        (369906, 27301, 1054),
        (369931, 27337, 1145),
    }
    assert all(
        s["status"] == "poster_matched_candidate" and len(s["sourceKeys"]) == 23 for s in services
    )
    held = table.get("withheldThroughServices", [])
    assert {s["firstEventId"] for s in held} == {369912, 369918, 369922}
    assert {s["conflicts"][0]["chartMinute"] for s in held} == {1068, 1071, 1108}
    assert audit_documents(graph, table)["eventIntegrity"]["throughLinksChecked"] == 15
    assert audit_documents(graph, table)["eventIntegrity"]["throughLinksWithheld"] == 3
    for replacement in (dict(nextEventId=372488), dict(seamMinute=475), dict(fromNode="L9:code:945")):
        bad = {**table, "throughServices": [{**services[0], **replacement}, *services[1:]]}
        assert any(
            e["reason"] == "invalid_through_service"
            for e in audit_documents(graph, bad)["structuralErrors"]
        )
    assert any(
        e["reason"] == "invalid_through_service"
        for e in audit_documents(graph, {**table, "throughServices": services[:-1]})["structuralErrors"]
    )
