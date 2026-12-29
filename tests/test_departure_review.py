"""Line 13 / Capital Airport source evidence and production-locked clock overlay."""

import copy
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from tools.data_pipeline.departure_review import (
    ASSET,
    REPORTS,
    WORK,
    build_review,
    apply_reference,
    validate_evidence,
    resolve_reading,
)
from tools.data_pipeline.line10_loop import active_view
from tools.data_pipeline.p0_evidence import validate_gaps
from tools.data_pipeline.p0_refresh import digest, encode, rows


ASSETS = Path("apps/mobile/assets")
PREVIOUS = Path("data/releases/beijing-p0-2026-12-29-network/assets")


def test_match_exact_station_ordinal_and_role_without_arithmetic():
    events = [
        (300, 100, "全程车", "乙"),
        (310, 102, "全程车", "乙"),
        (321, 107, "全程车", "乙"),
        (330, 109, "丙回库车", "丙"),
    ]
    poster = [301, 313, 322, 331]
    peer = [(301, ["全程车"]), (313, ["全程车"]), (322, ["全程车"]), (331, ["丙回库车"])]
    boundaries = dict(officialFirst=300, officialFullLast=321, fullTo="乙", short=[("丙", 330)])
    result = resolve_reading(events, poster, peer, boundaries)
    assert [v["disposition"] for v in result] == [
        "hold_first",
        "use_departure",
        "hold_full_last",
        "hold_short_last",
    ]
    assert result[1]["posted"] == 313 and result[1]["firstEventId"] == 102
    for modified in (poster[1:], poster[::-1], [301, 313, 313, 331], [301, 311, 322, 331]):
        with pytest.raises(ValueError):
            resolve_reading(events, modified, peer, boundaries)
    other = copy.deepcopy(peer)
    other[2] = (322, ["丙回库车"])
    with pytest.raises(ValueError):
        resolve_reading(events, poster, other, boundaries)
    with pytest.raises(ValueError):
        resolve_reading(events, poster, peer, {**boundaries, "officialFirst": 299})


@pytest.fixture(scope="module")
def review():
    if not (WORK / "sources/images/514.jpg").exists():
        pytest.skip("requires local official and GitHub snapshots")
    base = json.loads((ASSETS / "network_timetable.json").read_bytes())
    graph = json.loads((ASSETS / "beijing_route_candidate.json").read_bytes())
    return base, build_review(WORK, graph, base)


def test_all_78_proofs_and_411_decisions(review):
    base, report = review
    ref = report["reference"]
    assert len(report["stations"]) == 78
    assert sum(s["boardingCount"] for s in report["stations"]) == 12256
    assert len(report["decisions"]) == 411
    assert Counter(d["disposition"] for d in report["decisions"]) == {
        "hold_first": 2,
        "hold_full_last": 2,
        "hold_short_last": 2,
        "use_departure": 405,
    }
    assert all(s["imageSha256"] and s["historicalImageSha256"] for s in report["stations"])
    assert report["summary"]["matchedTerminalPairs"] == 178
    assert all(not ref[k] for k in ("productionPromotionAllowed", "routingEligible"))
    assert ref["serviceMonth"] is None and ref["operatorTripId"] is None
    assert ref["physicalTripIdentity"] == "not_proven"
    assert ref["baseTimetableSha256"] == hashlib.sha256(encode(base)).hexdigest()
    validate_evidence(report)


def test_405_departures_changed_without_crossing_terminal_or_direction(review):
    table, report = review
    previous = active_view(PREVIOUS)
    raw = encode(previous)
    active = apply_reference(table, report["reference"], previous)
    assert encode(previous) == raw
    assert active["boardingDisputes"] == previous["boardingDisputes"]
    validate_gaps(active, active["boardingGaps"])
    assert sum(len(q["firstEventIds"]) for q in active["boardingGaps"]) == 33
    held = [q for q in active["boardingGaps"] if q["lineId"] in ("L13", "CAE")]
    assert len(held) == 2 and {q["lineId"] for q in held} == {"L13"}
    assert {e for q in held for e in q["firstEventIds"]} == {131323, 131528, 131536, 131186, 131314, 131322}
    changed = Counter()
    for p, q in zip(previous["patterns"], active["patterns"], strict=True):
        assert {k: x for k, x in p.items() if k != "runs"} == {k: x for k, x in q.items() if k != "runs"}
        for a, b in zip(p["runs"], q["runs"], strict=True):
            changed_cols = {i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y}
            if not changed_cols:
                continue
            if p["lineId"] == "CAE":
                assert changed_cols == {3, 4} and p["direction"] == "进城"
                assert b[4] - b[3] == 18
            else:
                assert p["lineId"] == "L13" and p["direction"] == "东行" and changed_cols == {2}
                assert p["nodes"][0] == "L13:code:1321"
            assert all(x < y for x, y in zip(b[2:], b[3:]))
            changed[p["lineId"], p["dateGroup"]] += len(changed_cols)
    assert changed == {
        ("L13", "工作日"): 141,
        ("L13", "双休日"): 128,
        ("CAE", "平常日"): 64,
        ("CAE", "星期五"): 72,
    }


