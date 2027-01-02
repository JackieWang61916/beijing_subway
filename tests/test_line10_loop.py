"""Operator posters, directed loop joins and the non-production reference view."""

import copy
import json
import sqlite3
from collections import Counter
from pathlib import Path

import pytest

from tools.data_pipeline.line10_loop import (
    ASSET,
    RAW,
    CHECKS,
    inspect_seams,
    line10_view,
    normalize_poster,
)
from tools.data_pipeline.p0_refresh import digest, encode, rows


ASSETS = Path("apps/mobile/assets")


def test_row_wrap_is_local_and_never_creates_a_departure():
    assert normalize_poster("images/1566.jpg", [352, 356, 300, 364]) == [352, 356, 360, 364]
    assert normalize_poster("images/494.jpg", [355, 359, 301, 305, 367]) == [355, 359, 361, 365, 367]
    for key, clocks in (
        ("images/1.jpg", [356, 300, 364]),
        ("images/1566.jpg", [356, 300, 365]),
        ("images/494.jpg", [355, 359, 301, 306, 367]),
        ("images/1165.jpg", [360, 360, 420]),
        ("images/339.jpg", [1237, 1240, 1242, 1248]),
    ):
        with pytest.raises(ValueError):
            normalize_poster(key, clocks)
    assert normalize_poster("images/339.jpg", [1237, 1242, 1240, 1248]) == [1237, 1242, 1248]


def test_line10_does_not_inject_unmatched_extra_numbers():
    assert normalize_poster("images/1165.jpg", [358, 360, 362, 419, 420, 421]) == [358, 362, 419, 421]
    assert normalize_poster("images/1389.jpg", [427, 428, 429]) == [427, 429]
    assert normalize_poster("images/620.jpg", [404, 405, 406]) == [404, 406]
    assert normalize_poster("images/2060.jpg", [364, 371, 377]) == [364, 371, 377]
    assert normalize_poster("images/1.jpg", [360, 420, 428, 1446]) == [360, 420, 428, 1446]


def sample():
    names = {"F": "丰台站", "B": "巴沟", "S": "首经贸"}

    def pattern(route, path, board, runs):
        return dict(
            lineId="L10",
            direction="内环",
            dateGroup="工作日",
            weekdays=[1, 2, 3, 4, 5],
            routeNames=[route],
            nodes=list(path),
            passing=[],
            boardLimit=board,
            runs=runs,
        )

    return names, [
        pattern("宋家庄出库车", "XSFB", 2, [[1, 11, 300, 302, 306, 309], [2, 12, 303, 305, 309, 312]]),
        pattern("巴沟回库车", "FB", 2, [[11, 0, 306, 309], [12, 0, 309, 312]]),
    ]


def test_ordered_seam_can_feed_a_short_train_but_must_stop_at_its_terminal():
    names, patterns = sample()
    names["X"] = "宋家庄"
    links = inspect_seams(patterns, names, list("FBXS"))
    assert [(q["firstEventId"], q["nextEventId"]) for q in links] == [(1, 11), (2, 12)]
    assert all(q["status"] == "inferred" and q["terminal"] == "巴沟" for q in links)


@pytest.mark.parametrize(
    "fault", ["duplicate", "opposite", "date", "tail", "return", "rank", "passing", "gap"]
)
def test_loop_mismatch_fails_closed(fault):
    names, patterns = sample()
    names["X"] = "宋家庄"
    a, b = patterns
    if fault == "duplicate":
        a["runs"][1][1:] = [11, 303, 305, 306, 309]
    elif fault == "opposite":
        b["direction"] = "外环"
    elif fault == "date":
        b["weekdays"] = [6, 7]
        b["dateGroup"] = "双休日"
    elif fault == "tail":
        a["runs"][0][-1] += 1
    elif fault == "return":
        b["runs"][0][1] = 11
    elif fault == "rank":
        a["runs"][0][1], a["runs"][1][1] = 12, 11
        a["runs"][0][-2:], a["runs"][1][-2:] = [309, 312], [306, 309]
    elif fault == "passing":
        b["passing"] = [1]
    elif fault == "gap":
        a["runs"][0][2:4] = [280, 284]
    with pytest.raises(ValueError):
        inspect_seams(patterns, names, list("FBXS"))


