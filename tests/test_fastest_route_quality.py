import json
import sqlite3

import pytest

from tools.data_pipeline.fastest_route_quality import (
    _filter_times,
    _schedule_departures,
    analyze_xml_directions,
    decode_timetable_candidates,
    expand_delta,
    match_transfer_candidates,
    resolve_derived_timetable_candidates,
    build_departure_index,
)


def test_expand_delta_supports_nested_repeat_grammar():
    assert expand_delta([2, 3, [4, [2]]]) == [2, 3, 2, 2, 2, 2]
    assert expand_delta([3, [2, 3, 4]]) == [2, 3, 4, 2, 3, 4, 2, 3, 4]
    assert expand_delta([[2, [7, 6, 7]]]) == [7, 6, 7, 7, 6, 7]
    # A two-item root delta_array can also be a single integer followed by
    # a multi_spec; do not misread it as a root repeat expression.
    assert expand_delta([9, [2, [10, 10, 9]]]) == [
        9, 10, 10, 9, 10, 10, 9
    ]


def test_schedule_departures_and_route_filters():
    departures = _schedule_departures({
        "first_train": "05:00",
        "delta": [2, 3, [2, [4]]],
    })
    assert departures == [300, 302, 305, 309, 313]
    assignments, issues = _filter_times(
        departures,
        [{"plan": "short", "trains": ["05:02", "05:09"]}],
        {"full", "short"},
    )
    assert assignments == {302: ["short"], 309: ["short"]}
    assert issues == []

    aliases = []
    midnight_assignments, midnight_issues = _filter_times(
        [23 * 60 + 55, 24 * 60, 24 * 5 + 60],
        [{"plan": "short", "trains": ["00:00"]}],
        {"short"},
        time_aliases=aliases,
    )
    assert midnight_assignments == {1440: ["short"]}
    assert midnight_issues == []
    assert aliases == [{
        "plan": "short",
        "filterTime": "00:00",
        "scheduleTime": "24:00",
        "matchMode": "unique_next_day_clock_alias",
    }]

    ambiguous_assignments, ambiguous_issues = _filter_times(
        [0, 1440],
        [{"plan": "short", "trains": ["00:00"]}],
        {"short"},
    )
    assert ambiguous_assignments == {}
    assert ambiguous_issues[0]["reason"] == "filter_train_time_ambiguous"

    explicit_next_day, explicit_issues = _filter_times(
        [0, 1440],
        [{"plan": "short", "trains": ["24:00"]}],
        {"short"},
    )
    assert explicit_next_day == {1440: ["short"]}
    assert explicit_issues == []

    # The source spec requires validating until even when count is present.
    with pytest.raises(ValueError):
        _filter_times(
            departures,
            [{"plan": "short", "count": 1, "until": "not-a-time"}],
            {"short"},
        )


def test_decode_timetable_writes_departures_and_flags_derived_groups(tmp_path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE service_candidates (line_id, source_json, payload_json)")
    payload = {
        "dataCutoff": "2026-05-24",
        "train_routes": {"东行": {"全程车": {}, "短线": {"ends_with": "乙"}}},
        "timetable": {
            "甲": {
                "东行": {
                    "工作日": {
                        "schedule": [{"first_train": "05:00", "delta": [2, 3, [2, [4]]]}],
                        "filters": [{"plan": "短线", "trains": ["05:02", "05:09"]}],
                    },
                    "双休日": {"derive_from": {"name": "工作日", "offset": 5}},
                }
            }
        },
    }
    db.execute("INSERT INTO service_candidates VALUES (?, ?, ?)", (
        "L7", json.dumps({"repository": "test/repo", "commitSha": "abc", "license": "MIT"}),
        json.dumps(payload, ensure_ascii=False),
    ))
    output = tmp_path / "departures.jsonl"
    report = decode_timetable_candidates(db, output)
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]

    assert len(rows) == 5
    assert [row["departureTime"] for row in rows] == [
        "05:00", "05:02", "05:05", "05:09", "05:13"
    ]
    assert rows[1]["routeNames"] == ["短线"]
    assert rows[3]["routeNames"] == ["短线"]
    assert all(row["sourceCommit"] == "abc" for row in rows)
    assert report["summary"]["departureEvents"] == 5
    assert report["derivedGroupCount"] == 1
    assert report["errorCount"] == 0


