"""Regression checks for the evidence and classification used by V8."""

import hashlib
import json
import sqlite3
from contextlib import closing
from urllib.parse import urlencode

import pytest

from tools.data_pipeline import trip_connection_audit as audit
from tools.data_pipeline.operator_route_observations import PLANNER_ENDPOINT


def _event(event_id, minute, *labels):
    return {"eventId": event_id, "departureMinute": minute, "routeNames": list(labels)}


def test_unmatched_origins_have_mutually_exclusive_reasons():
    origins = [_event(1, 360), _event(2, 361, "短线"), _event(3, 362, "全程车")]
    result = audit.analyze_departure_pair(origins, [_event(4, 363, "全程车")], 61)
    assert result["originEventsWithoutRouteAssignment"] == 1
    assert result["originEventsWithoutCompatibleDestinationRoute"] == 1
    assert result["originEventsWithoutLaterSameRouteDeparture"] == 1
    assert result["alignedEventCount"] == 0


def test_many_origins_reusing_one_event_are_visible_even_outside_sample_limit():
    origins = [_event(index, 360 + index, "全程车", "始发") for index in range(14)]
    result = audit.analyze_departure_pair(origins, [_event(100, 375, "全程车")], 120)
    assert result["alignedEventCount"] == 14
    assert len(result["samples"]) == 12
    assert result["samples"][0]["destinationEventId"] == 100
    assert result["reusedDestinationEventCount"] == 1
    assert result["originsSharingDestinationEvent"] == 14
    assert result["alignmentGapSeconds"]["min"] == 0
    assert result["physicalTripIdentity"] == "not_proven"


def test_daily_axis_is_not_wrapped_or_rounded_down():
    result = audit.analyze_departure_pair(
        [_event(1, 1439, "全程车")],
        [_event(2, 1, "全程车"), _event(3, 1440, "全程车"), _event(4, 1441, "全程车")],
        61,
    )
    assert result["samples"][0]["destinationEventId"] == 4
    assert result["alignmentGapSeconds"]["max"] == 59


def test_samples_expose_collision_and_largest_gap_after_the_first_twelve():
    origins = [_event(i, 360 + i, "全程车") for i in range(14)]
    destinations = [_event(100 + i, 361 + i, "全程车") for i in range(12)]
    destinations.append(_event(200, 400, "全程车"))
    report = audit.analyze_departure_pair(origins, destinations, 60)
    assert len(report["samples"]) == 12
    collision = [s for s in report["samples"] if s["destinationEventId"] == 200]
    assert [row["originEventId"] for row in collision] == [12, 13]
    assert all(row["destinationUseCount"] == 2 for row in collision)
    assert max(row["scheduleAlignmentGapSeconds"] for row in collision) == 1620


def test_midnight_wall_clock_aliases_are_flagged_without_changing_the_index():
    result = audit.analyze_departure_pair(
        [_event(1, 8, "回库车")], [_event(2, 1450, "回库车")], 126,
    )
    assert result["midnightClockToExtendedHourCount"] == 1
    assert result["alignmentGapSeconds"]["max"] == 86394


def test_direction_uses_the_station_pair_not_the_query_filename():
    line = {
        "name": "昌平线",
        "stations": [{"name": name} for name in ("沙河高教园", "沙河", "巩华城")],
        "train_routes": {"进城": {}, "出城": {"reversed": True}},
    }
    assert audit.timetable_directions(line, ["沙河", "巩华城"]) == ["进城"]
    assert audit.timetable_directions(line, ["沙河", "沙河高教园"]) == ["出城"]
    assert audit.timetable_directions(line, ["沙河高教园", "巩华城"]) == []
    line["loop"] = True
    assert audit.timetable_directions(line, ["巩华城", "沙河高教园"]) == ["进城"]


def test_airport_split_uses_whole_path_to_disambiguate_the_terminal_pair():
    line = {
        "stations": [{"name": name} for name in ("T3", "T2", "三元桥", "东直门")],
        "train_routes": {
            "进城": {},
            "出城": {"reversed": True, "end_circle": True, "end_circle_start": "三元桥"},
        },
    }
    assert audit.timetable_directions(line, ["东直门", "三元桥", "T3", "T2"]) == ["出城"]
    assert audit.timetable_directions(line, ["T2", "三元桥", "东直门"]) == ["进城"]
    assert set(audit.timetable_directions(line, ["T3", "T2"])) == {"进城", "出城"}


def test_records_without_passenger_stops_are_not_counted_as_matches(staged_inputs):
    root, _ = staged_inputs
    observation = {
        "id": "line-01-0-forward", "expectedLineCode": "01",
        "stops": [{"stationName": "甲", "stopping": False}, {"stationName": "乙", "stopping": True}],
        "edges": [{"fromStation": "甲", "toStation": "乙", "plannerDeltaSec": 120}],
    }
    with closing(sqlite3.connect(root / audit.BASELINE / "data/normalized/beijing_rail_dataset.sqlite")) as db, \
         closing(sqlite3.connect(root / audit.V6_INDEX)) as index:
        records, stats = audit._audit_observations(db, index, [observation])
        summary = {
            "operatorObservationCount": 1, "operatorAdjacentRunObservationCount": 1,
            "departureIndexEventCount": 2, **stats,
        }
        assert records[0]["status"] == "non_stopping_endpoint"
        assert stats["matchedSchedulePairRecords"] == 0
        assert stats["eventCounts"]["originEventCount"] == 0
        assert "物理列车" in audit._report_text(summary, records)


