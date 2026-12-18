import json
import sqlite3
from copy import deepcopy
from pathlib import Path

import pytest

from tools.data_pipeline.build_db import build_sqlite, validate_network, write_manifest


@pytest.fixture
def sample_data():
    return {
        "meta": {
            "cityId": "test-city",
            "version": "1.0.0",
            "schemaVersion": "1.1",
            "generatedAt": "2026-12-06T10:00:00+08:00",
        },
        "fareRules": {"baseTiers": [{"maxMeters": 6000, "priceYuan": 3}]},
        "lines": [
            {
                "id": "L1",
                "name": "一号线",
                "color": "#000000",
                "avgWaitSec": 120,
                "isLoop": False,
                "fareType": "standard",
                "independentPriceYuan": 0,
            },
            {
                "id": "L2",
                "name": "二号线",
                "color": "#FFFFFF",
                "avgWaitSec": 120,
                "isLoop": False,
                "fareType": "standard",
                "independentPriceYuan": 0,
            },
        ],
        "stations": [
            {"id": "a", "name": "甲", "aliases": [], "schematicX": 0, "schematicY": 0, "exits": []},
            {"id": "b", "name": "乙", "aliases": [], "schematicX": 1, "schematicY": 0, "exits": []},
            {"id": "c", "name": "丙", "aliases": [], "schematicX": 2, "schematicY": 0, "exits": []},
        ],
        "segments": [
            {
                "id": "s1",
                "lineId": "L1",
                "fromStation": "a",
                "toStation": "b",
                "durationSec": 60,
                "distanceMeters": 1000,
                "bidirectional": True,
                "accessible": True,
                "pathPoints": [[0, 0], [1, 0]],
                "evidenceLevel": "A",
                "sourceId": "test",
            },
            {
                "id": "s2",
                "lineId": "L2",
                "fromStation": "b",
                "toStation": "c",
                "durationSec": 60,
                "distanceMeters": 1000,
                "bidirectional": True,
                "pathPoints": [[1, 0], [2, 0]],
                "evidenceLevel": "A",
                "sourceId": "test",
            },
        ],
        "transfers": [
            {
                "stationId": "b",
                "fromLine": "L1",
                "toLine": "L2",
                "transferType": "in_station",
                "walkSec": 30,
                "continuousBilling": True,
                "accessible": True,
                "tip": "",
                "evidenceLevel": "A",
            }
        ],
    }


def test_validate_sample_network_passes(sample_data):
    sample_path = Path("data/beijing/network.json")
    if sample_path.is_file():
        sample_data = json.loads(sample_path.read_text(encoding="utf-8"))
    assert validate_network(sample_data) is None


def test_validate_rejects_unknown_segment_station(sample_data):
    invalid = deepcopy(sample_data)
    invalid["segments"][0]["toStation"] = "missing"

    with pytest.raises(ValueError, match="未知站点引用"):
        validate_network(invalid)


def test_validate_rejects_orphan_station(sample_data):
    invalid = deepcopy(sample_data)
    invalid["stations"].append(
        {"id": "orphan", "name": "孤立", "aliases": [], "schematicX": 3, "schematicY": 0, "exits": []}
    )

    with pytest.raises(ValueError, match="孤立站点"):
        validate_network(invalid)


def test_validate_rejects_nonzero_through_running_walk(sample_data):
    invalid = deepcopy(sample_data)
    invalid["transfers"][0].update({"transferType": "through_running", "walkSec": 1})

    with pytest.raises(ValueError, match="walkSec"):
        validate_network(invalid)


def test_validate_rejects_invalid_segment_accessibility(sample_data):
    invalid = deepcopy(sample_data)
    invalid["segments"][0]["accessible"] = "yes"

    with pytest.raises(ValueError, match="accessible"):
        validate_network(invalid)


def test_validate_rejects_duplicate_segment_ids(sample_data):
    invalid = deepcopy(sample_data)
    invalid["segments"][1]["id"] = invalid["segments"][0]["id"]

    with pytest.raises(ValueError, match="区间 id"):
        validate_network(invalid)


def test_validate_rejects_unknown_transfer_type(sample_data):
    invalid = deepcopy(sample_data)
    invalid["transfers"][0]["transferType"] = "teleport"

    with pytest.raises(ValueError, match="换乘类型"):
        validate_network(invalid)


def test_validate_rejects_invalid_transfer_flags(sample_data):
    invalid = deepcopy(sample_data)
    invalid["transfers"][0]["accessible"] = "sometimes"

    with pytest.raises(ValueError, match="accessible"):
        validate_network(invalid)


def test_validate_rejects_duplicate_transfer_edges(sample_data):
    invalid = deepcopy(sample_data)
    invalid["transfers"].append(deepcopy(invalid["transfers"][0]))

    with pytest.raises(ValueError, match="换乘边重复"):
        validate_network(invalid)


def test_build_sqlite_failure_preserves_previous_release(tmp_path, sample_data):
    database_path = tmp_path / "beijing.sqlite"
    database_path.write_bytes(b"previous-known-good-release")
    invalid = deepcopy(sample_data)
    del invalid["stations"][0]["schematicX"]

    with pytest.raises(KeyError):
        build_sqlite(invalid, database_path)

    assert database_path.read_bytes() == b"previous-known-good-release"


def test_build_release_failure_preserves_database_and_manifest_pair(tmp_path, sample_data):
    release_dir = tmp_path / "releases"
    release_dir.mkdir()
    database_path = release_dir / "beijing.sqlite"
    manifest_path = release_dir / "manifest.json"
    database_path.write_bytes(b"previous-database")
    manifest_path.write_bytes(b"previous-manifest")
    invalid = deepcopy(sample_data)
    del invalid["stations"][0]["schematicX"]

    from tools.data_pipeline.build_db import build_release

    with pytest.raises(KeyError):
        build_release(invalid, database_path, manifest_path)

    assert database_path.read_bytes() == b"previous-database"
    assert manifest_path.read_bytes() == b"previous-manifest"


def test_write_manifest_failure_preserves_previous_manifest(tmp_path, sample_data):
    database_path = tmp_path / "beijing.sqlite"
    database_path.write_bytes(b"database")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_bytes(b"previous-manifest")
    invalid = deepcopy(sample_data)
    invalid["meta"]["generatedAt"] = object()

    with pytest.raises(TypeError):
        write_manifest(invalid, database_path, manifest_path)

    assert manifest_path.read_bytes() == b"previous-manifest"


def test_build_sqlite_and_manifest(tmp_path, sample_data):
    database_path = tmp_path / "beijing.sqlite"
    manifest_path = tmp_path / "manifest.json"

    build_sqlite(sample_data, database_path)
    write_manifest(sample_data, database_path, manifest_path)

    assert database_path.exists()
    with sqlite3.connect(database_path) as connection:
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {"meta", "lines", "stations", "segments", "transfers"} <= table_names
        assert connection.execute("SELECT COUNT(*) FROM lines").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM stations").fetchone()[0] == 3
        assert connection.execute("SELECT COUNT(*) FROM segments").fetchone()[0] == 2
        assert connection.execute(
            "SELECT accessible FROM segments WHERE id = 's1'"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT accessible FROM segments WHERE id = 's2'"
        ).fetchone()[0] is None
        assert connection.execute("SELECT COUNT(*) FROM transfers").fetchone()[0] == 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["database"]["filename"] == database_path.name
    assert manifest["database"]["sizeBytes"] == database_path.stat().st_size
    assert len(manifest["database"]["sha256"]) == 64