def test_xml_direction_report_separates_forward_and_reverse(tmp_path):
    xml = tmp_path / "map.xml"
    xml.write_text(
        '<sw><l lcode="07">'
        '<p st="true" lb="甲" ut="100" dt="200"/>'
        '<p st="true" lb="乙" ut="110" dt="210"/>'
        '</l></sw>',
        encoding="utf-8",
    )
    archive = {
        "observations": [
            {
                "id": "line-07-0-forward", "expectedLineCode": "07",
                "edges": [{"fromStation": "甲", "toStation": "乙", "plannerDeltaSec": 105}],
            },
            {
                "id": "line-07-0-reverse", "expectedLineCode": "07",
                "edges": [{"fromStation": "乙", "toStation": "甲", "plannerDeltaSec": 205}],
            },
        ]
    }
    report = analyze_xml_directions(xml, archive)
    assert report["byObservedDirection"]["forward"]["lineCount"] == 1
    assert report["byObservedDirection"]["reverse"]["lineCount"] == 1
    assert report["byLineAndDirection"][0]["queryDirection"] == "forward"
    assert report["byLineAndDirection"][1]["queryDirection"] == "reverse"
    assert report["unmatchedCount"] == 0


def test_transfer_candidates_are_matched_by_line_station_pair():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE lines (line_id, name)")
    db.execute("INSERT INTO lines VALUES ('L7', '7号线')")
    db.execute("INSERT INTO lines VALUES ('L14', '14号线')")
    db.execute("CREATE TABLE line_sections (section_name, line_id)")
    graph = {
        "nodes": [
            {"id": "L7:JLS", "lineId": "L7", "name": "九龙山"},
            {"id": "L14:JLS", "lineId": "L14", "name": "九龙山"},
        ],
        "transferEdges": [{"from": "L7:JLS", "to": "L14:JLS"}],
    }
    bundle = {"records": [{
        "candidateId": 134, "fromLine": "7号线", "toLine": "14号线",
        "fromStation": "九龙山", "toStation": "九龙山",
        "walkTimeSeconds": 120, "walkTimeMinutes": 2,
        "distanceMeters": 70, "stairsCount": 113,
        "fromDirection": None, "toDirection": None,
        "applyTime": None, "dateGroup": None,
        "licenseStatus": "pending", "sourcePrecision": "community",
    }]}
    report = match_transfer_candidates(db, graph, bundle)
    assert report["summary"]["matchedCandidateRecords"] == 1
    assert report["summary"]["topologyPairsWithoutCandidate"] == 0
    assert report["summary"]["topologyPairsWithoutPositiveTime"] == 0
    assert report["jiulongshan"][0]["walkTimeSeconds"] == 120


def test_transfer_matching_normalizes_exact_line_qualified_alias_and_conditions():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE lines (line_id, name)")
    db.executemany("INSERT INTO lines VALUES (?, ?)", [
        ("L1", "1号线"), ("L2", "2号线"), ("L16", "16号线"),
    ])
    db.execute("CREATE TABLE line_sections (section_name, line_id)")
    graph = {
        "nodes": [
            {"id": "L1:FXM", "lineId": "L1", "name": "复兴门"},
            {"id": "L2:FXM", "lineId": "L2", "name": "复兴门"},
            {"id": "L1:MXD", "lineId": "L1", "name": "木樨地"},
            {"id": "L16:MXD", "lineId": "L16", "name": "木樨地"},
        ],
        "transferEdges": [
            {"from": "L1:FXM", "to": "L2:FXM"},
            {"from": "L1:MXD", "to": "L16:MXD"},
        ],
    }
    records = [
        {
            "candidateId": 1, "fromLine": "1号线", "toLine": "2号线",
            "fromStation": "复兴门", "toStation": "复兴门",
            "walkTimeSeconds": 210, "walkTimeMinutes": 3.5,
            "fromDirection": None, "toDirection": None,
            "applyTime": None, "dateGroup": None,
        },
        {
            "candidateId": 3, "fromLine": "1号线", "toLine": "2号线",
            "fromStation": "复兴门", "toStation": "复兴门",
            "walkTimeSeconds": 60, "walkTimeMinutes": 1,
            "fromDirection": None, "toDirection": None,
            "applyTime": [{"date_group": "工作日", "end": "07:20"}],
            "dateGroup": None,
        },
        {
            "candidateId": 224, "fromLine": "1号线", "toLine": "16号线",
            "fromStation": "木樨地(1号线)", "toStation": "木樨地(16号线)",
            "walkTimeSeconds": 180, "walkTimeMinutes": 3,
            "fromDirection": None, "toDirection": None,
            "applyTime": None, "dateGroup": None,
        },
    ]
    for item in records:
        item.update({
            "distanceMeters": None, "stairsCount": None,
            "licenseStatus": "pending", "sourcePrecision": "community",
        })

    report = match_transfer_candidates(db, graph, {"records": records})
    assert report["summary"]["matchedCandidateRecords"] == 3
    assert report["summary"]["unmatchedCandidateRecords"] == 0
    assert report["summary"]["conditionalAlternativePairs"] == 1
    assert report["summary"]["conflictingTimePairsWithinSameConditions"] == 0
    alias = next(item for item in report["matched"] if item["candidateId"] == 224)
    assert alias["fromStation"] == "木樨地(1号线)"
    assert alias["normalizedFromStation"] == "木樨地"


