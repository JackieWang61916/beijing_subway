import json
from copy import deepcopy

import pytest

from tools.data_pipeline.line_coverage import build_line_coverage, main


@pytest.fixture
def inputs():
    roster = {
        "schema": "metromind.beijing_operating_lines.v1",
        "asOf": "2026-12-08",
        "sources": [{"sourceId": "roster-map", "url": "https://example.org/map"}],
        "lines": [
            {
                "id": "line-17",
                "name": "17号线",
                "candidateFile": "line17.json5",
                "mode": "metro",
                "sourceIds": ["roster-map"],
                "sections": [
                    {"name": "北段", "sourceIds": ["roster-map"]},
                    {"name": "中段", "sourceIds": ["roster-map"]},
                ],
            },
            {
                "id": "line-7",
                "name": "7号线",
                "candidateFile": "line7.json5",
                "mode": "metro",
                "sourceIds": ["roster-map"],
            },
        ],
    }
    candidates = {
        "source": {"repository": "example/metro", "commitSha": "commit", "license": "MIT"},
        "lines": [
            {
                "lineFile": "line7.json5",
                "lineName": "7号线",
                "stations": [
                    {"sequenceIndex": 1, "name": "广渠门外"},
                    {"sequenceIndex": 2, "name": "双井"},
                ],
            },
            {
                "lineFile": "line17.json5",
                "lineName": "17号线",
                "sourceBlobSha": "blob17",
                "source": {"sourcePath": "beijing/line17.json5"},
                "stations": [
                    {"sequenceIndex": 1, "name": "望京西", "distanceFromPreviousMeters": None},
                    {
                        "sequenceIndex": 2,
                        "name": "东大桥",
                        "distanceFromPreviousMeters": 1780,
                        "aliases": ["Dongdaqiao"],
                    },
                ],
            },
        ],
    }
    reconciliation = {
        "source": {"official": {"provenance": {"sourceId": "station-registry"}}},
        "lines": [
            {
                "lineFile": "line17.json5",
                "officialCategories": ["17号线", "17号线北段"],
                "matched": [
                    {
                        "comparisonName": "望京西",
                        "official": {"stationName": "望京西（北段）", "stationCode": "217"},
                        "github": {"name": "望京西"},
                    },
                ],
                "officialOnly": [
                    {
                        "comparisonName": "望京西",
                        "official": {"stationName": "望京西", "stationCode": "617"},
                    },
                    {
                        "comparisonName": "某站",
                        "official": {"stationName": "某站", "stationCode": "713"},
                    },
                ],
            },
        ],
    }
    overlay = {
        "asOf": "2026-12-07",
        "sources": [{"sourceId": "operator", "url": "https://example.org/notice"}],
        "events": [
            {
                "eventId": "middle-open",
                "entityType": "line_section",
                "lineName": "17号线",
                "status": "in_service",
                "effectiveFrom": "2025-12-27",
                "sourceIds": ["operator"],
                "stationsInSection": [
                    {"stationName": "东大桥", "status": "in_service"},
                    {"stationName": "广渠门外", "status": "temporarily_not_open"},
                ],
            },
            {
                "eventId": "wangjingxi-open",
                "entityType": "line_station",
                "lineName": "17号线",
                "stationName": "望京西",
                "status": "in_service",
                "effectiveFrom": "2026-01-31",
                "sourceIds": ["operator"],
            },
        ],
    }
    return roster, candidates, reconciliation, overlay


def test_roster_counts_services_once_and_keeps_the_complete_candidate_order(inputs):
    report = build_line_coverage(*inputs)

    assert report["asOf"] == "2026-12-08"
    assert report["summary"]["lineCount"] == 2
    assert report["summary"]["lineSectionCount"] == 3
    assert report["summary"]["candidateStationInstanceCount"] == 4
    assert [line["id"] for line in report["lines"]] == ["line-17", "line-7"]
    line = report["lines"][0]
    assert [section["name"] for section in line["sections"]] == ["北段", "中段"]
    assert [station["name"] for station in line["stations"]] == ["望京西", "东大桥"]
    assert [station["sequenceIndex"] for station in line["stations"]] == [1, 2]
    assert line["stations"][0]["distanceFromPreviousMeters"] is None
    assert line["stations"][1]["distanceFromPreviousMeters"] == 1780
    assert line["stations"][1]["aliases"] == ["Dongdaqiao"]
    assert line["candidateSource"]["commitSha"] == "commit"
    assert line["candidateSource"]["sourceBlobSha"] == "blob17"
    assert line["candidateSource"]["sourcePath"] == "beijing/line17.json5"
    assert line["candidateSource"]["license"] == "MIT"


def test_same_name_official_records_are_preserved_without_selecting_one_code(inputs):
    report = build_line_coverage(*inputs)

    line = report["lines"][0]
    assert line["officialLineEvidence"]["officialCategories"] == ["17号线", "17号线北段"]
    assert [record["stationCode"] for record in line["stations"][0]["officialRecords"]] == [
        "217",
        "617",
    ]
    assert "stationCode" not in line["stations"][0]
    assert line["stations"][1]["officialRecords"] == []
    assert line["officialLineEvidence"]["officialOnlyRecords"][1]["official"]["stationCode"] == "713"


