from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import pytest

from tools.data_pipeline.minute_review import network_view as previous
from tools.data_pipeline.platform_evidence import (
    ASSET,
    PIN,
    REPORTS,
    WORK,
    apply_evidence,
    reference_walks,
    reviewed_view,
)
from tools.data_pipeline.p0_refresh import rows, digest
from tools.data_pipeline.p0_evidence import service_departures

ASSETS = Path("apps/mobile/assets")
BASE = Path("data/releases/beijing-p0-2026-12-31-minutes/assets")


@pytest.fixture(scope="module")
def frozen():
    if not (BASE / "network_timetable.json").is_file():
        pytest.skip("requires the private December candidate bundle")
    return previous(BASE)


@pytest.fixture(scope="module")
def reference(frozen):
    return json.loads((WORK / ASSET).read_bytes())


def test_guard_changes_only_uncertainty_at_the_same_stop(frozen, reference):
    copy = deepcopy(frozen)
    current = apply_evidence(frozen, reference)
    assert copy == frozen
    assert current["patterns"] == frozen["patterns"]
    assert current["walks"] == frozen["walks"]
    assert current["boardingGaps"] == frozen["boardingGaps"]
    assert current["boardingDisputes"][:4] == frozen["boardingDisputes"]
    guards = current["boardingDisputes"][4:]
    assert {(q["node"], q["firstEventId"], q["dateGroup"]) for q in guards} == {
        ("L15:code:1539", 171185, "工作日"),
        ("L15:code:1539", 171026, "双休日"),
    }
    assert all(
        q["direction"] == "西行" and q["publishedFirst"] == 306 and q["minute"] == 307 for q in guards
    )
    assert current["productionPromotionAllowed"] is False
    assert service_departures(current) == service_departures(frozen)
    assert len(reference["scopes"]) == 4
    assert sum(len(q["events"]) for q in reference["scopes"]) == 192
    for k in ("routingEligible", "productionPromotionAllowed", "walkMeasured", "physicalTripConfirmed"):
        with pytest.raises(ValueError):
            apply_evidence(frozen, {**reference, k: True})
    bad = deepcopy(reference)
    bad["scopes"][0]["events"][0]["candidate"] += 1
    with pytest.raises(ValueError):
        apply_evidence(frozen, bad)
    with pytest.raises(ValueError):
        apply_evidence(current, reference)


def test_explicit_directional_trial_never_mirrors_or_reinterprets_a_zero(frozen, reference):
    after = apply_evidence(frozen, reference)
    trial = reference_walks(after, reference)
    assert len(trial) == len(after["walks"])
    changed = [r for r, b in zip(trial, after["walks"]) if r != b]
    assert len(changed) == 1
    (row,) = changed
    assert (row["fromNode"], row["toNode"], row["kind"]) == (
        "YZ:code:9637",
        "YZ-T1:code:7929",
        "out_of_station",
    )
    assert row["basis"] == "directional_trial" and row["seconds"] is None
    assert {q["toDirection"]: q["seconds"] for q in row["directionEstimates"]} == {
        "东北行": 210,
        "西南行": 180,
    }
    assert sum(r["seconds"] is None for r in after["walks"]) == 4
    assert all(
        r["basis"] == "unknown"
        for r in trial
        if r["fromNode"] in ("FS:code:9543", "YF:code:9237", "YZ-T1:code:7929")
    )
    for edits in (dict(seconds=0), dict(seconds=300), dict(toDirection="进城")):
        bad = deepcopy(reference)
        bad["walkTrial"]["directionEstimates"][0].update(edits)
        with pytest.raises(ValueError):
            reference_walks(after, bad)
    with pytest.raises(ValueError):
        reference_walks({**after, "walks": [w for w in trial if w != row]}, reference)


def test_transfer_and_control_receipts_distinguish_evidence_levels():
    walks = rows(REPORTS / "transfer_directions.jsonl")
    assert len(walks) == 10
    assert Counter(r["estimateSeconds"] for r in walks) == {None: 6, 180: 2, 210: 2}
    assert Counter(r["plannerGapSeconds"] for r in walks) == {158: 1, 68: 1, 300: 8}
    assert all(
        q["seconds"] is None and not q["walkMeasured"] and not q["defaultApplied"] for q in walks
    )
    assert all(q["requiresExit"] == (q["station"] == "荣昌东街") for q in walks)
    assert sum(q["sourceDirection"] == "direct" for q in walks) == 5
    assert all(q["estimateSeconds"] is None for q in walks if q["sourceDirection"] == "reverse_only")
    assert all(q["plannerGapMeaning"] == "elapsed_difference_only" for q in walks)
    assert sum(q["probeCount"] for q in walks) == 92
    rec = rows(REPORTS / "planner_checks.jsonl")
    assert Counter(r["topic"] for r in rec) == {"line15": 256, "walk": 164}
    assert all(q["reach"] is None and not q["timetableProof"] for q in rec)


def test_bundle_cannot_omit_the_clock_or_transfer_companion(frozen, reference, tmp_path):
    from tools.data_pipeline.p0_bundle import release
    from tools.data_pipeline.sync_p0_bundle import sync
    from tools.data_pipeline.p0_all_pairs import load_schedules
    from contextlib import closing
    import sqlite3

    def read(name):
        return json.loads((BASE / (name + ".json")).read_bytes())

    options = dict(
        loop_reference=read("line10_loop_reference"),
        transfer_reference=read("network_transfer_reference"),
        departure_reference=read("line13_airport_reference"),
        minute_reference=read("network_minute_reference"),
        platform_evidence=reference,
    )
    bundle = tmp_path / "new"
    report = release(BASE, bundle, read("line9_weekend_reference"), **options)
    assert report["platformEvidence"]["reviewedBoardings"] == 192
    assert sync(bundle, tmp_path / "installed") == 9
    assert reviewed_view(tmp_path / "installed") == apply_evidence(frozen, reference)
    assert load_schedules(tmp_path / "installed")[1][ASSET] == PIN
    with closing(sqlite3.connect(bundle / "sqlite/beijing.sqlite")) as db:
        stored = db.execute("SELECT payload_json FROM platform_evidence").fetchone()[0]
        assert json.loads(stored) == reference
        assert db.execute("SELECT COUNT(*) FROM transfers WHERE walk_sec IS NULL").fetchone() == (4,)
    for k in ("minute_reference", "transfer_reference", "departure_reference"):
        with pytest.raises(ValueError):
            release(BASE, tmp_path / k, read("line9_weekend_reference"), **{**options, k: None})
    (bundle / "assets" / ASSET).write_bytes(b"{}")
    with pytest.raises(ValueError):
        sync(bundle, tmp_path / "installed")
    assert digest(tmp_path / "installed" / ASSET) == PIN
    (tmp_path / "installed" / "network_minute_reference.json").unlink()
    with pytest.raises(ValueError):
        reviewed_view(tmp_path / "installed")