def test_transfer_report_distinguishes_missing_edge_and_zero_time_candidate():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE lines (line_id, name)")
    db.executemany("INSERT INTO lines VALUES (?, ?)", [
        ("L4", "4号线"), ("L9", "9号线"), ("L7", "7号线"),
    ])
    db.execute("CREATE TABLE line_sections (section_name, line_id)")
    graph = {
        "nodes": [
            {"id": "L4:GL", "lineId": "L4", "name": "国家图书馆"},
            {"id": "L9:GL", "lineId": "L9", "name": "国家图书馆"},
            {"id": "L7:BJXZ", "lineId": "L7", "name": "北京西站"},
            {"id": "L9:BJXZ", "lineId": "L9", "name": "北京西站"},
        ],
        "transferEdges": [
            {"from": "L4:GL", "to": "L9:GL"},
            {"from": "L7:BJXZ", "to": "L9:BJXZ"},
        ],
    }
    bundle = {"records": [{
        "candidateId": 59, "fromLine": "4号线", "toLine": "9号线",
        "fromStation": "国家图书馆", "toStation": "国家图书馆",
        "walkTimeSeconds": None, "walkTimeMinutes": 0,
        "distanceMeters": 10, "stairsCount": 0,
        "fromDirection": "南行", "toDirection": "南行",
        "applyTime": None, "dateGroup": None,
        "licenseStatus": "pending", "sourcePrecision": "community",
    }]}
    report = match_transfer_candidates(db, graph, bundle)
    assert report["summary"]["candidateRecordsWithoutPositiveTime"] == 1
    assert report["summary"]["topologyPairsWithoutPositiveTime"] == 1
    assert report["summary"]["topologyPairsWithoutCandidate"] == 1
    assert report["candidateRecordsWithoutPositiveTime"][0]["candidateId"] == 59
    missing = report["topologyPairsWithoutCandidate"][0]
    assert missing["fromStation"] == "北京西站"
    assert missing["fromLine"] == "7号线"


def test_resolve_derived_timetable_applies_offset_exclude_and_local_schedule(tmp_path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE service_candidates (line_id, source_json, payload_json)")
    payload = {
        "dataCutoff": "2026-10-13",
        "train_routes": {
            "东行": {"全程车": {}, "短线": {"ends_with": "乙站"}},
        },
        "timetable": {
            "甲站": {
                "东行": {
                    "工作日": {
                        "schedule": [{"first_train": "05:00", "delta": [5, 5]}],
                        "filters": [{"plan": "短线", "trains": ["05:05"]}],
                    }
                }
            },
            "乙站": {
                "东行": {
                    "derive_from": {
                        "station": "甲站", "name": "东行",
                        "offset": 2, "exclude": ["短线"],
                    },
                    "工作日": {
                        "schedule": [{"trains": ["06:00"]}],
                        "filters": [],
                    },
                }
            },
        },
    }
    db.execute("INSERT INTO service_candidates VALUES (?, ?, ?)", (
        "L7", json.dumps({"repository": "test/repo", "commitSha": "abc", "license": "MIT"}),
        json.dumps(payload, ensure_ascii=False),
    ))

    output = tmp_path / "resolved.jsonl"
    report = resolve_derived_timetable_candidates(db, output)
    rows = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
        if json.loads(line)["station"] == "乙站"
    ]

    assert [row["departureTime"] for row in rows] == ["05:02", "05:12", "06:00"]
    assert all(row["station"] == "乙站" for row in rows)
    assert rows[0]["inheritedFrom"]["station"] == "甲站"
    assert rows[0]["routeNames"] == ["全程车"]
    assert rows[0]["derivationChain"][0]["offsetMinutes"] == 2
    assert report["summary"]["errorCount"] == 0
    assert report["summary"]["derivedGroups"] == 1


