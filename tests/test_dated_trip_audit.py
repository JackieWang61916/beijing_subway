import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from pathlib import Path

import pytest

from tools.data_pipeline import trip_connection_reconstruction as v9
from tools.data_pipeline.dated_trip_audit import audit_dated_trips, audit_file
from tools.data_pipeline.service_day import Departure
from tools.data_pipeline.trip_chains import Chain


@pytest.fixture
def report(tmp_path):
    directory = tmp_path / "v9"
    directory.mkdir()
    db_path = directory / v9.DATABASE
    with closing(sqlite3.connect(db_path)) as db:
        db.executescript(v9.SCHEMA)
        for i in (0, 1):
            events = tuple(
                Departure(idx + 1 + 3 * i, "X", station, "东行", "工作日", minute + i, ("区间车",))
                for idx, (station, minute) in enumerate(zip("甲乙丙", [1437, 1440, 1445]))
            )
            v9.write_chain(db, Chain(events, i + 1, (False, False), frozenset()), {})
        db.commit()
    summary = {"schema": "metromind.trip_connection_reconstruction.v9",
               "artifactSha256": {v9.DATABASE: v9._sha256(db_path)}}
    (directory / "quality_summary.json").write_text(json.dumps(summary), encoding="utf8")
    return directory


@pytest.fixture
def db(report):
    with closing(sqlite3.connect((report / v9.DATABASE).as_uri() + "?mode=ro", uri=True)) as db:
        yield db


@pytest.fixture
def sample():
    path = Path(__file__).resolve().parents[1] / "contracts/golden_tests/dated_trips_v9.json"
    return json.loads(path.read_bytes())


def test_friday_service_continues_on_saturday_without_assuming_an_arrival_is_a_departure(db, sample):
    result = audit_dated_trips(db, sample)
    assert result["sourceKind"] == "dev_sample"
    assert result["matchedCount"] == 1
    assert result["results"][0]["eventIds"] == [1, 2, 3]
    assert result["results"][0]["departureAnchors"] == 2
    assert result["results"][0]["serviceDate"] == "2026-12-11"
    assert result["results"][0]["status"] == "consistent_pending_review"
    assert result["routingEligible"] is False and result["verifiedPhysicalTripCount"] == 0
    assert db.execute("SELECT count(*) FROM connections WHERE arrival_minute IS NOT NULL").fetchone()[0] == 0


def test_service_date_is_part_of_identity_and_does_not_default_to_today(db, sample):
    another = json.loads(json.dumps(sample["trips"][0]).replace("2026-12-11", "2026-12-18")
                         .replace("2026-12-12", "2026-12-19"))
    sample["trips"].append(another)
    assert audit_dated_trips(db, sample)["matchedCount"] == 2
    another["serviceDate"] = "2026-12-19"
    with pytest.raises(ValueError, match="服务日"):
        audit_dated_trips(db, sample)


@pytest.mark.parametrize("conflict", ["duplicate_trip", "duplicate_chain"])
def test_dated_claims_reject_both_sides_of_a_conflict(db, sample, conflict):
    second = deepcopy(sample["trips"][0])
    if conflict == "duplicate_chain":
        second["operatorTripId"] = "DEV-B"
    sample["trips"].append(second)
    result = audit_dated_trips(db, sample)
    assert result["matchedCount"] == 0
    assert {r["status"] for r in result["results"]} == {conflict}
    assert all("chainKey" not in r for r in result["results"])


@pytest.mark.parametrize("change", ["wrong_group", "jump_train", "skip_stop", "reversed_direction"])
def test_no_nearest_departure_no_station_hopping_no_other_day(db, sample, change):
    trip = sample["trips"][0]
    if change == "wrong_group":
        trip["dateGroup"] = "双休日"
    elif change == "jump_train":
        trip["stops"][1]["departure"] = "2026-12-12T00:01:05+08:00"
    elif change == "skip_stop":
        trip["stops"].pop(1)
        trip["stops"][-1]["departure"] = "2026-12-12T00:05:05+08:00"
    else:
        trip["direction"] = "西行"
    assert audit_dated_trips(db, sample)["matchedCount"] == 0


