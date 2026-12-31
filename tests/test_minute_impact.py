from collections import Counter
import json
from pathlib import Path

import pytest

from tools.data_pipeline.minute_review import ASSET, PIN, REPORTS
from tools.data_pipeline.minute_impact import signed_probes, summarize_checks
from tools.data_pipeline.p0_refresh import rows


def read(name):
    return json.loads((REPORTS / name).read_bytes())


def test_compare_both_directions_at_each_cutoff_not_just_positive_deltas():
    rows_ = [
        dict(origin="甲", destination="乙", day=1, mode="standard", before=788, after=789),
        dict(origin="乙", destination="甲", day=7, mode="cautious", before=910, after=903),
    ]
    checks = signed_probes(rows_)
    assert [(q["minute"], q["avoidDisputed"]) for q in checks] == [(789, False), (910, True)]
    old = [{**p, "reachable": b} for p, b in zip(checks, (False, True))]
    current = [{**p, "reachable": b} for p, b in zip(checks, (True, False))]
    assert summarize_checks(checks, old, current) == (1, 1)
    with pytest.raises(ValueError):
        summarize_checks(checks, old, old)
    with pytest.raises(ValueError):
        signed_probes([{**rows_[0], "after": 788}])


def test_full_report_matches_shipped_clock_and_each_date_pair_once():
    stats = read("network_summary.json")
    cert = read("all_station_cutoffs.json")
    optional = read("estimated_cutoffs.json")
    impact = read("impact.json")
    assert stats["minuteReferenceSha256"] == PIN
    assert stats["throughLinks"] == 18 and stats["withheldThroughLinks"] == 0
    assert stats["directedChecks"] == 5408480
    assert stats["earliestArrivalChecks"] == 800
    assert cert["sourceSha256"] == optional["sourceSha256"]
    assert cert["sourceSha256"][ASSET] == PIN
    assert cert["checks"] + optional["checks"] == impact["cutoffChecks"] == 7726400
    assert cert["mismatches"] == optional["mismatches"] == 0
    assert len(cert["rows"]) == 16 and len(optional["rows"]) == 4
    assert impact["baseCutoffsCompared"] == 772640 and impact["productionPromotionAllowed"] is False
    assert (
        impact["activeWarnings"] == 250
        and impact["retainedOriginalWarnings"] == 6
        and impact["unknownTransfers"] == 4
    )
    assert all(
        sum(stats.values()) == 193160
        for by_day in impact["cutoffChanges"].values()
        for stats in by_day.values()
    )
    assert read("route_quality.json")["profilesCompared"] == 2632
    assert read("route_quality.json")["differences"] == 0
    matrix = json.loads(Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes())
    assert matrix["minuteReferenceSha256"] == PIN


def test_replayed_paths_and_fresh_official_probes():
    evidence = rows(REPORTS / "official_checks.jsonl")
    assert len(evidence) == 31 and sum(x["requests"] for x in evidence) == 114
    assert all(not x["knownReach"] and x["distinctPlans"] == 1 for x in evidence)
    assert len(rows(REPORTS / "route_receipts.jsonl")) == 114
    impact = read("impact.json")
    diff = rows(REPORTS / "default_cutoff_changes.jsonl")
    trips = rows(REPORTS / "default_change_paths.jsonl")
    replay = read("change_replay.json")
    assert len(diff) == len(trips) == impact["changedDatePairs"]
    assert len({(q["origin"], q["destination"]) for q in diff}) == impact["changedOD"]
    assert replay["checks"] == impact["allModeDeltas"] * 2
    assert replay["newOnly"] + replay["previousOnly"] == impact["allModeDeltas"]
    assert all(q["firstEventIds"] and q["delta"] for q in trips)
    assert Counter(r["day"] for r in diff) == Counter(r["day"] for r in trips)
    assert all(
        r["checks"] and r["mismatches"] == 0 for r in rows(REPORTS / "direct_departure_checks.jsonl")
    )


def test_walk_lookup_is_anchored_to_immutable_all_pair_results():
    from tools.data_pipeline.p0_matrix_report import walk_lookup

    series = rows(REPORTS / "walking_sensitivity.jsonl")
    idx = {s for r in series for s in (r["from"], r["to"])}
    names = sorted(idx)
    data = dict(stations=names, index=[0] * len(names) ** 2, profiles=[[100] * 16])
    clean = [dict(r, cutoff=100) for r in series]
    assert len(walk_lookup(data, clean)) == 40
    for bad in (
        clean[:-1],
        clean + clean[:1],
        [dict(clean[0], cutoff=1), *clean[1:]],
        [dict(clean[0], seconds=60), *clean[1:]],
    ):
        with pytest.raises(ValueError):
            walk_lookup(data, bad)


def test_a_caution_delta_requires_a_newly_excluded_boarding_and_the_strict_mode():
    from tools.data_pipeline.minute_impact import excluded_boarding

    row = dict(node="L6:code:659", firstEventId=303845, minute=1283)
    lost = {(row["firstEventId"], row["node"]): row}
    mode = {"avoidDisputed": True, "delta": -9}
    leg = {
        "firstEvent": 303845,
        "nodes": ["L6:code:659", "L6:code:657"],
        "start": 76980,
        "through": False,
    }
    assert excluded_boarding(mode, leg, lost) == 303845
    assert excluded_boarding({**mode, "avoidDisputed": False}, leg, lost) is None
    assert excluded_boarding({**mode, "delta": 9}, leg, lost) is None
    assert excluded_boarding(mode, {**leg, "through": True}, lost) is None
    assert excluded_boarding(mode, {**leg, "nodes": ["L6:code:661", "L6:code:659"]}, lost) is None
    with pytest.raises(ValueError):
        excluded_boarding(mode, {**leg, "start": 76920}, lost)


def test_all_exact_position_alerts_are_checked_in_both_modes():
    results = rows(REPORTS / "boarding_guard_checks.jsonl")
    ids = {(q["node"], q["firstEventId"]) for q in results}
    assert len(ids) == 254
    assert len(results) == 508
    assert {(q["node"], q["firstEventId"]) for q in rows(REPORTS / "unmatched_boardings.jsonl")} <= ids
    assert all(q["warningVisible"] and q["excludedInStrictMode"] for q in results)
    assert all(q["day"] in {1, 5, 6, 7} and q["minuteReferenceSha256"] == PIN for q in results)
    assert {q["day"] for q in results if q["lineId"] == "L15"} == {6, 7}
    assert {q["day"] for q in results if q["lineId"] == "L6"} == {1, 5}
    assert all(q["firstEventId"] != 243119 for q in results)