@pytest.fixture(scope="module")
def compiled():
    if not (RAW / "sources/images/2060.jpg").exists():
        pytest.skip("local operator archive required")
    from tools.data_pipeline.line10_evidence import compile_review

    table = json.loads((ASSETS / "network_timetable.json").read_bytes())
    graph = json.loads((ASSETS / "beijing_route_candidate.json").read_bytes())
    return table, compile_review(RAW, graph, table)


def test_every_boarding_and_terminal_marker_is_accounted_for(compiled):
    table, result = compiled
    summary = result["summary"]
    assert len(result["stations"]) == 180
    assert len(result["seams"]) == 911
    assert len(result["findings"]) == 7
    assert (summary["printedMinutes"], summary["boardings"]) == (41713, 41708)
    assert summary["printedMarkers"] == 8579
    assert summary["withheldExtraMinutes"] == 5
    assert summary["shortRuns"] == 195
    assert summary["firstMatched"] == 180 and summary["lastMatched"] == 177
    assert summary["fullMinuteAbsent"] == 23 and summary["shortBoundaryConflicts"] == 4
    ref = result["reference"]
    before = encode(table)
    active = line10_view(table, ref)
    assert encode(table) == before
    diffs = [
        (x[0], j, a, b)
        for p, q in zip(table["patterns"], active["patterns"], strict=True)
        for x, y in zip(p["runs"], q["runs"], strict=True)
        for j, (a, b) in enumerate(zip(x, y, strict=True))
        if a != b
    ]
    assert diffs == [(102445, 28, 370, 371)]
    assert not any(w["lineId"] == "L10" for w in active["boardingGaps"])
    assert not active["routingEligible"] and not active["productionPromotionAllowed"]
    assert ref["serviceMonth"] is None and ref["physicalTripIdentity"] == "not_proven"
    assert {(r["firstEventId"], r["candidateTerminal"]) for r in ref["terminalConflicts"]} == {
        (106283, "宋家庄"),
        (106359, "巴沟"),
        (65769, "成寿寺"),
    }
    assert len(active["boardingDisputes"]) == len(table["boardingDisputes"]) + 3
    assert active["boundaryReferences"] == table["boundaryReferences"]


def test_bad_reference_cannot_change_a_day_an_event_or_its_provenance(compiled):
    table, result = compiled

    def attempt(path, value):
        ref = copy.deepcopy(result["reference"])
        item = ref
        for key in path[:-1]:
            item = item[key]
        item[path[-1]] = value
        with pytest.raises(ValueError):
            line10_view(table, ref)

    attempt(["serviceMonth"], "2026-12")
    attempt(["productionPromotionAllowed"], True)
    attempt(["change", "newMinute"], 372)
    attempt(["change", "firstEventId"], 102446)
    attempt(["change", "imageSha256"], "0" * 64)
    attempt(["change", "dateGroup"], "工作日")
    attempt(["terminalConflicts", 0, "firstEventId"], 75310)
    attempt(["terminalConflicts", 0, "candidateTerminal"], "车道沟")
    attempt(["baseTimetableSha256"], "a" * 64)
    attempt(["receiptsSha256"], "short")


def test_public_review_replays_without_redistributing_sources():
    stations = rows(CHECKS / "station_checks.jsonl")
    assert len({(r["node"], r["dateGroup"], r["direction"]) for r in stations}) == 180
    assert Counter(r["scope"] for r in stations) == {"baseline_aligned": 173, "reviewed": 7}
    assert all(r["reviewedSha256"] == r["peerSha256"] for r in stations)
    receipts = {r["key"]: r for r in rows(CHECKS / "receipts.jsonl")}
    assert all(receipts[r["sourceKey"]]["sha256"] == r["imageSha256"] for r in stations)
    assert all(receipts[r["archiveKey"]]["sha256"] == r["octoberSha256"] for r in stations)
    assert len([r for r in stations if r["imageSha256"] == r["octoberSha256"]]) == 83
    joins = rows(CHECKS / "loop_joins.jsonl")
    assert (
        len(joins) == len({r["firstEventId"] for r in joins}) == len({r["nextEventId"] for r in joins}) == 911
    )
    assert all(r["status"] == "inferred" and r["gapMinutes"] > 0 for r in joins)
    assert len(rows(CHECKS / "short_turns.jsonl")) == 195
    summary = json.loads((CHECKS / "summary.json").read_bytes())
    assert summary["receiptsSha256"] == digest(CHECKS / "receipts.jsonl")
    if (ASSETS / ASSET).exists():
        assert summary["referenceSha256"] == digest(ASSETS / ASSET)


