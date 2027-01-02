"""Line 9 checks at the posted-departure boundary. Arrival seconds stay unknown."""

import copy
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from tools.data_pipeline.line9_weekend import (
    CHECKS,
    RAW,
    ASSET,
    compile_reference,
    reference_view,
    validate_station,
)
from tools.data_pipeline.p0_refresh import encode, rows, digest
from tools.data_pipeline.p0_evidence import minute_digest

ASSETS = Path("apps/mobile/assets")


def test_verification_requires_exact_minute_order_and_both_archive_hashes():
    minutes = list(range(300, 1357, 7))
    proof = dict(
        observedSha256=minute_digest(minutes),
        sha256="a" * 64,
        station="甲",
        direction="北行",
        dateGroup="双休日",
        lineId="L9",
    )
    validate_station(proof, minutes, minutes, (300, 1350), "a" * 64, "a" * 64)
    for wrong in (
        minutes[:-1],
        [minutes[0], *minutes],
        minutes[::-1],
        minutes[:4] + [327] + minutes[5:],
    ):
        with pytest.raises(ValueError):
            validate_station(proof, wrong, minutes, (300, 1350), "a" * 64, "a" * 64)
    with pytest.raises(ValueError):
        validate_station(proof, minutes, minutes, (300, 1351), "a" * 64, "a" * 64)
    with pytest.raises(ValueError):
        validate_station(proof, minutes, minutes, (300, 1350), "a" * 64, "b" * 64)


@pytest.fixture(scope="module")
def verified():
    if not (RAW / "sources/getTimeinfos.json").exists():
        pytest.skip("requires the frozen Line 9 source archive")
    base = json.loads((ASSETS / "network_timetable.json").read_bytes())
    graph = json.loads((ASSETS / "beijing_route_candidate.json").read_bytes())
    ref, checks, summary = compile_reference(RAW, graph, base)
    return base, ref, checks, summary


def test_full_double_entry_matches_weekend_schedule_and_preserves_frozen_payload(verified):
    base, ref, checks, summary = verified
    before = hashlib.sha256(encode(base)).hexdigest()
    effective = reference_view(base, ref)
    assert before == ref["baseTimetableSha256"] == hashlib.sha256(encode(base)).hexdigest()
    assert digest(ASSETS / "network_timetable.json") == before
    assert ref["physicalTripIdentity"] == "not_proven"
    assert ref["serviceMonth"] is None and ref["timePrecision"] == "minute"
    assert not ref["productionPromotionAllowed"] and not ref["routingEligible"]
    assert len(checks) == 24
    assert sum(s["count"] for s in checks) == 3624
    assert summary["changedBoardings"] == 1414
    assert summary["excludedPanels"] == 2
    assert summary["changedTerminals"] == 164
    assert summary["unchangedFirstLast"] == 24
    assert len(effective["boardingGaps"]) == 29
    assert sum(len(g["firstEventIds"]) for g in effective["boardingGaps"]) == 439
    assert all(g["dateGroup"] == "工作日" for g in effective["boardingGaps"] if g["lineId"] == "L9")
    assert effective["walks"] == base["walks"] and effective["throughServices"] == base["throughServices"]
    for old, new in zip(base["patterns"], effective["patterns"], strict=True):
        if old["lineId"] != "L9" or old["dateGroup"] != "双休日":
            assert old == new
            continue
        assert new["nodes"] == old["nodes"] and new["weekdays"] == [6, 7]
        assert len(new["runs"]) == 151
        assert all(
            newrow[:2] != oldrow[:2] and newrow[1] == 0
            for newrow, oldrow in zip(new["runs"], old["runs"], strict=True)
        )
        assert all(all(a < b for a, b in zip(r[2:], r[3:])) for r in new["runs"])
        assert all(r[-1] - r[-2] == (2 if new["direction"] == "北行" else 3) for r in new["runs"])
        assert [r[2:] for r in new["runs"][::150]] == [r[2:] for r in old["runs"][::150]]
    assert (ASSETS / ASSET).read_bytes() == encode(ref)


def test_stale_malformed_and_wrong_direction_departures_fail_closed(verified):
    base, ref, _, _ = verified
    for mode in (
        "clock",
        "duplicate",
        "reverse",
        "weekday",
        "terminal",
        "physical",
        "graph",
        "missing",
        "source",
    ):
        copy_ref = copy.deepcopy(ref)
        direction = copy_ref["directions"][0]
        station = direction["stations"][0]
        if mode == "clock":
            station["minutes"][0] += 1
        if mode == "duplicate":
            station["minutes"][1] = station["minutes"][0]
        if mode == "reverse":
            direction["stations"].reverse()
        if mode == "weekday":
            copy_ref["weekdays"] = [5, 6, 7]
        if mode == "terminal":
            direction["terminal"]["offsetMinutes"] = 0
        if mode == "physical":
            copy_ref["physicalTripIdentity"] = "confirmed"
        if mode == "graph":
            copy_ref["baseTimetableSha256"] = "0" * 64
        if mode == "missing":
            copy_ref["directions"].pop()
        if mode == "source":
            station["imageSha256"] = "invalid"
        with pytest.raises(ValueError):
            reference_view(base, copy_ref)


