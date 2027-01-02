"""Optional transfer estimates never manufacture a measured walk or open a closed passage."""

import copy
import json
from pathlib import Path

import pytest

from tools.data_pipeline.last_train_reference import reverse_reachability
from tools.data_pipeline.transfer_profile import ASSET, REPORTS, compile_profile, expand_walks, intervals
from tools.data_pipeline.p0_refresh import digest, rows

ASSETS = Path("apps/mobile/assets")


def test_upstream_inclusive_minute_ranges_use_service_dates():
    rules = intervals([dict(date_group="工作日", end="07:20"), dict(date_group="双休日")])
    assert rules == [
        dict(weekdays=[1, 2, 3, 4, 5], startMinute=0, endMinute=441),
        dict(weekdays=[6, 7], startMinute=0, endMinute=2880),
    ]
    for bad in [
        [dict(date_group="节假日")],
        [dict(start="14:00", end="13:00")],
        [dict(start="07:60")],
        [dict(start="09:00"), dict(end="09:00")],
    ]:
        with pytest.raises(ValueError):
            intervals(bad)


def test_service_day_time_windows_and_unknowns_are_kept_separate():
    table = dict(
        patterns=[
            dict(
                nodes=["A", "X"],
                runs=[[1, 0, 530, 539]],
                boardLimit=2,
                weekdays=list(range(1, 8)),
                direction="东",
                passing=[],
            ),
            dict(
                nodes=["Y", "Z"],
                runs=[[2, 0, 541, 547]],
                boardLimit=2,
                weekdays=list(range(1, 8)),
                direction="北",
                passing=[],
            ),
        ],
        walks=[dict(fromNode="X", toNode="Y", seconds=300)],
    )
    groups = [["A"], ["X", "Y"], ["Z"]]
    profile = {
        "entries": [
            dict(
                fromNode="X",
                toNode="Y",
                baseSeconds=300,
                kind="time_limited",
                seconds=60,
                sourceRowId=600,
                intervals=intervals([dict(start="09:00", end="10:00", date_group="工作日")]),
            )
        ]
    }

    def reaches(day, margin=0):
        view = {**table, "walks": expand_walks(table, profile, day)}
        return 2 in reverse_reachability(view, groups, day, [530], margin=margin)[530][0]

    assert reaches(1) and reaches(5)
    assert not reaches(6) and not reaches(7)
    assert not reaches(1, margin=1)
    table["walks"][0]["entryWindows"] = [dict(startMinute=480, endMinute=540)]
    assert not reaches(1)
    table["walks"][0]["seconds"] = None
    with pytest.raises(ValueError):
        expand_walks(table, profile, 1)


def test_estimate_scope_and_reverse_mappings():
    if not (ASSETS / "network_timetable.json").is_file():
        pytest.skip("requires pinned source research inputs")
    table = json.loads((ASSETS / "network_timetable.json").read_bytes())
    graph = json.loads((ASSETS / "beijing_route_candidate.json").read_bytes())
    from tools.data_pipeline.line10_loop import RAW
    from tools.data_pipeline.p0_refresh import ARCHIVE
    from tools.data_pipeline.transfer_profile import PIN, validate_reference

    # A restored package includes the reviewed profile, not the two original GitHub files.
    fresh = RAW / "sources/github/metadata.json5"
    prior = ARCHIVE / "github/metadata.json5"
    if not fresh.exists() and not prior.exists() and (ASSETS / ASSET).is_file():
        assert digest(ASSETS / ASSET) == PIN
        doc = json.loads((ASSETS / ASSET).read_bytes())
        validate_reference(table, doc)
    else:
        doc = compile_profile(graph, table)
        if (ASSETS / ASSET).is_file():
            assert doc == json.loads((ASSETS / ASSET).read_bytes())
    assert len(doc["entries"]) == 14
    assert sum(q["kind"] == "time_limited" for q in doc["entries"]) == 10
    assert all(q["fromNode"] != q["toNode"] for q in doc["entries"])
    before = copy.deepcopy(table["walks"])
    for day in [1, 5, 6, 7]:
        vision = expand_walks(table, doc, day)
        assert [w for w in vision if w["seconds"] is None] == [w for w in before if w["seconds"] is None]

        def find(station):
            return next(w for w in vision if w["fromNode"] == station and w["toNode"].startswith("L22:"))

        assert find("L14:track:红庙")["seconds"] == 150
        assert "directionEstimates" not in find("L14:track:红庙")
        assert (
            find("L14:track:红庙")["entryWindows"]
            == next(w for w in before if w["fromNode"] == "L14:track:红庙")["entryWindows"]
        )
        assert [(q["toDirection"], q["seconds"]) for q in find("L1-BT:code:9706")["directionEstimates"]] == [
            ("西行", 210),
            ("东行", 240),
        ]
        reverse = next(w for w in vision if w["fromNode"] == "L22:code:2233")
        assert [(q["fromDirection"], q["seconds"]) for q in reverse["directionEstimates"]] == [
            ("西行", 210),
            ("东行", 240),
        ]
        assert len(reverse["entryWindows"]) == 2
    assert table["walks"] == before


def test_public_profile_records_the_source_and_default():
    report = json.loads((REPORTS / "summary.json").read_bytes())
    assert report["defaultEnabled"] is False and report["measured"] is False
    assert report["unchangedUnknowns"] == 4 and report["line22DirectedUpdates"] == 4
    assert report["timeLimitedDirectedUpdates"] == 10
    assert len(rows(REPORTS / "transfer_estimates.jsonl")) == 14
    if (ASSETS / ASSET).exists():
        assert report["profileSha256"] == digest(ASSETS / ASSET)


def test_optional_estimates_survive_sqlite_and_preserve_a_frozen_baseline(tmp_path):
    import sqlite3
    from tools.data_pipeline.line10_loop import ASSET as LOOP, RAW
    from tools.data_pipeline.line9_weekend import ASSET as WEEKEND
    from tools.data_pipeline.p0_bundle import release
    from tools.data_pipeline.sync_p0_bundle import sync

    if not (RAW / ASSET).is_file():
        pytest.skip("requires compiled supplements")
    base = json.loads((ASSETS / "network_timetable.json").read_bytes())

    def load(name):
        return json.loads((ASSETS / name).read_bytes())

    profile = json.loads((RAW / ASSET).read_bytes())
    output = tmp_path / "offline"
    release(ASSETS, output, load(WEEKEND), loop_reference=load(LOOP), transfer_reference=profile)
    assert sync(output, tmp_path / "assets") == 6
    with sqlite3.connect((output / "sqlite/beijing.sqlite").resolve().as_uri() + "?mode=ro", uri=True) as db:
        assert json.loads(db.execute("SELECT payload_json FROM timetable_package").fetchone()[0]) == base
        assert json.loads(db.execute("SELECT payload_json FROM transfer_reference").fetchone()[0]) == profile
    from tools.data_pipeline.transfer_profile import validate_reference

    for key, value in [("measured", True), ("defaultEnabled", True), ("entries", [])]:
        with pytest.raises(ValueError):
            validate_reference(base, {**profile, key: value})
    wrong = copy.deepcopy(profile)
    wrong["entries"][0]["seconds"] = 1
    with pytest.raises(ValueError):
        validate_reference(base, wrong)
