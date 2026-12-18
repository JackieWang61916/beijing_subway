import json
import sqlite3
from pathlib import Path

import pytest

from tools.data_pipeline.fastest_route_fusion import (
    _service_candidate_summary,
    _transfer_time_candidates,
    _xml_time_comparisons,
    create_baseline,
)


def test_create_baseline_copies_inputs_and_is_immutable(tmp_path):
    root = tmp_path / "project"
    (root / "data/raw").mkdir(parents=True)
    (root / "data/normalized").mkdir(parents=True)
    (root / "data/sources").mkdir(parents=True)
    (root / "data/beijing").mkdir(parents=True)
    (root / "data/releases").mkdir(parents=True)
    (root / "contracts/golden_tests").mkdir(parents=True)
    (root / "contracts/schemas").mkdir(parents=True)
    (root / "data/raw/source-manifest.json").write_text(
        json.dumps({"manifestVersion": 1}), encoding="utf-8"
    )
    (root / "data/raw/sample.bin").write_bytes(b"original bytes\x00")
    (root / "data/normalized/candidate.json").write_text('{"version":1}', encoding="utf-8")
    (root / "data/sources/review.md").write_text("review", encoding="utf-8")
    (root / "data/beijing/network.json").write_text("{}", encoding="utf-8")
    (root / "data/releases/manifest.json").write_text("{}", encoding="utf-8")
    (root / "contracts/golden_tests/routes.json").write_text("[]", encoding="utf-8")
    (root / "contracts/schemas/network.json").write_text("{}", encoding="utf-8")

    destination = root / "data/baselines/2026-12-10-v0"
    manifest = create_baseline(root, destination)

    assert manifest["artifactCount"] == 8
    assert (destination / "data/raw/sample.bin").read_bytes() == b"original bytes\x00"
    assert (destination / "data/normalized/candidate.json").read_text(encoding="utf-8") == '{"version":1}'
    assert len(manifest["rawSourceManifestSha256"]) == 64
    with pytest.raises(FileExistsError):
        create_baseline(root, destination)


def test_service_candidate_summary_keeps_weekday_weekend_and_filters():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE service_candidates (line_id, source_json, payload_json)")
    payload = {
        "stations": [{"name": "甲"}, {"name": "乙"}],
        "date_groups": {"工作日": {"weekday": [1, 2, 3, 4, 5]}, "双休日": {"weekday": [6, 7]}},
        "train_routes": {"东行": {"全程车": {}}, "西行": {"全程车": {}}},
        "timetable": {
            "甲": {
                "东行": {
                    "工作日": {"schedule": [{"first_train": "05:00", "delta": [5, 6]}],
                               "filters": [{"plan": "短线"}]},
                    "双休日": {"schedule": [{"first_train": "05:10", "delta": [8]}],
                               "filters": []},
                }
            }
        },
    }
    db.execute("INSERT INTO service_candidates VALUES (?, ?, ?)", (
        "L1", json.dumps({"sourceId": "community_schedule"}),
        json.dumps(payload, ensure_ascii=False),
    ))

    records, summary = _service_candidate_summary(db)
    assert summary == {
        "lines": 1,
        "stationsWithTimetable": 1,
        "stationDirectionGroups": 1,
        "scheduleBlocks": 2,
        "filterBlocks": 1,
        "trainRoutes": 2,
    }
    assert records[0]["dateGroups"].keys() == {"工作日", "双休日"}
    assert records[0]["timetable"]["甲"]["东行"]["工作日"]["filters"][0]["plan"] == "短线"


def test_transfer_candidates_keep_directional_conditions_and_unknown_license():
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE transfer_candidates (
        candidate_id, kind, from_station, to_station, from_line, to_line,
        from_direction, to_direction, source_minutes, payload_json
    )""")
    payload = {
        "from": "7号线", "to": "14号线", "minutes": 2,
        "distance": 70, "stairs": 113,
        "apply_time": [{"date_group": "工作日", "start": "09:00"}],
    }
    db.execute("INSERT INTO transfer_candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
        1, "in_station", "九龙山", "九龙山", "7号线", "14号线",
        "东行", "西南行", 2, json.dumps(payload, ensure_ascii=False),
    ))

    records, summary = _transfer_time_candidates(db)
    assert summary["transferCandidates"] == 1
    assert summary["withTime"] == 1
    assert records[0]["walkTimeSeconds"] == 120
    assert records[0]["fromDirection"] == "东行"
    assert records[0]["applyTime"][0]["start"] == "09:00"
    assert records[0]["sourcePrecision"] == "community_candidate_unverified"
    assert records[0]["licenseStatus"] == "upstream_data_reuse_review_pending"


def test_xml_time_comparison_is_report_only_and_keeps_ut_dt_separate(tmp_path):
    xml = tmp_path / "beijing.xml"
    xml.write_text(
        '<sw><l lcode="07">'
        '<p st="true" lb="甲站" acc="101" ut="81" dt="207"/>'
        '<p st="true" lb="乙站" acc="102" ut="82" dt="208"/>'
        '</l></sw>',
        encoding="utf-8",
    )
    archive = {
        "observations": [{
            "expectedLineCode": "07",
            "edges": [{"fromStation": "甲站", "toStation": "乙站", "plannerDeltaSec": 85}],
        }]
    }

    report = _xml_time_comparisons(xml, archive)
    assert report["comparisonCount"] == 1
    item = report["comparisons"][0]
    assert item["xmlUtCandidate"] == 81
    assert item["xmlDtCandidate"] == 207
    assert item["semanticStatus"] == "unverified_do_not_promote"
    assert "not confirmed" in report["warning"]
