import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from tools.data_pipeline.beijing_route_candidate import attach_planner_observations, build_candidate, find_route
from tools.data_pipeline.operator_route_observations import read_archive


def _fixture():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE lines (line_id, name);
        CREATE TABLE line_sections (section_name, line_id);
        CREATE TABLE line_stations (
            line_station_id, line_id, station_name, sequence_index, passenger_status
        );
        CREATE TABLE station_distances (section_name, row_number, from_station, to_station, distance_m);
        CREATE TABLE transfer_candidates (candidate_id, kind, from_station, to_station, from_line, to_line, payload_json);
        INSERT INTO lines VALUES ('A','甲线'), ('B','乙线');
        INSERT INTO line_sections VALUES ('甲线','A'), ('乙线','B'), ('甲支段','A');
        INSERT INTO line_stations VALUES ('A:start','A','起点',1,'in_service'),
            ('A:middle','A','换乘站',2,'in_service'), ('A:end','A','终点',3,'in_service'),
            ('B:middle','B','换乘站',1,'in_service'), ('B:end','B','乙终点',2,'in_service');
        INSERT INTO station_distances VALUES
            ('甲线',1,'起点','通过点',20), ('甲线',2,'通过点','换乘站',30),
            ('甲线',3,'换乘站','终点',40), ('甲支段',1,'换乘站','终点',41),
            ('乙线',1,'换乘站','乙终点旧名',50);
        INSERT INTO transfer_candidates VALUES
            (1,'in_station','换乘站','换乘站','甲线','乙线','{"minutes":2}'),
            (2,'in_station','换乘站','换乘站','乙线','甲线','{"from_direction":"下行","minutes":3}');
    """)
    return db


def _review():
    return {
        "endpointAliases": [
            {"lineId": "B", "sourceName": "乙终点旧名", "stationName": "乙终点", "sourceIds": ["operator"]},
        ],
        "trackPoints": [
            {"lineId": "A", "name": "通过点", "between": ["起点", "换乘站"],
             "status": "non_passenger", "sourceIds": ["operator"]},
        ],
        "distanceDecisions": [],
        "sources": [{"id": "operator", "url": "https://example.org/"}],
    }


def test_candidate_keeps_direction_conflicting_distances_and_pass_through():
    with _fixture() as db:
        graph = build_candidate(db, _review())

    by_edge = {(edge["from"], edge["to"]): edge for edge in graph["rideEdges"]}
    assert set(by_edge) == {
        ("A:start", "A:track:通过点"), ("A:track:通过点", "A:middle"),
        ("A:middle", "A:end"), ("B:middle", "B:end"),
    }
    conflict = by_edge["A:middle", "A:end"]
    assert conflict["distanceM"] is None
    assert {row["distanceM"] for row in conflict["evidence"]} == {40, 41}
    assert graph["summary"]["unlinkedDistanceRows"] == 0
    assert find_route(graph, "A:start", "A:end")["rideStops"] == 2
    with pytest.raises(ValueError, match="通过点"):
        find_route(graph, "A:track:通过点", "A:end")


def test_candidate_route_uses_explicit_transfer_without_merging_station_names():
    with _fixture() as db:
        graph = build_candidate(db, _review())

    result = find_route(graph, "A:start", "B:end")
    assert result["transferCount"] == 1
    assert result["rideStops"] == 2
    assert ("A:middle", "B:middle") in {(step["from"], step["to"]) for step in result["steps"]}
    assert find_route(graph, "B:middle", "A:end") is None
    assert len(graph["transferEdges"]) == 2


def test_planner_observation_can_span_a_pass_through_point_without_splitting_time():
    with _fixture() as db:
        graph = build_candidate(db, _review())
    archive = {"observations": [{
        "expectedLineCode": "01", "url": "https://example.org/planner", "sha256": "a" * 64,
        "edges": [{"fromStation": "起点", "toStation": "换乘站", "plannerDeltaSec": 123}],
    }]}

    attach_planner_observations(graph, {"01": "A"}, archive)
    observed, = graph["operatorPlannedEdges"]
    assert observed["plannerDeltaSec"] == 123
    assert observed["viaTrackNodeIds"] == ["A:track:通过点"]
    assert all("plannerDeltaSec" not in ride for ride in graph["rideEdges"])
    result = find_route(graph, "A:start", "A:middle")
    assert result["operatorPlannedRideSec"] == 123
    assert result["unobservedRideEdges"] == 0


def test_local_beijing_dataset_covers_all_lines_and_golden_routes():
    root = Path(__file__).resolve().parents[1]
    database = root / "data/normalized/beijing_rail_dataset.sqlite"
    review = root / "data/sources/beijing_route_reconciliation_2026-12-08.json"
    cases = root / "contracts/golden_tests/beijing_route_candidates.json"
    observations = root / "data/raw/bjsubway_route_observations/full"
    if not database.is_file():
        pytest.skip("This integration check uses the locally built Beijing research database")
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        graph = build_candidate(db, json.loads(review.read_text(encoding="utf-8")))
        codes = dict(db.execute("SELECT operator_map_code, line_id FROM lines"))

    assert graph["summary"]["lines"] == 28
    assert graph["summary"]["unlinkedDistanceRows"] == 0
    assert graph["reachability"]["mutuallyReachableBoardingNodes"] == 540
    full_snapshot = (observations / "source.json").is_file()
    if full_snapshot:
        attach_planner_observations(graph, codes, read_archive(observations))
        assert graph["summary"]["operatorPlannedEdges"] == 1031
        assert graph["unmatchedPlannerObservations"] == []
        paths = [
            [edge["from"], *edge["viaTrackNodeIds"], edge["to"]]
            for edge in graph["operatorPlannedEdges"]
            if edge["plannerDeltaSec"] is not None
        ]
        assert {(a, b) for path in paths for a, b in zip(path, path[1:])} == {
            (edge["from"], edge["to"]) for edge in graph["rideEdges"]
        }

    station_ids = {(node["lineId"], node["name"]): node["id"] for node in graph["nodes"]}
    names = {node["id"]: node["name"] for node in graph["nodes"]}
    for case in json.loads(cases.read_text(encoding="utf-8")):
        start, end = (station_ids[case[key]["line"], case[key]["station"]] for key in ("from", "to"))
        result = find_route(graph, start, end)
        assert result is not None, case["name"]
        assert result["rideStops"] == case["rideStops"], case["name"]
        assert result["transferCount"] == case["transfers"], case["name"]
        if "passThrough" in case:
            assert case["passThrough"] in [names[edge["to"]] for edge in result["steps"]]
        if full_snapshot and "operatorPlannedRideSec" in case:
            assert result["operatorPlannedRideSec"] == case["operatorPlannedRideSec"], case["name"]