@pytest.mark.parametrize(
    "what",
    [
        "base",
        "role",
        "clock",
        "direction",
        "day",
        "pair",
        "duplicate",
        "boundary",
        "seconds",
        "scope",
        "source",
    ],
)
def test_tampered_evidence_never_applies_an_edit(review, what):
    base, report = review
    ref = copy.deepcopy(report["reference"])
    airport = next(s for s in ref["stations"] if s["lineId"] == "CAE")
    tx = airport["decisions"][0]
    if what == "base":
        ref["baseTimetableSha256"] = "a" * 64
    elif what == "role":
        tx["route"] = "霍营回库车"
    elif what == "clock":
        tx["posted"] += 1
    elif what == "direction":
        airport["direction"] = "出城"
    elif what == "day":
        airport["weekdays"] = [1, 2, 3, 4]
    elif what == "pair":
        airport["decisions"].pop()
    elif what == "duplicate":
        airport["decisions"].append(tx)
    elif what == "boundary":
        next(v for q in ref["stations"] for v in q["decisions"] if v["disposition"] == "hold_first")[
            "disposition"
        ] = "use_departure"
    elif what == "seconds":
        ref["timePrecision"] = "second"
    elif what == "scope":
        ref["serviceMonth"] = "2026-12"
    elif what == "source":
        airport["imageSha256"] = "0" * 64
    with pytest.raises(ValueError):
        apply_reference(base, ref, base)


def test_public_review_counts_require_real_digests():
    records = rows(REPORTS / "event_decisions.jsonl")
    assert len({(r["firstEventId"], r["node"]) for r in records}) == 411
    assert len({r["firstEventId"] for r in records}) == 343
    refs = {r["key"]: r for r in rows(REPORTS / "receipts.jsonl")}
    stations = rows(REPORTS / "station_evidence.jsonl")
    assert len(stations) == 78
    for entry in stations:
        assert refs[entry["sourceKey"]]["sha256"] == entry["imageSha256"]
        assert refs[entry["archiveKey"]]["sha256"] == entry["historicalImageSha256"]
        assert refs[entry["detailKey"]]["sha256"] and refs[entry["stationPage"]]["sha256"]
        assert entry["observedMinutesSha256"] == entry["peerMinutesSha256"]
    summary = json.loads((REPORTS / "summary.json").read_bytes())
    assert digest(REPORTS / "receipts.jsonl") == summary["receiptsSha256"]
    assert summary["used"] == 405 and summary["held"] == 6
    if (ASSETS / ASSET).exists():
        assert digest(ASSETS / ASSET) == summary["referenceSha256"]


