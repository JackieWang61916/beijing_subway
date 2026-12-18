import json
from pathlib import Path

import pytest

from tools.data_pipeline.candidate_reconciliation import (
    reconcile_candidates,
    write_reconciliation_atomic,
)


def _official(*records):
    return {
        "schema": "metromind.official_station_candidates.v1",
        "source": {"sourceId": "official-source"},
        "lineStationCandidates": list(records),
    }


def _github(*lines):
    return {
        "schema": "metromind.github_line_station_candidates.v1",
        "source": {"repository": "example/repo", "commit": "abc123"},
        "lines": list(lines),
    }


def test_reconciliation_matches_by_line_mapping_and_preserves_records():
    official = _official(
        {
            "lineName": "官方一号线",
            "stationCode": "001",
            "stationName": "中央公园",
            "sourceRowIndex": 7,
            "sourceId": "official-source",
        },
        {
            "lineName": "官方一号线",
            "stationCode": "002",
            "stationName": "官方独有",
            "sourceRowIndex": 8,
            "sourceId": "official-source",
        },
    )
    github = _github(
        {
            "lineFile": "line-x.json5",
            "lineName": "GitHub X",
            "sourceBlobSha": "blob-sha",
            "stations": [
                {"sequenceIndex": 1, "name": "中央公园 (一号线)"},
                {"sequenceIndex": 2, "name": "GitHub独有"},
            ],
        }
    )

    result = reconcile_candidates(
        official,
        github,
        line_aliases={"line-x.json5": ["官方一号线"]},
    )

    line = result["lines"][0]
    assert line["officialCategories"] == ["官方一号线"]
    assert line["count"] == {
        "official": 2,
        "github": 2,
        "matched": 1,
        "officialOnly": 1,
        "githubOnly": 1,
    }
    assert line["matched"][0]["official"]["stationCode"] == "001"
    assert line["matched"][0]["github"]["name"] == "中央公园 (一号线)"
    assert line["matched"][0]["official"]["sourceId"] == "official-source"
    assert line["matched"][0]["githubSource"]["sourceBlobSha"] == "blob-sha"
    assert line["officialOnly"][0]["official"]["stationName"] == "官方独有"
    assert line["githubOnly"][0]["github"]["name"] == "GitHub独有"


def test_duplicate_station_names_are_ambiguous_and_not_physical_matches():
    official = _official(
        {
            "lineName": "官方线",
            "stationCode": "A-1",
            "stationName": "重名站",
            "sourceId": "official-source",
        },
        {
            "lineName": "官方线",
            "stationCode": "A-2",
            "stationName": "重名站",
            "sourceId": "official-source",
        },
    )
    github = _github(
        {
            "lineFile": "line-a.json5",
            "lineName": "A",
            "sourceBlobSha": "sha-a",
            "stations": [{"sequenceIndex": 1, "name": "重名站"}],
        }
    )

    line = reconcile_candidates(
        official,
        github,
        line_aliases={"line-a.json5": ["官方线"]},
    )["lines"][0]

    assert len(line["matched"]) == 1
    assert len(line["officialOnly"]) == 1
    assert line["ambiguousCategories"] == []
    assert any("重名站" in warning["message"] for warning in line["unresolvedWarnings"])
    assert line["matched"][0]["physicalStationId"] is None


def test_unmapped_categories_and_ambiguous_line_mapping_are_reported():
    official = _official(
        {"lineName": "未映射官方线", "stationCode": "1", "stationName": "甲"},
    )
    github = _github(
        {
            "lineFile": "line-a.json5",
            "lineName": "A",
            "stations": [{"sequenceIndex": 1, "name": "甲"}],
        },
        {
            "lineFile": "line-b.json5",
            "lineName": "B",
            "stations": [{"sequenceIndex": 1, "name": "乙"}],
        },
    )

    result = reconcile_candidates(
        official,
        github,
        line_aliases={
            "line-a.json5": ["未映射官方线"],
            "line-b.json5": ["未映射官方线"],
        },
    )

    assert result["ambiguousCategories"] == [
        {
            "category": "未映射官方线",
            "lineFiles": ["line-a.json5", "line-b.json5"],
        }
    ]
    assert result["unresolvedWarnings"]
    assert any(
        warning["code"] == "ambiguous_official_category"
        for warning in result["unresolvedWarnings"]
    )


def test_atomic_writer_replaces_output_with_utf8_json(tmp_path: Path):
    output = tmp_path / "nested" / "reconciliation.json"
    payload = {"stationName": "北京", "count": {"matched": 1}}

    write_reconciliation_atomic(payload, output)

    assert json.loads(output.read_text(encoding="utf-8")) == payload
    assert not list(output.parent.glob(".*.tmp"))


def test_invalid_line_alias_value_is_rejected():
    with pytest.raises(ValueError, match="line alias"):
        reconcile_candidates(
            _official(),
            _github(),
            line_aliases={"line.json5": 1},
        )