def test_status_evidence_joins_exact_line_station_and_keeps_unplaced_notice(inputs):
    line17, line7 = build_line_coverage(*inputs)["lines"]

    assert line17["stations"][0]["operationalStatus"] == "in_service"
    assert line17["stations"][0]["operationalEvents"][0]["eventId"] == "wangjingxi-open"
    assert line17["stations"][1]["operationalStatus"] == "in_service"
    assert line17["stations"][1]["operationalEvents"][0]["sourceIds"] == ["operator"]
    assert line17["officialOnlyStationNotices"][0]["stationName"] == "广渠门外"
    assert line17["officialOnlyStationNotices"][0]["status"] == "temporarily_not_open"
    assert "sequenceIndex" not in line17["officialOnlyStationNotices"][0]
    assert line7["stations"][0]["operationalStatus"] == "unverified"
    assert line7["stations"][0]["operationalEvents"] == []


def test_future_events_and_a_planned_reopen_do_not_change_current_status(inputs):
    _, _, _, overlay = inputs
    overlay["events"].extend(
        [
            {
                "eventId": "wangjingxi-close",
                "entityType": "line_station",
                "lineName": "17号线",
                "stationName": "望京西",
                "status": "temporarily_closed",
                "effectiveFrom": "2026-02-01",
                "plannedReopenDate": "2026-03-01",
                "sourceIds": ["operator"],
            },
            {
                "eventId": "wangjingxi-future-reopen",
                "entityType": "line_station",
                "lineName": "17号线",
                "stationName": "望京西",
                "status": "in_service",
                "effectiveFrom": "2027-01-01",
                "sourceIds": ["operator"],
            },
        ]
    )

    station = build_line_coverage(*inputs)["lines"][0]["stations"][0]

    assert station["operationalStatus"] == "temporarily_closed"
    assert len(station["operationalEvents"]) == 3


def test_reviewed_name_keeps_candidate_name_and_adds_official_only_registry_match(inputs):
    roster, _, _, _ = inputs
    roster["lines"][0]["stationOverrides"] = [
        {"candidateName": "东大桥", "officialName": "某站", "sourceIds": ["roster-map"]},
    ]

    station = build_line_coverage(*inputs)["lines"][0]["stations"][1]

    assert station["name"] == "东大桥"
    assert station["sequenceIndex"] == 2
    assert station["distanceFromPreviousMeters"] == 1780
    assert station["officialName"] == "某站"
    assert station["nameReviewSourceIds"] == ["roster-map"]
    assert station["officialRecords"] == [{"stationName": "某站", "stationCode": "713"}]


def test_adjacency_notice_keeps_official_only_station_out_of_candidate_order(inputs):
    roster, _, _, _ = inputs
    roster["lines"][0]["stationNotices"] = [
        {"name": "广渠门外", "between": ["望京西", "东大桥"], "sourceIds": ["roster-map"]},
    ]

    line = build_line_coverage(*inputs)["lines"][0]

    assert [station["name"] for station in line["stations"]] == ["望京西", "东大桥"]
    notice = line["officialOnlyStationNotices"][0]
    assert notice["placementEvidence"] == {
        "name": "广渠门外",
        "between": ["望京西", "东大桥"],
        "sourceIds": ["roster-map"],
    }
    assert "sequenceIndex" not in notice
    assert "distanceFromPreviousMeters" not in notice


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "line-17"),
        ("candidateFile", "line17.json5"),
        ("candidateFile", r"other\line7.json5"),
    ],
)
def test_rejects_ambiguous_roster_keys(inputs, field, value):
    roster, _, _, _ = inputs
    roster["lines"][1][field] = value

    with pytest.raises(ValueError, match=field):
        build_line_coverage(*inputs)


@pytest.mark.parametrize(
    ("replacement", "message"),
    [
        ([], "line7.json5"),
        ([{"lineFile": "line17.json5"}], "line17.json5"),
        ([{"lineFile": "line-extra.json5"}], "line-extra.json5"),
    ],
)
def test_rejects_missing_duplicate_or_extra_candidates(inputs, replacement, message):
    _, candidates, _, _ = inputs
    if replacement:
        candidates["lines"].extend(replacement)
    else:
        candidates["lines"].pop(0)

    with pytest.raises(ValueError, match=message):
        build_line_coverage(*inputs)


@pytest.mark.parametrize("stations", [None, [], [{"name": "甲"}], [{"name": "甲"}, {"name": " "}]])
def test_rejects_candidate_line_without_two_valid_station_names(inputs, stations):
    _, candidates, _, _ = inputs
    candidates["lines"][0]["stations"] = stations

    with pytest.raises(ValueError, match=r"line7\.json5"):
        build_line_coverage(*inputs)


def test_cli_writes_unicode_json_and_preserves_existing_output_on_validation_failure(inputs, tmp_path):
    arguments = []
    for option, data in zip(("roster", "candidates", "reconciliation", "overlay"), inputs):
        path = tmp_path / f"{option}.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        arguments.extend([f"--{option}", str(path)])
    output = tmp_path / "nested" / "coverage.json"
    arguments.extend(["--output", str(output)])

    assert main(arguments) == 0
    written = output.read_text(encoding="utf-8")
    assert "望京西" in written
    assert json.loads(written)["summary"]["lineCount"] == 2
    assert list(output.parent.iterdir()) == [output]

    broken_roster = deepcopy(inputs[0])
    broken_roster["lines"].pop()
    (tmp_path / "roster.json").write_text(json.dumps(broken_roster), encoding="utf-8")
    with pytest.raises(SystemExit) as raised:
        main(arguments)

    assert raised.value.code == 2
    assert output.read_text(encoding="utf-8") == written