def _write(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def staged_inputs(tmp_path):
    base = tmp_path / audit.BASELINE
    archive = base / "data/raw/bjsubway_route_observations/full"
    archive.mkdir(parents=True)
    db_path = base / "data/normalized/beijing_rail_dataset.sqlite"
    db_path.parent.mkdir()
    timetable = {
        "name": "测试线", "stations": [{"name": "乙(测试线)"}, {"name": "甲"}],
        "train_routes": {"西行": {}, "东行": {"reversed": True}},
        "date_groups": {"全日": {}},
    }
    with closing(sqlite3.connect(db_path)) as db:
        db.executescript("""
            CREATE TABLE lines (line_id, name, operator_map_code);
            INSERT INTO lines VALUES ('L', '测试线', '01');
            CREATE TABLE service_candidates (line_id, payload_json);
            CREATE TABLE dataset_metadata (key, value_json);
            INSERT INTO dataset_metadata VALUES ('roster','{"lines":[]}');
            CREATE TABLE line_stations (line_id, station_name);
            INSERT INTO line_stations VALUES ('L','甲'), ('L','乙');
        """)
        db.execute("INSERT INTO service_candidates VALUES ('L', ?)", (json.dumps(timetable),))
        db.commit()
    case = "line-01-0-forward"
    response = archive / (case + ".json")
    response_hash = _write(response, {"result": "success", "fangan": [{"p": [[
        ["01", "甲", "0", "0", "true"], ["01", "乙", "120", "1", "true"],
    ]]}]})
    manifest = archive / "source.json"
    _write(manifest, {"queries": [{
        "id": case, "rawFile": response.name, "sha256": response_hash,
        "expectedLineCode": "01", "expectedStops": ["甲", "乙"],
        "url": PLANNER_ENDPOINT + "?" + urlencode({"start": "甲", "end": "乙", "time": ""}),
    }]})
    hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (manifest, db_path, response)}
    baseline_sha = _write(base / "baseline-manifest.json", {
        "baselineVersion": audit.BASELINE_VERSION,
        "artifacts": [{"path": path.relative_to(base).as_posix(), "sha256": digest}
                      for path, digest in hashes.items()],
    })
    index_path = tmp_path / audit.V6_INDEX
    index_path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(index_path)) as index:
        index.executescript("""
            CREATE TABLE index_metadata (key, value);
            INSERT INTO index_metadata VALUES ('schema','"metromind.next_departure_index.v1"'),
                                              ('eventCount','2');
            CREATE TABLE departure_events (
                event_id, line_id, station, direction, date_group, departure_minute,
                departure_time, route_names_json, route_mapping_status, derivation_status,
                source_commit, license
            );
            INSERT INTO departure_events VALUES
                (1,'L','甲','东行','全日',360,'06:00','["全程车"]','filtered_route','explicit','abc','MIT'),
                (2,'L','乙(测试线)','东行','全日',363,'06:03','["全程车"]','filtered_route','explicit','abc','MIT');
        """)
    _write(index_path.parent / "quality_summary.json", {
        "baselineVersion": audit.BASELINE_VERSION,
        "inputHashes": {"baselineManifest": baseline_sha, "sqlite": hashes[db_path],
                        "operatorObservationManifest": hashes[manifest]},
        "nextDepartureIndex": {
            "eventCount": 2, "sha256": hashlib.sha256(index_path.read_bytes()).hexdigest(),
            "schema": "metromind.next_departure_index.v1",
        },
    })
    return tmp_path, tmp_path / audit.DEFAULT_OUTPUT


def test_report_keeps_source_calendar_and_exposes_the_real_match_count(staged_inputs):
    root, output = staged_inputs
    summary = audit.build_trip_connection_audit(root, output)
    report = json.loads((output / "trip_connection_audit.json").read_text(encoding="utf-8"))
    assert summary == report["summary"]
    assert summary["productionPromotionAllowed"] is False
    assert summary["matchedSchedulePairRecords"] == 1
    record, = report["records"]
    assert record["timetableDirection"] == "东行"
    assert list(record["dateGroups"]) == ["全日"]
    assert record["dateGroups"]["全日"]["alignedEventCount"] == 1
    assert record["physicalTripIdentity"] == "not_proven"
    assert "物理列车" in (output / "README.md").read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        audit.build_trip_connection_audit(root, output)


@pytest.mark.parametrize("target", ["index", "raw", "baseline"])
def test_replacing_frozen_inputs_aborts_without_publishing(staged_inputs, target):
    root, output = staged_inputs
    path = {
        "index": root / audit.V6_INDEX,
        "baseline": root / audit.BASELINE / "baseline-manifest.json",
        "raw": root / audit.BASELINE / "data/raw/bjsubway_route_observations/full/line-01-0-forward.json",
    }[target]
    with path.open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="SHA-256|哈希"):
        audit.build_trip_connection_audit(root, output)
    assert not output.exists()