def test_package_never_silently_drops_a_reference(tmp_path):
    from tools.data_pipeline.sync_p0_bundle import sync

    folder = tmp_path / "bundle"
    target = tmp_path / "assets"
    target.mkdir()
    folder.mkdir()
    (target / ASSET).write_bytes(b"old")
    (folder / "bundle.json").write_bytes(encode({"files": {}}))
    with pytest.raises(ValueError, match="补充"):
        sync(folder, target)
    assert (target / ASSET).read_bytes() == b"old"


def test_public_queue_keeps_the_seven_decisions_and_disambiguates_conflicts():
    items = [i for i in rows(CHECKS.parent / "network_timetable_review_queue.jsonl") if i["lineId"] == "L10"]
    assert len(set(i["queueId"] for i in items)) == len(items)
    photos = [i for i in items if i["issueType"] == "poster_sequence_difference"]
    assert Counter(i["reviewStatus"] for i in photos) == {
        "candidate_minute": 1,
        "row_wrap_confirmed": 2,
        "extra_print_withheld": 4,
    }
    assert all(not i["currentCandidate"]["retimed"] for i in photos)
    assert all(i["sourceCandidates"][0]["collectedAt"].startswith("2026-12-29") for i in photos)
    assert len([i for i in items if i["issueType"] == "terminal_marker_conflict"]) == 3
    assert len([i for i in items if i["issueType"] == "published_full_minute_absent"]) == 23
    assert len([i for i in items if i["issueType"] == "loop_seam_inference"]) == 4
    assert sum(len(i["eventIds"]) for i in items if i["issueType"] == "loop_seam_inference") == 911
    assert all(i["manualReview"]["physicalTripConfirmed"] is False for i in items)


def test_queue_replays_from_the_exact_research_inputs(compiled):
    from tools.data_pipeline.network_timetable_review_queue import build_queue
    from tools.data_pipeline.line9_weekend import ASSET as WEEKEND

    table, result = compiled
    actual = build_queue(
        table,
        station_reference=json.loads((ASSETS / WEEKEND).read_bytes()),
        loop_reference=result["reference"],
        departure_reference=json.loads((ASSETS / "line13_airport_reference.json").read_bytes()),
        minute_reference=json.loads((ASSETS / "network_minute_reference.json").read_bytes()),
        platform_evidence=json.loads((ASSETS / "platform_evidence.json").read_bytes()),
    )
    public = rows(CHECKS.parent / "network_timetable_review_queue.jsonl")
    assert actual == public


def test_composed_view_matches_sqlite_and_preserves_legacy_clock_bytes(tmp_path, compiled):
    from tools.data_pipeline.line9_weekend import ASSET as WEEKEND
    from tools.data_pipeline.p0_bundle import release
    from tools.data_pipeline.line10_loop import active_view
    from tools.data_pipeline.sync_p0_bundle import sync

    table, result = compiled
    ref = result["reference"]
    weekend = json.loads((ASSETS / WEEKEND).read_bytes())
    bundle = tmp_path / "research"
    release(ASSETS, bundle, weekend, loop_reference=ref)
    assert sync(bundle, tmp_path / "app") == 5
    with sqlite3.connect((bundle / "sqlite/beijing.sqlite").resolve().as_uri() + "?mode=ro", uri=True) as db:
        for table_name, document in [
            ("timetable_package", table),
            ("station_reference", weekend),
            ("loop_reference", ref),
        ]:
            assert (
                json.loads(db.execute(f"SELECT payload_json FROM {table_name} WHERE id=1").fetchone()[0])
                == document
            )
    active = active_view(tmp_path / "app")
    assert active == line10_view(table, ref, station_reference=weekend)
    assert sum(len(g["firstEventIds"]) for g in active["boardingGaps"]) == 438
    assert not any(
        g["lineId"] in {"L9", "L10"} and g["dateGroup"] == "双休日" for g in active["boardingGaps"]
    )
    (bundle / "assets" / ASSET).write_bytes(b"{}")
    with pytest.raises(ValueError, match="校验"):
        sync(bundle, tmp_path / "app")
