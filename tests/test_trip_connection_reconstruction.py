import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from tools.data_pipeline import trip_connection_reconstruction as v9
from tools.data_pipeline.service_day import Departure
from tools.data_pipeline.trip_chains import Chain


ROOT = Path(__file__).resolve().parents[1]


def test_database_rejects_event_reuse_and_has_no_production_trip_id():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(v9.SCHEMA)
        events = (Departure(11, "CP", "甲", "进城", "工作日", 478, ("全程",)),
                  Departure(22, "CP", "乙", "进城", "工作日", 480, ("全程",)))
        v9.write_chain(db, Chain(events, 1, (False,), frozenset()), {})
        assert db.execute(
            "SELECT origin_event_id, destination_event_id, departure_delta_sec, planner_delta_sec, "
            "routing_eligible FROM connections"
        ).fetchall() == [(11, 22, 120, None, 0)]
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE connections SET routing_eligible = 1")
        with pytest.raises(sqlite3.IntegrityError):
            v9.write_chain(db, Chain(events, 2, (False,), frozenset()), {})
        assert not any(row[1] == "trip_id" for row in db.execute("PRAGMA table_info(chains)"))


def test_no_link_can_borrow_a_planner_duration_as_arrival_or_weight():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(v9.SCHEMA)
        events = (Departure(11, "CP", "甲", "进城", "工作日", 478, ("全程",)),
                  Departure(22, "CP", "乙", "进城", "工作日", 480, ("全程",)))
        observation = {"plannerRunSeconds": 180, "observationId": "not-a-trip"}
        v9.write_chain(db, Chain(events, 1, (False,), frozenset()), {
            ("CP", "进城", "甲", "乙"): observation,
        })
        assert db.execute(
            "SELECT departure_delta_sec, planner_delta_sec, residual_sec, arrival_minute "
            "FROM connections"
        ).fetchall() == [(120, 180, -60, None)]


def test_does_not_write_to_existing_or_protected_directories(tmp_path):
    existing = tmp_path / "data/staging/fastest_route/protected"
    existing.mkdir(parents=True)
    (existing / "evidence").write_text("retained", encoding="utf-8")
    with pytest.raises(FileExistsError):
        v9.build_reconstruction(tmp_path, existing)
    assert (existing / "evidence").read_text(encoding="utf-8") == "retained"
    with pytest.raises(ValueError):
        v9.build_reconstruction(tmp_path, tmp_path / "data/baselines/new")


def test_invalid_input_hash_prevents_report_generation(tmp_path):
    contract = tmp_path / v9.CONTRACT
    contract.parent.mkdir(parents=True)
    contract.write_bytes((ROOT / v9.CONTRACT).read_bytes())
    snapshot = tmp_path / v9.BASELINE / "baseline-manifest.json"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("{}", encoding="utf-8")
    output = tmp_path / v9.DEFAULT_OUTPUT
    with pytest.raises(ValueError, match="SHA-256"):
        v9.build_reconstruction(tmp_path, output)
    assert not output.exists()


@pytest.fixture(scope="module")
def actual_report():
    if not (ROOT / v9.V6_INDEX).is_file():
        pytest.skip("The frozen V6 research index is required for the Beijing replay")
    import tempfile

    with tempfile.TemporaryDirectory(dir=ROOT / "data/staging/fastest_route") as parent:
        output = Path(parent) / "report"
        summary = v9.build_reconstruction(ROOT, output)
        assert summary == json.loads((output / "quality_summary.json").read_bytes())
        yield output, summary