def test_seven_assets_and_external_database_have_identical_checked_minutes(review, tmp_path):
    import sqlite3
    from contextlib import closing
    from tools.data_pipeline.p0_bundle import release
    from tools.data_pipeline.sync_p0_bundle import sync
    from tools.data_pipeline.departure_review import network_view
    from tools.data_pipeline.p0_all_pairs import load_schedules

    base, report = review
    read = lambda f: json.loads((PREVIOUS / f).read_bytes())
    publication = tmp_path / "offline"
    check = release(
        PREVIOUS,
        publication,
        read("line9_weekend_reference.json"),
        loop_reference=read("line10_loop_reference.json"),
        transfer_reference=read("network_transfer_reference.json"),
        departure_reference=report["reference"],
    )
    assert check["departureReference"]["correctedBoardings"] == 405
    assert check["departureReference"]["unresolved"] == 6
    assert sync(publication, tmp_path / "mobile") == 7
    assert sync(publication, tmp_path / "mobile") == 0
    with closing(
        sqlite3.connect((publication / "sqlite/beijing.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert (
            json.loads(db.execute("SELECT payload_json FROM departure_reference").fetchone()[0])
            == report["reference"]
        )
        assert json.loads(db.execute("SELECT payload_json FROM timetable_package").fetchone()[0]) == base
    active, sources = load_schedules(tmp_path / "mobile")
    assert sources[ASSET] == digest(tmp_path / "mobile" / ASSET)
    assert (
        network_view(tmp_path / "mobile")
        == active
        == apply_reference(base, report["reference"], active_view(PREVIOUS))
    )
    (publication / "assets" / ASSET).write_bytes(b"{}")
    with pytest.raises(ValueError):
        sync(publication, tmp_path / "mobile")
    assert digest(tmp_path / "mobile" / ASSET) == report["summary"]["referenceSha256"]


def test_queue_ties_411_original_boarding_ids_to_the_final_disposition():
    q = rows(Path("data/sources/network_timetable_review_queue.jsonl"))
    six = [r for r in q if r["lineId"] in ("L13", "CAE") and r["issueType"] == "poster_sequence_difference"]
    assert len(six) == 6
    assert Counter(e["reviewStatus"] for e in six) == {
        "adopted_station_minutes": 4,
        "held_published_boundaries": 2,
    }
    public = rows(REPORTS / "event_decisions.jsonl")
    for item in six:
        c = item["currentCandidate"]
        key = item["sourceCandidates"][0]["key"]
        event = {r["firstEventId"]: r["disposition"] for r in public if r["sourceKey"] == key}
        assert set(item["eventIds"]) == set(event)
        assert set(c["warningEventIds"]) == {
            eid for eid, disposition in event.items() if disposition != "use_departure"
        }
        assert c["appliedBoardings"] == len(event) - len(c["warningEventIds"])
        assert c["warningAtBoarding"] == bool(c["warningEventIds"])
        assert c["retimed"] is False
        assert not item["manualReview"]["serviceMonthProven"]
        assert not item["manualReview"]["terminalArrivalConfirmed"]
        assert len(item["sourceCandidates"]) >= 8


def test_public_results_pair_both_airport_departures_and_never_forge_an_arrival():
    picked = rows(REPORTS / "event_decisions.jsonl")
    airport = Counter(r["firstEventId"] for r in picked if r["lineId"] == "CAE")
    assert set(airport.values()) == {2} and len(airport) == 68
    assert sum(r["lineId"] == "L13" and r["disposition"] == "use_departure" for r in picked) == 269
    assert all(r["frozenRetimed"] is False and len(r["adjacentKeys"]) in (1, 2) for r in picked)
    assert all(r["direction"] == ("进城" if r["lineId"] == "CAE" else "东行") for r in picked)
    assert {r["firstEventId"] for r in picked if r["disposition"] != "use_departure"} == {
        131323,
        131528,
        131536,
        131186,
        131314,
        131322,
    }


def test_schema_rejects_ambiguous_dates_and_validates_the_released_reference():
    schema = json.loads(Path("contracts/schemas/line13_airport_reference.schema.json").read_bytes())
    assert schema["additionalProperties"] is False
    assert schema["properties"]["serviceMonth"] == {"const": None}
    assert schema["properties"]["productionPromotionAllowed"] == {"const": False}
    validator = pytest.importorskip("jsonschema").Draft202012Validator
    validator.check_schema(schema)
    if (ASSETS / ASSET).is_file():
        ref = json.loads((ASSETS / ASSET).read_bytes())
        valid = validator(schema)
        valid.validate(ref)
        invalid = copy.deepcopy(ref)
        invalid["stations"][0]["weekdays"] = [6, 7]
        assert not valid.is_valid(invalid)
        assert not valid.is_valid({**ref, "timePrecision": "second"})


def test_golden_journeys_cover_both_line_scopes_and_first_last_edges():
    cases = json.loads(Path("contracts/golden_tests/line13_airport.json").read_bytes())
    assert {q["day"] for q in cases} == {1, 5, 6, 7}
    assert len(cases) >= 16
    assert {q["from"] for q in cases} >= {
        "西直门",
        "三元桥",
        "3号航站楼",
        "2号航站楼",
        "北新桥",
        "新街口",
        "龙泽",
    }
    assert any(q.get("tightAt") == "西直门" for q in cases)


def test_longze_origin_marker_is_a_separate_provenance_issue():
    seen = rows(REPORTS / "origin_trace.jsonl")
    assert {q["firstEventId"] for q in seen} == {132402, 132258}
    assert len(seen) == 18
    assert Counter(q["marker"] for q in seen) == {"huoying_origin": 4, "no_key": 1, "not_shown": 13}
    assert all(not q["timeChanged"] for q in seen)
    queue = rows(Path("data/sources/network_timetable_review_queue.jsonl"))
    cases = [q for q in queue if q["issueType"] == "missing_train_origin_marker"]
    assert len(cases) == 2
    assert {q["eventIds"][0] for q in cases} == {132402, 132258}
    assert all(
        q["currentCandidate"]["fromMinute"] == 358 and not q["manualReview"]["physicalTripConfirmed"]
        for q in cases
    )
