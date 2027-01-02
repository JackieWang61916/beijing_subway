"""Cross-check the three products against the same timetable and explicit opt-in only."""

from pathlib import Path
import json

import pytest

from tools.data_pipeline.platform_evidence import ASSET, PIN, REPORTS
from tools.data_pipeline.p0_refresh import rows


def read(name):
    return json.loads((REPORTS / name).read_bytes())


def test_directional_scenario_never_silently_becomes_an_ordinary_profile():
    from tools.data_pipeline.line15_verification import direction_requests, require_direction

    dirs = rows(REPORTS / "transfer_directions.jsonl")
    samples = direction_requests(dirs)
    assert {q["unknown"] for q in samples} >= {60, 300, 900}
    assert {q["day"] for q in samples} == {1, 5, 6, 7}
    row = next(r for r in dirs if r["toDirection"] == "东北行" and r["sourceDirection"] == "direct")
    q = {"unknown": 300, "directionalTrial": True}
    step = {
        "walkBasis": "directional_trial",
        "nodes": [row["fromNode"], row["toNode"]],
        "start": 510,
        "end": 720,
        "sourceRow": 219,
        "buffer": 60,
    }
    ride = {"direction": "东北行", "start": 840, "wait": 60}
    assert require_direction(q, row, step, ride) == (270, 60)
    for mod in (dict(sourceRow=220), dict(walkBasis="unknown"), dict(end=690)):
        with pytest.raises(ValueError):
            require_direction(q, row, {**step, **mod}, ride)
    with pytest.raises(ValueError):
        require_direction(q, row, step, {**ride, "direction": "西南行"})
    with pytest.raises(ValueError):
        require_direction({**q, "directionalTrial": False}, row, step, ride)


def test_previous_controls_and_new_trial_are_certified_separately():
    base, profile, directed = [
        read(n)
        for n in ("all_station_cutoffs.json", "estimated_cutoffs.json", "directional_cutoffs.json")
    ]
    assert base["sourceSha256"] == profile["sourceSha256"] == directed["sourceSha256"]
    assert base["sourceSha256"][ASSET] == PIN
    assert sum(r["checks"] for r in (base, profile, directed)) == 9271680
    assert all(
        r["mismatches"] == 0 and not r["productionPromotionAllowed"] for r in (base, profile, directed)
    )
    assert (
        directed["scenario"] == "directional_trial"
        and not directed["measured"]
        and not directed["defaultEnabled"]
    )
    assert all(item["earlier"] == 0 for item in directed["rows"])
    assert {r["day"] for r in directed["rows"]} == {1, 5, 6, 7}
    assert len(rows(REPORTS / "trial_change_paths.jsonl")) == directed["changedDatePairs"]
    assert all(
        q["sourceRowId"] in (219, 220) and q["walkSeconds"] in (180, 210)
        for q in rows(REPORTS / "trial_change_paths.jsonl")
    )
    assert read("network_summary.json")["platformEvidenceSha256"] == PIN
    assert read("route_quality.json")["differences"] == 0
    assert read("impact.json")["changedDatePairs"] == 0
    assert read("impact.json")["cutoffChecks"] == 7726400
    assert read("impact.json")["directionalTrialChecks"] == 1545280
    golden = json.loads(Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes())
    assert golden["platformEvidenceSha256"] == PIN


def test_all_station_risks_are_replayed_and_optional_walk_never_changes_other_directions():
    r = read("boarding_checks.json")
    assert r["events"] == 192 and r["chains"] == 96
    assert r["stationModeChecks"] == 768 and r["firstBoundaryChecks"] == 8
    assert r["otherStopChecks"] == 384
    assert r["mismatches"] == 0
    assert r["unchangedClock"] and r["morningConflictRetained"]
    p = read("direction_checks.json")
    assert p["mismatches"] == 0 and p["approaches"] == 10 and p["walkMeasured"] is False
    assert p["dateGroups"] == [1, 5, 6, 7] and p["walkAssumptions"] == [
        60,
        120,
        180,
        300,
        480,
        600,
        900,
    ]
    assert p["trialUses"] > 0 and p["reversedTrialUses"] == p["stationaryZeroUses"] == 0
    assert len(rows(REPORTS / "walking_sensitivity.jsonl")) == 560
    assert p["trialChecks"] > 0 and p["independentFrontierChecks"] > 0


def test_offline_comparison_checks_date_direction_path_and_walking_slack():
    from tools.data_pipeline.p0_matrix_report import trial_lookup

    paths = rows(REPORTS / "trial_change_paths.jsonl")
    samples = read("directional_samples.json")
    names = sorted({q[k] for q in paths + samples for k in ("origin", "destination")})

    def slot(q):
        return 4 * (names.index(q["origin"]) * len(names) + names.index(q["destination"])) + [
            1,
            5,
            6,
            7,
        ].index(q["day"])

    labels = len(names) ** 2
    data = dict(
        stations=names,
        index=list(range(labels)),
        profiles=[[0] * 4 for _ in range(labels)],
        walking={slot(q): None for q in samples},
        trial={slot(q): q["after"] for q in paths},
    )
    for q in samples + paths:
        pair, day = divmod(slot(q), 4)
        data["profiles"][pair][day] = q["before"] if "before" in q else q["cutoff"]
    by_slot = trial_lookup(data, samples, paths)
    case = next(
        q
        for q in samples
        if q["origin"] == "同济南路" and q["destination"] == "亦创会展中心" and q["day"] == 1
    )
    assert by_slot[slot(case)] == [210, 30]
    reverse = next(
        q
        for q in samples
        if q["origin"] == case["destination"] and q["destination"] == case["origin"] and q["day"] == 1
    )
    assert by_slot[slot(reverse)] == [None, None]
    for altered in (
        samples[1:],
        samples + [samples[0]],
        [{**r, "applied": True} if r == reverse else r for r in samples],
    ):
        with pytest.raises(ValueError):
            trial_lookup(data, altered, paths)
    for altered in (paths[1:], paths + paths[:1], [{**paths[0], "spareSeconds": -1}] + paths[1:]):
        with pytest.raises(ValueError):
            trial_lookup(data, samples, altered)