def test_real_case_preserves_cross_station_identity_without_merging_transfers(actual_report):
    output, summary = actual_report
    assert summary["productionPromotionAllowed"] is False
    assert summary["physicalTripIdentity"] == "not_proven"
    assert summary["duplicateDestinationAssignments"] == 0
    assert summary["duplicateOriginAssignments"] == 0
    assert summary["indexEventCount"] == 395415
    case = json.loads((output / "shahe_jiulongshan.json").read_bytes())
    assert case["routingEligible"] is False
    assert case["productionPromotionAllowed"] is False
    assert {tuple(leg["lineId"] for leg in route["legs"]) for route in case["routes"]} == {
        ("CP", "L10", "L7"), ("CP", "L15", "L14"), ("CP", "L8", "L6", "L14"),
    }
    for route in case["routes"]:
        assert route["totalDurationSec"] is None
        assert len(route["transferBoundaries"]) + 1 == len(route["legs"])
        assert all(boundary["routingEligible"] is False for boundary in route["transferBoundaries"])
        for leg in route["legs"]:
            assert leg["dateGroups"]["工作日"]["continuousChainCount"] > 0
            assert leg["dateGroups"]["双休日"]["continuousChainCount"] > 0
    assert all(check["matched"] for check in case["operatorBoundaryChecks"])
    assert len(case["operatorBoundaryChecks"]) >= 16
    assert len(case["regressions"]) == 5
    with closing(sqlite3.connect((output / "trip_connection_candidates.sqlite").as_uri() + "?mode=ro",
                                 uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute(
            "SELECT origin_event_id, destination_event_id FROM connections "
            "WHERE origin_event_id IN (11172, 11174, 6804, 6806, 331775, 331776) ORDER BY 1"
        ).fetchall() == [
            (6804, 10370), (6806, 10372), (11172, 6804), (11174, 6806),
            (331775, 335540), (331776, 335541),
        ]
        assert db.execute("SELECT count(*) FROM connections WHERE origin_event_id=10587").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM connections WHERE routing_eligible OR arrival_minute IS NOT NULL").fetchone()[0] == 0
        assert db.execute(
            "SELECT count(*) FROM connections a JOIN connections b ON a.destination_event_id=b.origin_event_id "
            "WHERE a.chain_key != b.chain_key OR a.position + 1 != b.position"
        ).fetchone()[0] == 0


def test_midnight_diagnostics_cover_the_frozen_index(actual_report):
    output, _ = actual_report
    audit = json.loads((output / "service_day_audit.json").read_bytes())
    assert audit["summary"]["clockCorrections"] == 35
    assert audit["summary"]["inheritedClockCorrections"] == 2
    assert audit["summary"]["excludedAfterReplay"] == 4
    assert audit["summary"]["missingInV6"] == 4
    changes = {item["eventId"]: item for item in audit["changes"]}
    assert changes[331775]["v6Minute"] == 8
    assert changes[331775]["serviceMinute"] == 1448
    assert changes[331775]["dateGroup"] == "双休日"


def test_v8_collision_replay_and_source_cross_checks_are_auditable(actual_report):
    output, _ = actual_report
    case = json.loads((output / "shahe_jiulongshan.json").read_bytes())
    examples = {ex["eventIds"][0]: ex for ex in case["regressions"]}
    assert examples[11172]["v8ResidualSec"] == 240
    assert examples[11172]["v9ResidualSec"] == -60
    assert examples[11174]["v9ResidualSec"] == 0
    assert examples[331775]["v8ResidualSec"] == 86394
    assert examples[331775]["v9ResidualSec"] == -6
    assert examples[11373]["dayOffsets"] == [0, 1, 1]
    assert examples[11373]["chainEndsAt"] == "朱辛庄"
    assert {ex["virtualReference"]["virtualRun"] for ex in examples.values()} == {
        "CP0049", "CP0051", "CP0270", "075154", "075155",
    }
    assert all(ex["virtualReference"]["matched"] for ex in examples.values())
    assert all(not ex["virtualReference"]["isPhysicalTripEvidence"] for ex in examples.values())
    assert (output / "README.md").is_file()


def test_entire_jiulongshan_approach_replays_the_operator_charts(actual_report):
    output, summary = actual_report
    case = json.loads((output / "shahe_jiulongshan.json").read_bytes())
    checks = case["operatorTimetableChecks"]
    assert checks["stations"][0] == "望京" and checks["stations"][-1] == "九龙山"
    assert checks["isPhysicalTripEvidence"] is False
    assert summary["operatorTimetableRowsChecked"] == 3700
    assert summary["operatorTimetableTablesMatched"] == summary["operatorTimetableTablesChecked"] == 20
    for day, count in (("工作日", 214), ("双休日", 156)):
        report = checks["dateGroups"][day]
        assert len(report["stations"]) == 10
        assert report["orderedRunCount"] == count
        assert report["orderedRunsMatched"] is True
        assert all(r["matched"] and r["eventCount"] == count for r in report["stations"])
        assert sum(report["terminusCounts"].values()) == count
    assert checks["dateGroups"]["工作日"]["terminusCounts"] == {
        "张郭庄": 158, "丽泽商务区": 35, "大瓦窑": 21,
    }


def test_station_clock_match_cannot_hide_exchanged_cross_station_links():
    from tools.data_pipeline.connection_case import check_station_tables, sequence_hash

    def make_run(event_id, origin, destination):
        return Chain((
            Departure(event_id, "X", "甲", "东", "工作日", origin, ("全程",)),
            Departure(event_id + 1, "X", "乙", "东", "工作日", destination, ("全程",)),
            Departure(event_id + 2, "X", "丙", "东", "工作日", 509 + event_id, ("全程",)),
        ), event_id, (False, False), frozenset())

    reference = {
        "lineId": "X", "direction": "东", "stations": ["甲", "乙"],
        "dateGroups": {"工作日": {
            "orderedRunCount": 2, "terminusCounts": {"丙": 2},
            "orderedRunsSha256": sequence_hash([[[500, 506], "丙"], [[502, 508], "丙"]]),
            "tables": [
                {"station": station, "eventCount": 2, "pageUrl": "test",
                 "sequenceSha256": sequence_hash([[v, "丙"] for v in minutes])}
                for station, minutes in (("甲", [500, 502]), ("乙", [506, 508]))
            ],
        }},
    }
    groups = {("X", "东", "工作日"): [make_run(1, 500, 508), make_run(4, 502, 506)]}
    check = check_station_tables(reference, groups)["dateGroups"]["工作日"]
    assert all(row["matched"] for row in check["stations"])
    assert check["orderedRunsMatched"] is False
    groups["X", "东", "工作日"] = [make_run(1, 500, 506), make_run(4, 502, 508)]
    assert check_station_tables(reference, groups)["dateGroups"]["工作日"]["orderedRunsMatched"]


def test_last_full_train_requires_its_exact_terminus_even_with_two_short_patterns():
    from tools.data_pipeline.connection_case import _station_checks

    def chain(i, minute, terminal):
        return Chain((
            Departure(i, "X", "甲", "东", "工作日", minute, ("全程",)),
            Departure(i + 1, "X", terminal, "东", "工作日", minute + 4, ("全程",)),
        ), i, (False,), frozenset())

    reference = [{
        "lineId": "X", "direction": "东", "station": "甲", "firstDeparture": "23:10",
        "lastFull": "23:10", "lastFullTo": "丁", "lastShort": "00:05", "lastShortTo": "丙",
        "url": "test",
    }]
    groups = {("X", "东", "工作日"): [chain(1, 1390, "丁"), chain(3, 1410, "乙"), chain(5, 1445, "丙")]}
    assert all(c["matched"] for c in _station_checks(reference, groups, ["工作日"]))


def test_both_jiulongshan_line_instances_have_operator_controls(actual_report):
    output, summary = actual_report
    case = json.loads((output / "shahe_jiulongshan.json").read_bytes())
    assert summary["operatorBoundaryMatches"] == summary["operatorBoundaryChecks"] == 28
    assert {c["lineId"] for c in case["operatorBoundaryChecks"] if c["station"] == "九龙山"} == {"L7"}
    assert case["operatorTimetableChecks"]["lineId"] == "L14"


def test_order_across_route_labels_distinguishes_express_passing_from_the_case(actual_report):
    output, _ = actual_report
    case = json.loads((output / "shahe_jiulongshan.json").read_bytes())
    order = case["sectionOrderAudit"]
    assert order["caseSectionCount"] == 65 and order["caseGroupsChecked"] == 130
    assert order["caseGroupsWithoutLinks"] == []
    assert order["caseOrderReversals"] == 0
    assert len(order["orderReversals"]) == 9
    for pair in order["orderReversals"]:
        assert pair["lineId"] == "L6" and pair["inCase"] is False
        assert pair["toStation"] in ("常营", "通运门")
        assert pair["overtakingPassesDestination"] is True
        assert pair["earlierOriginId"] != pair["laterOriginId"]
    first = case["firstSectionComparison"]
    assert first["工作日"]["v9LinksWithAdjacentAlternative"] == 12
    assert first["双休日"]["v9LinksWithAdjacentAlternative"] == 0
    assert {b["station"] for r in case["routes"] for b in r["transferBoundaries"]
            if not b["hasForwardTopologyEdge"]} == {"朱辛庄", "南锣鼓巷"}
