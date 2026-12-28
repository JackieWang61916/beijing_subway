import hashlib
import json
from pathlib import Path

import pytest

from tools.data_pipeline.line9_impact import classify_boundaries
from tools.data_pipeline.line9_weekend import ASSET, CHECKS
from tools.data_pipeline.p0_refresh import rows


def test_dates_are_counted_directionally_and_stale_rows_are_rejected():
    common = dict(stations=["A", "B"], index=[-1, 0, 1, -1])
    before = dict(**common, profiles=[[1300] * 16, [1270] * 16])
    after = dict(**common, profiles=[[1300, 1300, 1301, 1299] * 4, [1270] * 16])
    result, changes = classify_boundaries(before, after)
    assert result["standard"]["6"]["later"] == 1
    assert result["standard"]["7"]["earlier"] == 1
    assert result["standard"]["1"]["same"] == 2
    assert len(changes) == 8 and {r[0] for r in changes} == {"A"}
    after["profiles"][0][0] = 1299
    with pytest.raises(ValueError):
        classify_boundaries(before, after)
    with pytest.raises(ValueError):
        classify_boundaries(before, {**before, "stations": ["B", "A"]})


def test_rechecked_weekend_evidence_and_changed_cutoffs():
    impact = json.loads((CHECKS / "impact.json").read_bytes())
    assert impact["officialRequests"] == 56 and impact["officialReachFlags"] == 0
    assert impact["officialDirectPlansMatched"] == 24
    assert impact["directLastDeparturesChecked"] == 48
    assert impact["directAfterLastChecked"] == 48
    assert impact["invariantOperatorPairs"] == 28
    assert impact["candidateComparisons"] == 112
    matrix = impact["cutoffChanges"]
    for name, days in matrix.items():
        for day, r in days.items():
            assert r["same"] + r["earlier"] + r["later"] == 193160
            if day in ("1", "5"):
                assert r["same"] == 193160
            elif name == "standard":
                assert (r["earlier"], r["later"], r["maxAdvance"], r["maxDelay"]) == (264, 959, 8, 9)
    cert = json.loads((CHECKS / "all_station_cutoffs.json").read_bytes())
    assert cert["checks"] == 6181120 and cert["mismatches"] == 0
    assert cert["productionPromotionAllowed"] is False
    golden = json.loads(Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes())
    assert cert["sourceSha256"][ASSET] == golden["stationReferenceSha256"]
    assert sum(r["earlierThanDefault"] for r in cert["rows"] if r["scenario"] == "cautious") == 11800
    assert len(rows(CHECKS / "official_route_checks.jsonl")) == 56
    assert len(rows(CHECKS / "route_comparison.jsonl")) == 800
    local = Path("apps/mobile/assets", ASSET)
    if local.is_file():
        assert hashlib.sha256(local.read_bytes()).hexdigest() == cert["sourceSha256"][ASSET]


def test_detailed_delta_rows_do_not_treat_the_terminal_as_a_departure():
    from tools.data_pipeline.line9_review import station_deltas

    assets = Path("apps/mobile/assets")
    if not (assets / ASSET).is_file():
        pytest.skip("local station reference required")
    records = station_deltas(assets)
    assert len(records) == 24
    assert sum(len(r["entries"]) for r in records) == 3624
    assert sum(a != b for r in records for a, b, *_ in r["entries"]) == 1414
    assert not any(r["station"] == r["terminal"] for r in records)
    (guo,) = [r for r in records if r["station"] == "郭公庄"]
    assert guo["entries"][8][:2] == [356, 354]
    assert guo["entries"][8][2:] == [372296, 3090354]
    assert len({r["sourceKey"] for r in records}) == 24


def test_public_evidence_links_and_historical_queue_ids_are_still_bound():
    from tools.data_pipeline.p0_refresh import PUBLIC, digest

    source = {r["key"]: r for r in rows(CHECKS / "receipts.jsonl")}
    old = {r["sourceKey"]: r for r in rows(PUBLIC / "boarding_gaps.jsonl")}
    queue = {
        r["sourceCandidates"][0]["key"]: r
        for r in rows(PUBLIC.parent / "network_timetable_review_queue.jsonl")
        if r["reviewStatus"] == "verified_weekend_station_minutes"
    }
    assert len(queue) == 24
    for s in rows(CHECKS / "station_checks.jsonl"):
        key = s["sourceKey"]
        assert (
            source[key]["sha256"]
            == source["github/october/" + Path(key).name]["sha256"]
            == s["imageSha256"]
        )
        assert source[key]["collectedAt"].startswith("2026-12-")
        assert source[s["detailKey"]]["url"].startswith("https://www.bjsubway.com/")
        assert queue[key]["eventIds"] == old[key]["firstEventIds"]
        assert queue[key]["currentCandidate"]["retimed"] is False
        assert queue[key]["currentCandidate"]["warningAtBoarding"] is False
    files = rows(CHECKS.parent / "line9_package_manifest_2026-12-27.jsonl")
    assert all(not r["productionPromotionAllowed"] for r in files)
    by_name = {Path(r["path"]).name: r["sha256"] for r in files}
    summary = json.loads((CHECKS / "all_station_cutoffs.json").read_bytes())
    assert by_name[ASSET] == summary["sourceSha256"][ASSET]
    assert by_name["latest_departures.csv"] == summary["csvSha256"]
    for r in files:
        file = Path(r["path"])
        if file.is_file():
            assert digest(file) == r["sha256"] and file.stat().st_size == r["bytes"]


def test_after_direct_last_can_still_arrive_on_another_line():
    checks = rows(CHECKS / "official_route_checks.jsonl")
    late = [
        r
        for r in checks
        if r["origin"] == "郭公庄" and r["destination"] == "国家图书馆" and r["platformMinute"] == 1360
    ]
    assert len(late) == 1
    assert all(c["reachable"] and c["lines"] == ["FS", "L16"] for c in late[0]["local"])
    assert all(
        not c["reachable"]
        for r in checks
        if r["origin"] == "国家图书馆" and r["destination"] == "阎村东" and r["platformMinute"] == 1371
        for c in r["local"]
    )
