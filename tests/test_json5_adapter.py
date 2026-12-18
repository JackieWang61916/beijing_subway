from pathlib import Path

import json
import pytest

from tools.data_pipeline.json5_adapter import (
    build_candidate,
    build_line_candidate,
    discover_line_files,
    main,
    parse_line_json5,
)


def write_manifest(root: Path, *, line_path: str = "data/beijing/line-test.json5") -> Path:
    manifest = {
        "repository": "example/metro-data",
        "repository_url": "https://github.com/example/metro-data",
        "branch": "main",
        "commit_sha": "abc123",
        "commit_url": "https://github.com/example/metro-data/commit/abc123",
        "commit_date": "2026-12-08T00:00:00Z",
        "repository_license": "MIT",
        "license_blob_sha": "license-sha",
        "files": [{"path": line_path, "blob_sha": "line-blob-sha"}],
    }
    path = root / "github_snapshot_manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_parse_line_json5_accepts_json5_and_preserves_semantics(tmp_path: Path):
    line_path = tmp_path / "line-test.json5"
    line_path.write_text(
        """
        // comment and unquoted keys
        {
          name: '测试线',
          color: '#123456',
          aliases: ['Test Line',],
          stations: [
            {name: '甲'},
            {name: '乙', dist: 1250, aliases: ['B',]},
          ],
          loop: true,
          train_routes: { clockwise: { '全程车': {}, }, },
          date_groups: { 工作日: {weekday: [1, 2, 3, 4, 5,],}, },
          timetable: { 甲: { clockwise: { 工作日: {schedule: [{trains: ['05:00',],},],},},},},
        }
        """,
        encoding="utf-8",
    )
    parsed = parse_line_json5(line_path)

    assert parsed["name"] == "测试线"
    assert parsed["stations"][1]["dist"] == 1250
    assert parsed["train_routes"]["clockwise"]["全程车"] == {}
    assert parsed["date_groups"]["工作日"]["weekday"] == [1, 2, 3, 4, 5]


def test_build_line_candidate_preserves_order_distances_and_provenance(tmp_path: Path):
    snapshot = tmp_path / "snapshot"
    line_path = snapshot / "data" / "beijing" / "line-test.json5"
    line_path.parent.mkdir(parents=True)
    line_path.write_text(
        "{name: '测试线', color: '#123456', aliases: ['Test'], stations: [{name: '甲'}, {name: '乙', dist: 1250}], train_routes: {clockwise: {'全程车': {}}}, date_groups: {工作日: {weekday: [1]}}, timetable: {}}",
        encoding="utf-8",
    )
    manifest_path = write_manifest(snapshot)

    candidate = build_line_candidate(line_path, manifest_path)

    assert candidate["lineName"] == "测试线"
    assert candidate["color"] == "#123456"
    assert candidate["aliases"] == ["Test"]
    assert [item["name"] for item in candidate["stations"]] == ["甲", "乙"]
    assert [item["distanceFromPreviousMeters"] for item in candidate["stations"]] == [None, 1250]
    assert candidate["train_routes"]["clockwise"]["全程车"] == {}
    assert candidate["date_groups"]["工作日"]["weekday"] == [1]
    assert candidate["source"]["sourceBlobSha"] == "line-blob-sha"
    assert candidate["source"]["commitSha"] == "abc123"
    assert candidate["source"]["license"] == "MIT"
    assert candidate["source"]["licenseSource"] == "github_snapshot_manifest.json"
    assert candidate["sourceData"].get("loop") is None


def test_discover_and_cli_generate_candidate_without_network(tmp_path: Path):
    snapshot = tmp_path / "snapshot"
    beijing = snapshot / "data" / "beijing"
    beijing.mkdir(parents=True)
    (beijing / "line-test.json5").write_text(
        "{name: '测试线', stations: [{name: '甲'},], train_routes: {}, date_groups: {}, timetable: {},}",
        encoding="utf-8",
    )
    write_manifest(snapshot)
    output = tmp_path / "candidate.json"

    assert discover_line_files(beijing) == [beijing / "line-test.json5"]
    assert main(["--input-dir", str(beijing), "--output", str(output)]) == 0

    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["schema"] == "metromind.github_json5_line_candidates.v1"
    assert artifact["summary"]["lineFileCount"] == 1
    assert artifact["lines"][0]["source"]["commitSha"] == "abc123"
    assert not (tmp_path / "network.json").exists()


def test_build_candidate_rejects_manifest_without_line_binding(tmp_path: Path):
    line_path = tmp_path / "line-test.json5"
    line_path.write_text("{name: '测试线', stations: []}", encoding="utf-8")
    manifest_path = write_manifest(tmp_path, line_path="data/beijing/other.json5")

    with pytest.raises(ValueError, match="manifest"):
        build_candidate([line_path], manifest_path)

