import json
import sqlite3
from contextlib import closing
from datetime import date

import pytest

from tools.data_pipeline.fastest_route_quality import build_departure_index
from tools.data_pipeline.service_day import (
    Departure, explicit_schedule, load_service_day, service_minutes,
)


def test_source_order_resolves_midnight_but_does_not_shift_a_day_start():
    assert service_minutes([{"trains": ["00:08", "00:16"]}]) == {8: 8, 16: 16}
    assert service_minutes([
        {"first_train": "23:53", "delta": [8]},
        {"first_train": "00:08", "delta": [8]},
    ]) == {1433: 1433, 1441: 1441, 8: 1448, 16: 1456}
    assert service_minutes([{"trains": ["23:58", "00:01", "00:10"]}]) == {
        1438: 1438, 1: 1441, 10: 1450,
    }
    assert service_minutes([{"trains": ["24:10", "25:15"]}]) == {1450: 1450, 1515: 1515}


@pytest.mark.parametrize("times", [
    ["23:55", "24:07", "00:07"], ["12:30", "12:15"], ["23:45", "00:05", "00:03"],
    ["05:15", "05:15"], ["48:00"],
])
def test_bad_or_colliding_service_clock_is_rejected(times):
    with pytest.raises(ValueError):
        service_minutes([{"trains": times}])


def test_range_until_crosses_midnight_and_does_not_relabel_morning():
    table = {
        "schedule": [{"trains": ["05:05", "23:55", "00:05", "00:15"]}],
        "filters": [{"plan": "回库", "first_train": "23:55", "until": "00:05"}],
    }
    assert explicit_schedule(table, {"全程": {}, "回库": {"ends_with": "乙"}}) == {
        305: (305, ("全程",)), 1435: (1435, ("回库",)),
        5: (1445, ("回库",)), 15: (1455, ("全程",)),
    }


def test_ambiguous_filter_fails_and_explicit_next_day_wins():
    table = {
        "schedule": [{"trains": ["00:01", "23:55", "24:01"]}],
        "filters": [{"plan": "回库", "trains": ["00:01"]}],
    }
    routes = {"普通": {}, "回库": {"ends_with": "乙"}}
    with pytest.raises(ValueError, match="歧义"):
        explicit_schedule(table, routes)
    table["filters"][0]["trains"] = ["24:01"]
    assert explicit_schedule(table, routes)[1441] == (1441, ("回库",))


def test_extended_hour_changes_civil_date_only():
    late = Departure(51, "L", "甲", "东", "工作日", 1445, ("全程",))
    assert late.local_departure(date(2026, 12, 11)).isoformat() == "2026-12-12T00:05:00"
    assert late.date_group == "工作日"


def test_inheritance_preserves_the_parent_rollover_and_v6_ids(tmp_path):
    source = tmp_path / "events.jsonl"
    common = {
        "lineId": "L", "direction": "东", "dateGroup": "工作日", "routeNames": ["普通"],
        "scheduleStatus": "decoded", "filterStatus": "clean", "routeMappingStatus": "default_route_inferred",
    }
    events = [
        {**common, "station": "甲", "departureMinute": 1437, "departureTime": "23:57", "derivationStatus": "explicit"},
        {**common, "station": "甲", "departureMinute": 2, "departureTime": "00:02", "derivationStatus": "explicit"},
        {**common, "station": "乙", "departureMinute": 4, "departureTime": "00:04", "derivationStatus": "inherited",
         "derivationChain": [{"lineId": "L", "station": "乙", "direction": "东", "dateGroup": "工作日",
                              "sourceStation": "甲", "sourceDirection": "东", "sourceDateGroup": "工作日",
                              "offsetMinutes": 2, "exclude": []}]},
    ]
    source.write_text("".join(json.dumps(row) + "\n" for row in events), encoding="utf-8")
    db = tmp_path / "index.sqlite"
    build_departure_index(source, db)
    payload = {
        "train_routes": {"东": {"普通": {}}},
        "timetable": {"甲": {"东": {"工作日": {"schedule": [{"trains": ["23:57", "00:02"]}]}}}},
    }
    with closing(sqlite3.connect(db)) as index:
        normalized, changes = load_service_day(index, "L", payload)
        assert index.execute("SELECT departure_minute FROM departure_events WHERE event_id=3").fetchone() == (4,)
    assert normalized[3].minute == 1444
    assert normalized[3].event_id == 3
    assert {row["eventId"] for row in changes} == {2, 3}


def test_after_midnight_filter_removes_stale_child_and_flags_missing_morning_child(tmp_path):
    group = {"schedule": [{"trains": ["05:30", "23:55", "24:05"]}],
             "filters": [{"plan": "回库", "first_train": "00:05", "count": 1}]}
    payload = {
        "train_routes": {"西": {"全程": {}, "回库": {"ends_with": "古城"}}},
        "timetable": {"古城": {"西": {"工作日": group}}},
    }
    rule = {"lineId": "L", "station": "苹果园", "direction": "西", "dateGroup": "工作日",
            "sourceStation": "古城", "sourceDirection": "西", "sourceDateGroup": "工作日",
            "offsetMinutes": 5, "exclude": ["回库"]}
    events = [
        {"lineId": "L", "station": station, "direction": "西", "dateGroup": "工作日",
         "departureMinute": minute, "departureTime": f"{minute // 60:02d}:{minute % 60:02d}",
         "routeNames": [route], "scheduleStatus": "decoded", "filterStatus": "clean",
         "derivationStatus": "inherited" if station == "苹果园" else "explicit",
         "derivationChain": [rule] if station == "苹果园" else []}
        for station, minute, route in [
            ("古城", 330, "回库"), ("古城", 1435, "全程"), ("古城", 1445, "全程"),
            ("苹果园", 1440, "全程"), ("苹果园", 1450, "全程"),
        ]
    ]
    source = tmp_path / "events.jsonl"
    source.write_text("".join(json.dumps(row) + "\n" for row in events), encoding="utf-8")
    db = tmp_path / "index.sqlite"
    build_departure_index(source, db)
    with closing(sqlite3.connect(db)) as index:
        normalized, changes = load_service_day(index, "L", payload)
    assert normalized[1].routes == ("全程",)
    assert normalized[3].routes == ("回库",)
    assert 5 not in normalized
    assert any(row["eventId"] == 5 and row["action"] == "excluded_after_replay" for row in changes)
    assert any(row["eventId"] is None and row["serviceMinute"] == 335 and
               row["action"] == "missing_in_v6" for row in changes)
