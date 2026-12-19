import json
import sqlite3
from pathlib import Path

from tools.data_pipeline.build_candidate_sqlite_release import build


def test_build_candidate_sqlite_release_embeds_timetable(tmp_path: Path):
    network = tmp_path / "network.json"
    timetable = tmp_path / "timetable.json"
    network.write_text(json.dumps({
        "lines": [{"id": "L1", "name": "1号线"}],
        "nodes": [
            {"id": "a", "lineId": "L1", "name": "甲"},
            {"id": "b", "lineId": "L1", "name": "乙"},
        ],
        "rideEdges": [{"from": "a", "to": "b", "kind": "ride"}],
        "transferEdges": [],
    }), encoding="utf8")
    timetable.write_text(json.dumps({"schema": "metromind.network_timetable.v11"}), encoding="utf8")
    output = tmp_path / "release"
    build(network, timetable, output, "test-v1")
    with sqlite3.connect(output / "beijing.sqlite") as db:
        payload = db.execute("SELECT payload_json FROM timetable_package WHERE id=1").fetchone()[0]
    assert json.loads(payload)["schema"] == "metromind.network_timetable.v11"
    assert json.loads((output / "manifest.json").read_text(encoding="utf8"))["version"] == "test-v1"