@pytest.mark.parametrize("kind", ["clock", "time_zone", "virtual_id", "no_id", "only_one_anchor"])
def test_invalid_real_run_evidence_is_not_admitted(db, sample, kind):
    trip = sample["trips"][0]
    if kind == "clock":
        trip["stops"][1]["arrival"] = "2026-12-11T23:56:00+08:00"
    elif kind == "time_zone":
        trip["stops"][0]["departure"] = "2026-12-11T23:57:00"
    elif kind == "virtual_id":
        sample["source"]["kind"] = "community_virtual_schedule"
    elif kind == "no_id":
        trip["operatorTripId"] = "  "
    else:
        trip["stops"].pop(1)
    with pytest.raises(ValueError):
        audit_dated_trips(db, sample)


def test_external_check_is_read_only_and_checks_the_candidate_db_hash(report, sample, tmp_path):
    source = tmp_path / "trips.json"
    source.write_text(json.dumps(sample), encoding="utf8")
    before = {p.name: v9._sha256(p) for p in report.iterdir()}
    result = audit_file(report, source)
    assert result["matchedCount"] == 1 and result["inputSha256"] == v9._sha256(source)
    assert {p.name: v9._sha256(p) for p in report.iterdir()} == before
    with (report / v9.DATABASE).open("ab") as stream:
        stream.write(b"drift")
    with pytest.raises(ValueError, match="SHA-256"):
        audit_file(report, source)


def test_noncanonical_date_cannot_evade_duplicate_claim_checks(db, sample):
    second = deepcopy(sample["trips"][0])
    second["serviceDate"] = "20261211"
    sample["trips"].append(second)
    with pytest.raises(ValueError, match="服务日"):
        audit_dated_trips(db, sample)


def test_two_date_groups_cannot_claim_the_same_service_day_and_line(db, sample):
    second = deepcopy(sample["trips"][0])
    second["dateGroup"] = "双休日"
    sample["trips"].append(second)
    with pytest.raises(ValueError, match="不同日期组"):
        audit_dated_trips(db, sample)


def test_arrival_only_end_does_not_match_a_different_terminal(db, sample):
    trip = sample["trips"][0]
    trip["stops"][-1]["station"] = "丁"
    assert audit_dated_trips(db, sample)["matchedCount"] == 0


def test_arrival_only_end_cannot_identify_an_intermediate_station(report, sample):
    with closing(sqlite3.connect(report / v9.DATABASE)) as db:
        db.execute("UPDATE chains SET event_count = 4 WHERE chain_key='v9-candidate-1'")
        db.execute("INSERT INTO events VALUES (7, 'v9-candidate-1', 3, '丁', 1450, "
                   "'scheduled_departure', 'explicit')")
        db.execute("INSERT INTO connections (chain_key,position,origin_event_id,destination_event_id,"
                   "departure_delta_sec,alternative_if_order_relaxed) VALUES ('v9-candidate-1',2,3,7,300,0)")
        assert audit_dated_trips(db, sample)["matchedCount"] == 0


def test_duplicate_station_clocks_across_signatures_are_not_broken_by_chain_id(report, sample):
    with closing(sqlite3.connect(report / v9.DATABASE)) as editable:
        other = tuple(
            Departure(idx + 7, "X", station, "东行", "工作日", minute, ("全程车",))
            for idx, (station, minute) in enumerate(zip("甲乙丙", [1437, 1440, 1445]))
        )
        v9.write_chain(editable, Chain(other, 1, (False, False), frozenset()), {})
        assert audit_dated_trips(editable, sample)["results"][0]["status"] == "ambiguous"
