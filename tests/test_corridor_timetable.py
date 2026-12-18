import json
from pathlib import Path

import pytest

from tools.data_pipeline.corridor_timetable import compile_corridor, transfer_estimate


@pytest.fixture(scope="module")
def timetable():
    return compile_corridor()


def test_frozen_timetable_and_transfers(timetable):
    assert timetable["routingEligible"] is False
    assert timetable["productionPromotionAllowed"] is False
    first, second = timetable["paths"]
    assert [x["sourceRowId"] for x in first["transfers"]] == [212, 89]
    assert [x["sourceRowId"] for x in second["transfers"]] == [216, 153]
    for path in (first, second):
        assert [x["seconds"] for x in path["transfers"]] == [150, 150]
        assert all(x["basis"] == "github_spec_reverse" for x in path["transfers"])
        assert "23:57" not in [f"{row[0]//60:02}:{row[0]%60:02}"
                              for row in path["legs"][0]["runs"]["工作日"]]
    assert len(first["legs"][0]["runs"]["工作日"]) == 239
    assert len(second["legs"][2]["runs"]["双休日"]) == 156
    assert [467, 497, "v9-candidate-8803", 11172, 2388] in second["legs"][0]["runs"]["工作日"]
    assert timetable["excluded"][0]["stations"] == ["朱辛庄", "南锣鼓巷"]


def test_no_automatic_reversal_or_missing_time():
    rows = {("a", "b"): {"availableForTopologyQuery": True, "evidence": [
        {"sourceType": "github_candidate", "sourceRowId": 1, "kind": "in_station",
         "hasConditions": False, "payload": {"minutes": 2}}]}}
    assert transfer_estimate(rows, "b", "a") is None
    assert transfer_estimate(rows, "a", "b")["seconds"] == 120
    row = rows["a", "b"]["evidence"][0]
    row["hasConditions"] = True
    assert transfer_estimate(rows, "a", "b") is None
    row["hasConditions"] = False
    row["payload"]["minutes"] = 0
    assert transfer_estimate(rows, "a", "b") is None


def test_bundled_experiment_is_reproducible(timetable):
    assert timetable == json.loads(Path("apps/mobile/assets/corridor_v10.json").read_bytes())
