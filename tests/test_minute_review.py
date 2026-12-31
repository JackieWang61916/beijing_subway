"""Reviewed public departure minutes must not change service scope or create new runs."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import pytest

from tools.data_pipeline.departure_review import network_view as earlier_view
from tools.data_pipeline.minute_review import (
    ASSET,
    REPORTS,
    WORK,
    align_departures,
    apply_minutes,
    review_loop,
    update_connections,
)
from tools.data_pipeline.p0_refresh import digest, encode, rows
from tools.data_pipeline.p0_evidence import service_departures

ASSETS = Path("apps/mobile/assets")


def test_rank_including_intersecting_minutes_requires_two_confirmed_readings():
    # 16:04 occurs on both charts, but belongs to a different departure.
    events = [(964, 51, ["全程车"]), (965, 52, ["全程车"]), (969, 53, ["全程车"])]
    old = [(m, roles) for m, _, roles in events]
    new = [(963, ["全程车"]), (964, ["全程车"]), (969, ["全程车"])]
    readings = [[51, 963], [52, 964]]
    decisions = align_departures(events, old, new, [52], readings)
    assert [(r["firstEventId"], r["posted"], r["flagged"]) for r in decisions] == [
        (51, 963, False),
        (52, 964, True),
    ]
    for bad in (readings[:1], readings[::-1], [[51, 964], [52, 964]], readings + readings[:1]):
        with pytest.raises(ValueError):
            align_departures(events, old, new, [52], bad)
    for invalid in (new[1:], new[::-1], [new[1], *new[1:]], [(963, ["短交路"]), *new[1:]]):
        with pytest.raises(ValueError):
            align_departures(events, old, invalid, [52], readings)
    with pytest.raises(ValueError):
        align_departures(events, old, new, [51], readings)


def test_summary_conflict_cannot_be_silently_lifted():
    events = [(334, 41, ["全程车"]), (1361, 42, ["全程车"]), (1434, 43, ["霍营回库车"])]
    raw = [(m, role) for m, _, role in events]
    posted = [(335, ["全程车"]), (1362, ["全程车"]), (1435, ["霍营回库车"])]
    checks = [[41, 335], [42, 1362], [43, 1435]]
    args = (events, raw, posted, [41, 42, 43], checks)
    summary = {41: ("first", 334), 42: ("full_last", 1361), 43: ("short_last", 1434)}
    assert [r["disposition"] for r in align_departures(*args, summary)] == [
        "hold_first",
        "hold_full_last",
        "hold_short_last",
    ]
    assert all(
        r["disposition"] == "use_departure"
        for r in align_departures(
            *args, {41: ("first", 335), 42: ("full_last", 1362), 43: ("short_last", 1435)}
        )
    )
    with pytest.raises(ValueError):
        align_departures(*args, {41: ("first", 333)})


@pytest.fixture(scope="module")
def previous():
    if not (ASSETS / "network_timetable.json").is_file():
        pytest.skip("requires the archived candidate timetable")
    return earlier_view(ASSETS)


@pytest.fixture(scope="module")
def ref(previous):
    return json.loads(
        (WORK / ASSET).read_bytes() if (WORK / ASSET).is_file() else (ASSETS / ASSET).read_bytes()
    )


def test_corrected_boardings_exactly_match_the_event_list(previous, ref):
    before = service_departures(previous)
    table = apply_minutes(previous, ref)
    after = service_departures(table)
    assert set(before) == set(after)
    real = {}
    for key, values in before.items():
        removed = {243119} if key == ("L4-DX:code:467", "南行", "工作日") else set()
        assert set(values) - removed == set(after[key])
        for eid, value in values.items():
            if eid in removed:
                assert value == 1266
                continue
            if after[key][eid] != value:
                real[key[0], eid] = value, after[key][eid]
    assert len(real) == 28
    assert real == {
        (s["node"], e["firstEventId"]): (e["previous"], e["posted"])
        for s in ref["stations"]
        for e in s["decisions"]
        if e["disposition"] == "use_departure"
    }
    assert sorted(real[n, i] for n, i in real if i in (241528, 241529)) == [(964, 963), (965, 964)]
    assert sum(len(q["firstEventIds"]) for q in table["boardingGaps"] if q["lineId"] == "L13") == 6
    assert sum(len(q["firstEventIds"]) for q in table["boardingGaps"]) == 250
    assert all(
        q["status"] == "match"
        for q in table["boundaryReferences"]
        if (q["node"], q["direction"]) in {("L2:code:201", "内环"), ("CP:code:9419", "进城")}
    )
    for k in ("walks", "withheldDetails", "boardingDisputes"):
        assert table[k] == previous[k]
    assert table["productionPromotionAllowed"] is False and table["routingEligible"] is False
    assert before == service_departures(previous)
    assert sum(len(r["firstEventIds"]) for r in previous["boardingGaps"]) == 33


def test_both_sides_of_two_loop_copies_and_all_transfers(previous, ref):
    after = apply_minutes(previous, ref)
    assert len(review_loop(after)) == 645
    assert len(after["throughServices"]) == 18
    assert after["withheldThroughServices"] == []
    gained = {
        r["firstEventId"]: r["nextEventId"]
        for r in after["throughServices"]
        if r["firstEventId"] in (369912, 369918, 369922)
    }
    assert gained == {369912: 27309, 369918: 27317, 369922: 27322}
    stale = deepcopy(after)
    route = next(
        r for p in stale["patterns"] if p["lineId"] == "L2" for r in p["runs"] if r[1] == 219617
    )
    route[2 + 18 + 8] += 1
    with pytest.raises(ValueError):
        review_loop(stale)
    with pytest.raises(ValueError):
        update_connections(previous, ref["connections"])


def test_reference_is_atomic_and_bound_to_original_events(previous, ref):
    def invalid():
        return deepcopy(ref)

    for key, value in (
        ("productionPromotionAllowed", True),
        ("operatorTripId", "x"),
        ("serviceMonth", "2026-12"),
    ):
        with pytest.raises(ValueError):
            apply_minutes(previous, {**ref, key: value})
    alt = invalid()
    alt["stations"][0]["decisions"][0]["posted"] += 1
    with pytest.raises(ValueError):
        apply_minutes(previous, alt)
    with pytest.raises(ValueError):
        apply_minutes(apply_minutes(previous, ref), ref)
    with pytest.raises(ValueError):
        apply_minutes({**previous, "withheldThroughServices": []}, ref)


def test_full_replay_uses_archived_operator_and_upstream_bytes(previous, ref):
    if not (WORK / "sources/images/1527.jpg").is_file():
        pytest.skip("requires local source receipts")
    from tools.data_pipeline.minute_sources import build, verify_public

    data = build(WORK, previous)
    assert encode(data["reference"]) == encode(ref)
    assert data["totals"]["used"] == 28
    assert data["totals"]["held"] == 6
    assert len(data["receipts"]) >= 700
    assert len(data["panels"]) == 250
    assert sum(p["provider"] == "bjsubway" for p in data["panels"]) == 232
    assert len(data["seams"]) == 645
    assert len(data["through"]) == 18
    assert {r["lineId"] for r in data["stations"]} == {
        "CP",
        "L1-BT",
        "L2",
        "L4-DX",
        "L6",
        "L9",
        "L13",
        "L15",
        "L16",
        "YZ",
    }
    verify_public(REPORTS)


def test_public_proofs_cover_33_and_mandatory_companion_without_raw_schedules():
    from tools.data_pipeline.minute_sources import verify_public

    verify_public(REPORTS)
    changes = rows(REPORTS / "decisions.jsonl")
    assert Counter(r["disposition"] for r in changes) == {
        "use_departure": 28,
        "hold_first": 2,
        "hold_full_last": 2,
        "hold_short_last": 2,
    }
    assert sum(r["flagged"] for r in changes) == 33
    assert [r["firstEventId"] for r in changes if not r["flagged"]] == [241528]
    assert all(r["serviceMonth"] is None and not r["physicalTripConfirmed"] for r in changes)
    assert len({(r["node"], r["firstEventId"]) for r in changes}) == len(changes)
    assert all(r["imageSha256"] and r["peerSha256"] and r["adjacentKeys"] for r in changes)
    assert all("schedule" not in r and "runs" not in r for r in rows(REPORTS / "panels.jsonl"))


def test_sqlite_bundle_and_installation_have_identical_minutes(tmp_path, previous, ref):
    import sqlite3
    from contextlib import closing
    from tools.data_pipeline.p0_bundle import release
    from tools.data_pipeline.sync_p0_bundle import sync
    from tools.data_pipeline.p0_all_pairs import load_schedules
    from tools.data_pipeline.minute_review import PIN

    def asset(name):
        return json.loads((ASSETS / name).read_bytes())

    target = tmp_path / "reviewed"
    params = dict(
        loop_reference=asset("line10_loop_reference.json"),
        transfer_reference=asset("network_transfer_reference.json"),
        departure_reference=asset("line13_airport_reference.json"),
        minute_reference=ref,
    )
    audit = release(ASSETS, target, asset("line9_weekend_reference.json"), **params)
    assert audit["minuteReference"]["correctedBoardings"] == 28
    assert audit["minuteReference"]["retainedWarnings"] == 6
    assert audit["minuteReference"]["additionalCautions"] == 244
    with closing(sqlite3.connect(target / "sqlite/beijing.sqlite")) as db:
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
        assert json.loads(db.execute("SELECT payload_json FROM minute_reference").fetchone()[0]) == ref
        assert db.execute("SELECT count(*) FROM transfers WHERE walk_sec IS NULL").fetchone() == (4,)
        assert db.execute("SELECT value FROM meta WHERE key='minuteReferenceSha256'").fetchone() == (
            PIN,
        )
    dest = tmp_path / "installed"
    assert sync(target, dest) == 8
    assert digest(dest / ASSET) == PIN
    actual, sources = load_schedules(dest)
    assert sources[ASSET] == PIN and actual == apply_minutes(previous, ref)
    (target / "assets" / ASSET).write_bytes(b"{}")
    with pytest.raises(ValueError):
        sync(target, dest)
    assert digest(dest / ASSET) == PIN


def test_unsupported_last_leg_is_withheld_without_retiming_other_events(previous, ref):
    from tools.data_pipeline.minute_review import restrict_turnback

    table = restrict_turnback(previous, ref["turnback"])

    def trace(doc):
        return [(p, r) for p in doc["patterns"] for r in p["runs"] if r[0] == 243119]

    ((before, old),) = trace(previous)
    ((after, current),) = trace(table)
    assert after["routeNames"] == ["公益西桥回库车"]
    assert after["nodes"] == before["nodes"][:-1] and after["nodes"][-1] == "L4-DX:code:467"
    assert current == old[:-1] and current[-1] == 1266
    assert after["weekdays"] == [1, 2, 3, 4, 5]
    assert all(len(p["runs"]) for p in table["patterns"])
    for bad in [
        dict(firstEventId=243115),
        dict(dateGroup="双休日"),
        dict(lastBoardableNode="L4-DX:code:467"),
    ]:
        with pytest.raises(ValueError):
            restrict_turnback(previous, {**ref["turnback"], **bad})
    with pytest.raises(ValueError):
        restrict_turnback(table, ref["turnback"])


def test_additional_guard_applies_only_to_precise_boardings(previous, ref):
    from tools.data_pipeline.p0_evidence import validate_gaps

    table = apply_minutes(previous, ref)
    validate_gaps(table, table["boardingGaps"])
    extra = ref["additionalCautions"]
    assert len(extra) == 13
    assert Counter(q["lineId"] for q in extra) == {"L4-DX": 4, "L6": 3, "L7": 1, "L14": 1, "L15": 4}
    assert sum(len(q["firstEventIds"]) for q in extra) == 244
    assert all(q["retimed"] is False and q["sourceKey"] and q["eventMinutesSha256"] for q in extra)
    assert all(243119 not in q["firstEventIds"] for q in extra)
    assert len({(q["node"], n) for q in extra for n in q["firstEventIds"]}) == 244


def test_public_minute_contract_examples_and_turnback_markers():
    import jsonschema

    schema = json.loads(Path("contracts/schemas/network_minute_reference.schema.json").read_bytes())
    jsonschema.Draft202012Validator.check_schema(schema)
    golden = json.loads(Path("contracts/golden_tests/network_minute_review.json").read_bytes())
    assert {r["day"] for r in golden} == {1, 5, 6, 7}
    assert {r["from"] for r in golden} >= {
        "昌平西山口",
        "西直门",
        "北京站",
        "天宫院",
        "公益西桥",
        "黄村西大街",
        "丰台科技园",
    }
    assert any(r.get("warning") and r.get("avoidDisputed") is not True for r in golden)
    assert any(r.get("avoidDisputed") for r in golden)
    assert any(r.get("reachable") is False for r in golden)
    observations = rows(REPORTS / "line4_observations.jsonl")
    sources = rows(REPORTS / "line4_receipts.jsonl")
    assert len(observations) == len(sources) == 25
    assert Counter(r["marker"] for r in observations) == {"purple": 21, "green": 2, "no_departure": 2}
    for i, (o, r) in enumerate(zip(observations, sources, strict=True), 1):
        assert o["imageSha256"] == r["sha256"] and o["url"] == r["url"] and i == o["ordinal"]
    assert observations[-2]["station"] == "公益西桥" and observations[-2]["minute"] == 1266


def test_schema_rejects_seconds_or_a_confirmed_physical_train(previous, ref):
    import jsonschema

    schema = json.loads(Path("contracts/schemas/network_minute_reference.schema.json").read_bytes())
    validate = jsonschema.Draft202012Validator(schema)
    validate.validate(ref)
    for key, val in (
        ("operatorTripId", "243119"),
        ("timePrecision", "second"),
        ("physicalTripIdentity", "proven"),
        ("serviceMonth", "2026-12"),
        ("routingEligible", True),
        ("walkingSecondsConfirmed", True),
    ):
        assert not validate.is_valid({**ref, key: val})
    assert not validate.is_valid({**ref, "additionalCautions": ref["additionalCautions"][:-1]})


def test_audit_refuses_a_partial_or_mixed_transfer_companion(previous, ref, tmp_path):
    import shutil
    from tools.data_pipeline.minute_review import network_view
    from tools.data_pipeline.transfer_profile import ASSET as WALK

    for name in (
        "network_timetable.json",
        "line9_weekend_reference.json",
        "line10_loop_reference.json",
        "line13_airport_reference.json",
        ASSET,
    ):
        shutil.copyfile(ASSETS / name, tmp_path / name)
    with pytest.raises(ValueError, match="换乘"):
        network_view(tmp_path)
    (tmp_path / WALK).write_bytes(b"{}")
    with pytest.raises(ValueError, match="换乘"):
        network_view(tmp_path)
    shutil.copyfile(ASSETS / WALK, tmp_path / WALK)
    assert network_view(tmp_path) == apply_minutes(previous, ref)