def test_resolve_derived_date_group_merges_local_trains_and_detects_cycles(tmp_path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE service_candidates (line_id, source_json, payload_json)")
    payload = {
        "train_routes": {"东行": {"全程车": {}}},
        "timetable": {
            "甲站": {
                "东行": {
                    "工作日": {
                        "schedule": [{"trains": ["05:00"]}],
                        "filters": [],
                    },
                    "双休日": {
                        "derive_from": {"name": "工作日", "offset": 5},
                        "schedule": [{"trains": ["06:00"]}],
                        "filters": [],
                    },
                    "节假日": {
                        "derive_from": {"name": "缺失日期组"},
                    },
                    "缺失日期组": {
                        "derive_from": {"name": "节假日"},
                    },
                }
            }
        },
    }
    db.execute("INSERT INTO service_candidates VALUES (?, ?, ?)", (
        "L1", json.dumps({"repository": "test/repo", "commit": "abc", "license": "MIT"}),
        json.dumps(payload, ensure_ascii=False),
    ))

    output = tmp_path / "derived.jsonl"
    report = resolve_derived_timetable_candidates(db, output)
    rows = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
        if json.loads(line)["dateGroup"] == "双休日"
    ]
    assert [row["departureTime"] for row in rows] == ["05:05", "06:00"]
    assert any(item["reason"] == "derive_cycle" for item in report["errors"])



def test_station_level_derive_inherits_keys_but_new_direction_starts_independently(tmp_path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE service_candidates (line_id, source_json, payload_json)")
    payload = {
        "train_routes": {
            "东行": {"全程车": {}},
            "新方向": {"全程车": {}},
        },
        "timetable": {
            "源站": {
                "东行": {
                    "工作日": {"schedule": [{"trains": ["05:00"]}], "filters": []}
                }
            },
            "目标站": {
                "derive_from": {"name": "源站", "offset": 3},
                "新方向": {
                    "工作日": {"schedule": [{"trains": ["07:00"]}], "filters": []}
                },
            },
        },
    }
    db.execute("INSERT INTO service_candidates VALUES (?, ?, ?)", (
        "L2", json.dumps({"repository": "test/repo", "commit": "abc", "license": "MIT"}),
        json.dumps(payload, ensure_ascii=False),
    ))

    output = tmp_path / "station-level.jsonl"
    report = resolve_derived_timetable_candidates(db, output)
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    target_east = [
        row for row in rows if row["station"] == "目标站" and row["direction"] == "东行"
    ]
    target_new = [
        row for row in rows if row["station"] == "目标站" and row["direction"] == "新方向"
    ]

    assert [row["departureTime"] for row in target_east] == ["05:03"]
    assert target_east[0]["inheritedFrom"]["station"] == "源站"
    assert [row["departureTime"] for row in target_new] == ["07:00"]
    assert target_new[0]["derivationStatus"] == "explicit"
    assert report["summary"]["errorCount"] == 0


def test_build_departure_index_supports_next_departure_lookup_and_provenance(tmp_path):
    jsonl = tmp_path / "events.jsonl"
    events = [
        {
            "lineId": "L7", "station": "沙河", "direction": "下行",
            "dateGroup": "工作日", "departureMinute": 360, "departureTime": "06:00",
            "routeNames": ["全程车"], "routeMappingStatus": "default_route_inferred",
            "scheduleStatus": "decoded", "filterStatus": "clean",
            "derivationStatus": "explicit", "sourceRepository": "test/repo",
            "sourceCommit": "abc", "license": "MIT", "derivationChain": [],
        },
        {
            "lineId": "L7", "station": "沙河", "direction": "下行",
            "dateGroup": "工作日", "departureMinute": 370, "departureTime": "06:10",
            "routeNames": ["全程车"], "routeMappingStatus": "compatible",
            "scheduleStatus": "decoded", "filterStatus": "clean",
            "derivationStatus": "inherited", "sourceRepository": "test/repo",
            "sourceCommit": "abc", "license": "MIT",
            "inheritedFrom": {"station": "昌平西山口"},
            "derivationChain": [{"offsetMinutes": 2}],
        },
    ]
    jsonl.write_text(
        "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
        encoding="utf-8",
    )
    index_path = tmp_path / "timetable_index.sqlite"
    report = build_departure_index(jsonl, index_path)

    db = sqlite3.connect(index_path)
    try:
        next_event = db.execute(
            """
            SELECT departure_time, route_names_json, derivation_status, source_commit
            FROM departure_events
            WHERE line_id=? AND station=? AND direction=? AND date_group=?
              AND departure_minute>=?
            ORDER BY departure_minute LIMIT 1
            """,
            ("L7", "沙河", "下行", "工作日", 365),
        ).fetchone()
        assert next_event == ("06:10", '["全程车"]', "inherited", "abc")
        assert db.execute("SELECT COUNT(*) FROM departure_events").fetchone()[0] == 2
    finally:
        db.close()

    assert report["eventCount"] == 2
    assert report["groupCount"] == 1
    assert report["routeMappingCounts"] == {
        "default_route_inferred": 1, "compatible": 1
    }
    assert report["derivationCounts"] == {"explicit": 1, "inherited": 1}

