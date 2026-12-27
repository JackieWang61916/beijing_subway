import json
import sqlite3
import pytest
from pathlib import Path

from tools.data_pipeline.build_candidate_sqlite_release import build


def test_build_candidate_sqlite_release_embeds_timetable(tmp_path: Path):
    network = tmp_path / "network.json"
    timetable = tmp_path / "timetable.json"
    network.write_text(
        json.dumps(
            {
                "lines": [{"id": "L1", "name": "1号线"}],
                "nodes": [
                    {"id": "a", "lineId": "L1", "name": "甲"},
                    {"id": "b", "lineId": "L1", "name": "乙"},
                ],
                "rideEdges": [{"from": "a", "to": "b", "kind": "ride"}],
                "transferEdges": [],
            }
        ),
        encoding="utf8",
    )
    timetable.write_text(json.dumps({"schema": "metromind.network_timetable.v11"}), encoding="utf8")
    output = tmp_path / "release"
    build(network, timetable, output, "test-v1")
    with sqlite3.connect(output / "beijing.sqlite") as db:
        payload = db.execute("SELECT payload_json FROM timetable_package WHERE id=1").fetchone()[0]
    assert json.loads(payload)["schema"] == "metromind.network_timetable.v11"
    assert json.loads((output / "manifest.json").read_text(encoding="utf8"))["version"] == "test-v1"


def test_candidate_release_preserves_boardability_and_does_not_create_fake_operating_values(tmp_path):
    n, t = tmp_path / "graph.json", tmp_path / "clock.json"
    graph = {
        "schema": "metromind.beijing_route_candidate.v1",
        "lines": [{"id": "A", "name": "甲线"}],
        "nodes": [
            {"id": "A:a", "name": "甲", "lineId": "A", "canBoardInCandidate": True},
            {"id": "A:b", "name": "乙", "lineId": "A", "canBoardInCandidate": False},
        ],
        "rideEdges": [{"from": "A:a", "to": "A:b", "kind": "ride"}],
        "transferEdges": [{"from": "A:a", "to": "A:b", "availableForTopologyQuery": False}],
    }
    n.write_text(json.dumps(graph), encoding="utf8")
    t.write_text('{"schema":"metromind.network_timetable.v11"}', encoding="utf8")
    output = tmp_path / "release"
    build(n, t, output, "p0")
    with sqlite3.connect(output / "beijing.sqlite") as db:
        assert json.loads(db.execute("SELECT payload_json FROM candidate_graph").fetchone()[0]) == graph
        assert db.execute("SELECT COUNT(*) FROM transfers").fetchone()[0] == 0
        assert db.execute("SELECT duration_sec,distance_meters FROM segments").fetchone() == (None, None)
        assert db.execute(
            "SELECT avg_wait_sec, fare_type, independent_price_yuan FROM lines"
        ).fetchone() == (None, None, None)
        assert db.execute(
            "SELECT schematic_x,schematic_y,can_board FROM stations WHERE id='A:b'"
        ).fetchone() == (None, None, 0)
    manifest = json.loads((output / "manifest.json").read_bytes())
    assert manifest["productionPromotionAllowed"] is False
    assert manifest["version"] == "p0"


def test_renaming_graph_cannot_bypass_the_reviewed_timetable_pin(tmp_path):
    graph = tmp_path / "renamed.json"
    graph.write_text('{"lines":[],"nodes":[],"rideEdges":[],"transferEdges":[]}', encoding="utf8")
    clock = tmp_path / "schedule.json"
    clock.write_text(
        json.dumps({"inputSha256": {"beijing_route_candidate.json": "0" * 64}}), encoding="utf8"
    )
    with pytest.raises(ValueError, match="版本"):
        build(graph, clock, tmp_path / "release", "test")
