import hashlib
import json
import pytest

from tools.data_pipeline.source_manifest import build_source_manifest


def test_build_source_manifest_records_hash_and_provenance(tmp_path):
    (tmp_path / "README.md").write_text("Archive instructions", encoding="utf-8")
    source_dir = tmp_path / "beijing_open_data" / "rail_stations"
    source_dir.mkdir(parents=True)
    payload = b"station_id,station_name\nBJ001,Apple Park\n"
    (source_dir / "stations.csv").write_bytes(payload)
    (source_dir / "source.json").write_text(
        json.dumps(
            {
                "source_id": "beijing_open_rail_stations",
                "source_url": "https://data.example.test/stations",
                "provider": "Beijing Transport Commission",
                "collected_at": "2026-12-06T12:00:00+08:00",
                "license_status": "open_with_attribution",
                "version": "2026-08-06",
            }
        ),
        encoding="utf-8",
    )

    output = tmp_path / "source-manifest.json"
    manifest = build_source_manifest(tmp_path, output)

    artifact = manifest["artifacts"][0]
    assert artifact["path"] == "beijing_open_data/rail_stations/stations.csv"
    assert artifact["sizeBytes"] == len(payload)
    assert artifact["sha256"] == hashlib.sha256(payload).hexdigest()
    assert artifact["sourceId"] == "beijing_open_rail_stations"
    assert artifact["sourceUrl"] == "https://data.example.test/stations"
    assert json.loads(output.read_text(encoding="utf-8")) == manifest


def test_build_source_manifest_rejects_raw_file_without_source_metadata(tmp_path):
    source_dir = tmp_path / "untracked"
    source_dir.mkdir()
    (source_dir / "raw.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    with pytest.raises(ValueError, match="source.json"):
        build_source_manifest(tmp_path, tmp_path / "manifest.json")


def test_build_source_manifest_uses_nearest_source_metadata(tmp_path):
    parent = tmp_path / "official"
    nested = parent / "stations"
    nested.mkdir(parents=True)
    (parent / "source.json").write_text(
        json.dumps(
            {
                "source_id": "official_rail_data",
                "source_url": "https://data.example.test",
                "provider": "Official provider",
                "collected_at": "2026-12-06",
                "license_status": "reviewed",
            }
        ),
        encoding="utf-8",
    )
    (nested / "stations.csv").write_text("id\n1\n", encoding="utf-8")

    manifest = build_source_manifest(tmp_path, tmp_path / "manifest.json")

    assert manifest["artifacts"][0]["sourceId"] == "official_rail_data"


def test_build_source_manifest_is_deterministically_sorted(tmp_path):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    (source_dir / "source.json").write_text(
        json.dumps(
            {
                "source_id": "s",
                "source_url": "https://data.example.test",
                "provider": "p",
                "collected_at": "2026-12-06",
                "license_status": "reviewed",
            }
        ),
        encoding="utf-8",
    )
    (source_dir / "z.csv").write_text("z", encoding="utf-8")
    (source_dir / "a.csv").write_text("a", encoding="utf-8")

    manifest = build_source_manifest(tmp_path, tmp_path / "manifest.json")

    assert [item["path"] for item in manifest["artifacts"]] == [
        "source/a.csv",
        "source/z.csv",
    ]
