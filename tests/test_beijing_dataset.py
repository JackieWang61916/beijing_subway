import json
import sqlite3

import pytest

from tools.data_pipeline.beijing_dataset import build_dataset


def inputs():
    roster = {
        "cityId": "beijing",
        "asOf": "2026-12-08",
        "lines": [{
            "id": "L1-BT", "name": "1号线/八通线", "candidateFile": "line1.json5",
            "mode": "metro", "sections": [{"name": "1号线"}, {"name": "八通线"}],
            "stationNotices": [{
                "name": "整修站", "between": ["甲", "乙"], "sourceIds": ["official"],
            }],
        }],
    }
    operator_map = {"source": {"sourceId": "map"}, "lines": [{
        "lineName": "1号线八通线", "lineCode": "1",
        "stations": [
            {"stationName": "甲", "stationCode": "001", "schematicX": 5, "schematicY": 6},
            {"stationName": "乙", "stationCode": "003", "schematicX": 7, "schematicY": 8},
        ],
    }]}
    distances = {"lines": [
        {
            "lineName": "1号线", "sourceUrl": "https://example.org/metro", "rawSha256": "a" * 64,
            "distances": [
                {"fromStation": "甲", "toStation": "整修站", "distanceM": 10},
                {"fromStation": "整修站", "toStation": "乙", "distanceM": 20},
            ],
        },
        {
            "lineName": "八通线", "sourceUrl": "https://example.org/batong", "rawSha256": "b" * 64,
            "distances": [{"fromStation": "整修站", "toStation": "乙", "distanceM": 21}],
        },
    ]}
    overlay = {"events": [{
        "entityType": "line_station", "lineName": "1号线/八通线", "stationName": "整修站",
        "effectiveFrom": "2025-06-02", "status": "temporarily_closed",
        "plannedReopenDate": "2026-01-01", "sourceIds": ["official"],
    }]}
    candidate = {"lines": [{"lineFile": "line1.json5", "sourceData": {
        "train_routes": {"出城": {"loop": True}},
    }}]}
    return roster, operator_map, distances, overlay, candidate


def test_preserves_station_occurrences_distance_disagreements_and_serving_status(tmp_path):
    db = tmp_path / "dataset.sqlite"
    counts = build_dataset(db, *inputs())

    assert counts["lines"] == 1
    assert counts["line_sections"] == 2
    assert counts["line_stations"] == 3
    with sqlite3.connect(db) as connection:
        assert connection.execute(
            "SELECT station_name, external_code, passenger_status FROM line_stations ORDER BY sequence_index"
        ).fetchall() == [
            ("甲", "001", "unverified"),
            ("整修站", None, "temporarily_closed"),
            ("乙", "003", "unverified"),
        ]
        assert connection.execute(
            "SELECT section_name, distance_m FROM station_distances "
            "WHERE from_station = '整修站' AND to_station = '乙' ORDER BY distance_m"
        ).fetchall() == [("1号线", 20), ("八通线", 21)]
        assert connection.execute(
            "SELECT from_line_station_id, to_line_station_id FROM station_distance_links "
            "WHERE from_station = '甲'"
        ).fetchall() == [("L1-BT:code:001", "L1-BT:name:整修站")]
        payload, = connection.execute("SELECT payload_json FROM service_candidates").fetchone()
        assert json.loads(payload)["train_routes"]["出城"]["loop"] is True


def test_missing_operator_section_preserves_previous_dataset(tmp_path):
    db = tmp_path / "dataset.sqlite"
    build_dataset(db, *inputs())
    original = db.read_bytes()
    roster, network, distances, overlay, candidates = inputs()
    distances["lines"].pop()

    with pytest.raises(ValueError, match="八通线"):
        build_dataset(db, roster, network, distances, overlay, candidates)

    assert db.read_bytes() == original


def test_candidate_tables_preserve_direction_time_filters_and_fare_basis(tmp_path):
    db = tmp_path / "dataset.sqlite"
    references = {
        "github_transfer_candidates": {
            "transfers": {"甲": [{"from": "1号线", "to": "2号线", "from_direction": "西行",
                                "minutes": 2.5, "apply_time": [{"start": "07:00"}]}]},
            "virtual_transfers": [],
            "through_trains": [{"lines": ["9号线", "房山线"], "date_group": "工作日"}],
        },
        "github_fare_candidates": {
            "currency": "CNY", "rule_groups": [{"name": "大路网", "basis": "distance"}],
        },
    }
    build_dataset(db, *inputs(), references=references)

    with sqlite3.connect(db) as connection:
        origin, minutes, direction, payload = connection.execute(
            "SELECT from_station, source_minutes, from_direction, payload_json "
            "FROM transfer_candidates WHERE kind = 'in_station'"
        ).fetchone()
        assert (origin, minutes, direction) == ("甲", 2.5, "西行")
        assert json.loads(payload)["apply_time"] == [{"start": "07:00"}]
        assert connection.execute(
            "SELECT from_line, to_line, source_minutes FROM transfer_candidates WHERE kind = 'through_train'"
        ).fetchall() == [("9号线", "房山线", None)]
        assert connection.execute(
            "SELECT name, basis FROM fare_rule_candidates"
        ).fetchall() == [("大路网", "distance")]