def test_public_directional_reviews_have_one_witness_per_station():
    checks = rows(CHECKS / "station_checks.jsonl")
    assert Counter(r["direction"] for r in checks) == {"北行": 12, "南行": 12}
    assert len({r["node"] for r in checks}) == 13
    assert len({r["sourceKey"] for r in checks}) == 24
    for dr, expected in (("北行", 684), ("南行", 730)):
        end = [q for q in checks if q["direction"] == dr]
        assert sum(r["differentMinutes"] for r in end) == expected
        assert all(r["firstLastMatch"] and r["count"] == 151 for r in end)
        assert all(r["manualSha256"] == r["peerMinutesSha256"] == r["initialReadingSha256"] for r in end)
        assert all(r["imageSha256"] == r["githubImageSha256"] for r in end)
        assert all(not r["secondsEvidence"] and not r["serviceMonthProven"] for r in end)


def test_forward_and_reverse_reports_pin_the_same_weekend_reference(verified):
    from tools.data_pipeline.p0_all_pairs import load_schedules

    base, ref, *_ = verified
    view, signatures = load_schedules(ASSETS)
    assert signatures[ASSET] == digest(ASSETS / ASSET)
    assert signatures["network_timetable.json"] == ref["baseTimetableSha256"]
    from tools.data_pipeline.line10_loop import ASSET as LOOP_ASSET, line10_view

    if (ASSETS / LOOP_ASSET).is_file():
        assert signatures[LOOP_ASSET] == digest(ASSETS / LOOP_ASSET)
        before = line10_view(base, json.loads((ASSETS / LOOP_ASSET).read_bytes()), station_reference=ref)
        from tools.data_pipeline.departure_review import ASSET as DEPARTURES, apply_reference

        if (ASSETS / DEPARTURES).is_file():
            assert signatures[DEPARTURES] == digest(ASSETS / DEPARTURES)
            previous = apply_reference(base, json.loads((ASSETS / DEPARTURES).read_bytes()), before)
            from tools.data_pipeline.minute_review import ASSET as MINUTES, apply_minutes

            if (ASSETS / MINUTES).is_file():
                assert signatures[MINUTES] == digest(ASSETS / MINUTES)
                expected = apply_minutes(previous, json.loads((ASSETS / MINUTES).read_bytes()))
                # Later reviews may revise weekday cross-line rides but must preserve both weekend diagrams.
                def weekend(doc):
                    return [
                        p for p in doc["patterns"] if p["lineId"] == "L9" and p["dateGroup"] == "双休日"
                    ]

                from tools.data_pipeline.platform_evidence import ASSET as PLATFORM, apply_evidence
                if (ASSETS / PLATFORM).is_file():
                    assert signatures[PLATFORM] == digest(ASSETS/PLATFORM)
                    expected=apply_evidence(expected,json.loads((ASSETS/PLATFORM).read_bytes()))
                assert weekend(expected) == weekend(before)
                assert view == expected
            else:
                assert view == previous
        else:
            assert view == before
    else:
        assert view == reference_view(base, ref)


def test_release_matches_reference_while_base_is_byte_identical(verified, tmp_path):
    import sqlite3
    from tools.data_pipeline.line9_weekend import release
    from tools.data_pipeline.sync_p0_bundle import sync
    from tools.data_pipeline.network_timetable_review_queue import build_queue

    base, ref, checks, summary = verified
    output = tmp_path / "publication"
    release(ASSETS, output, ref)
    assert (output / "assets/network_timetable.json").read_bytes() == (
        ASSETS / "network_timetable.json"
    ).read_bytes()
    with sqlite3.connect(output / "sqlite/beijing.sqlite") as db:
        stored = json.loads(db.execute("SELECT payload_json FROM station_reference").fetchone()[0])
        frozen = json.loads(db.execute("SELECT payload_json FROM timetable_package").fetchone()[0])
    assert stored == ref and frozen == base
    assert sync(output, tmp_path / "app") == 4
    assert (tmp_path / "app" / ASSET).read_bytes() == encode(ref)
    (output / "assets" / ASSET).write_bytes(b"{}")
    with pytest.raises(ValueError):
        sync(output, tmp_path / "app")
    assert (tmp_path / "app" / ASSET).read_bytes() == encode(ref)
    queue = build_queue(base, station_reference=ref)
    resolved = [r for r in queue if r["reviewStatus"] == "verified_weekend_station_minutes"]
    assert len(resolved) == 24
    assert {r["lineId"] for r in resolved} == {"L9"}
    assert all(
        not r["manualReview"]["physicalTripConfirmed"]
        and not r["currentCandidate"]["retimed"]
        and not r["currentCandidate"]["warningAtBoarding"]
        for r in resolved
    )
    assert sum(len(r["eventIds"]) for r in resolved) == 1414
