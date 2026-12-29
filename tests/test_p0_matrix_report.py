import csv
import hashlib
import json

import pytest

from tools.data_pipeline.p0_all_pairs import DATES, SCENARIOS
from tools.data_pipeline.p0_evidence import PUBLIC
from tools.data_pipeline.p0_matrix_report import build_lookup


def test_lookup_keeps_direction_and_next_day_and_rejects_invalid_input(tmp_path):
    path = tmp_path / "latest_departures.csv"
    headers = ["起点", "终点", *[r[0] + "·" + day for r in SCENARIOS.values() for day in DATES.values()]]

    def write(extra=None):
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(headers)
            w.writerow(["甲", "乙"] + ["次日 00:06"] * 16)
            w.writerow(["乙", "甲"] + ["22:00"] * 16)
            if extra:
                w.writerow(extra)
        return {
            "csvSha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "stationGroups": 2,
            "orderedPairs": 2,
            "productionPromotionAllowed": False,
            "asOf": "2026-12-27",
            "mismatches": 0,
        }

    meta = write()
    out = build_lookup(path, meta)
    assert out["stations"] == ["甲", "乙"]
    assert out["profiles"][out["index"][1]] == [1446] * 16
    assert out["profiles"][out["index"][2]] == [1320] * 16
    assert out["index"][0] == out["index"][3] == -1
    with pytest.raises(ValueError):
        build_lookup(path, {**meta, "csvSha256": "0" * 64})
    with pytest.raises(ValueError):
        build_lookup(path, write(["甲", "乙"] + ["12:34"] * 16))


def test_final_report_covers_every_ordered_pair_twice_for_every_day_and_assumption():
    report = json.loads((PUBLIC / "all_station_cutoffs.json").read_bytes())
    assert report["stationGroups"] == 440
    assert report["orderedPairs"] == 440 * 439
    assert report["baselineDatePairs"] == 4 * 440 * 439
    assert report["checks"] == 2 * 4 * 4 * 440 * 439 and report["mismatches"] == 0
    assert {(r["scenario"], r["day"]) for r in report["rows"]} == {(s, d) for s in SCENARIOS for d in DATES}
    assert all(
        r["mismatches"] == 0 and r["checks"] == 2 * 440 * 439 and r["forwardSearches"] > 0
        for r in report["rows"]
    )
    assert report["physicalTripIdentity"] == "not_proven" and report["productionPromotionAllowed"] is False
    changes = {
        s: sum(r["earlierThanDefault"] for r in report["rows"] if r["scenario"] == s) for s in SCENARIOS
    }
    assert changes == dict(standard=0, cautious=13858, margin=262620, slow_walk=58630)


def test_optional_lookup_retains_direction_and_rejects_unverified_deltas(tmp_path):
    from tools.data_pipeline.p0_matrix_report import add_estimates

    data = dict(
        stations=["甲", "乙"],
        days=list(DATES.values()),
        index=[-1, 0, 1, -1],
        profiles=[[1438] * 16, [1200] * 16],
    )
    f = tmp_path / "changes.csv"

    def write(before, after, minutes):
        with f.open("w", encoding="utf-8-sig", newline="") as stream:
            wr = csv.writer(stream)
            wr.writerow(["日期组", "起点", "终点", "默认最晚站台时间", "分时估算最晚站台时间", "差值（分）"])
            wr.writerow(["周一至周四", "甲", "乙", before, after, minutes])
        return {
            "csvSha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "changedDatePairs": 1,
            "changedOD": 1,
            "mismatches": 0,
            "measured": False,
            "defaultEnabled": False,
            "productionPromotionAllowed": False,
            "checks": 16,
            "sourceSha256": {},
        }

    report = write("23:58", "次日 00:01", 3)
    assert add_estimates(data, f, report, {"sourceSha256": {}}) == {4: 1441}
    for doc in [
        dict(report, defaultEnabled=True),
        dict(report, measured=True),
        dict(report, changedOD=2),
        dict(report, checks=8),
        dict(report, sourceSha256={"other": "invalid"}),
    ]:
        with pytest.raises(ValueError):
            add_estimates(data, f, doc, {"sourceSha256": {}})
    for doc in [write("23:57", "次日 00:01", 4), write("23:58", "23:59", 3)]:
        with pytest.raises(ValueError):
            add_estimates(data, f, doc, {"sourceSha256": {}})
