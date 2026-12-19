import json
from pathlib import Path

import pytest
from collections import Counter

from tools.data_pipeline.network_timetable import compile_timetable


@pytest.fixture(scope="module")
def data():
    return compile_timetable()


def test_all_stations_and_directions(data):
    graph = json.loads(Path("apps/mobile/assets/beijing_route_candidate.json").read_bytes())
    ids = {n["id"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    assert data["routingEligible"] is data["productionPromotionAllowed"] is False
    assert len(data["walks"]) == 217
    assert len(ids) == 540
    assert Counter(x["reason"] for x in data["withheldDetails"]) == Counter({
        "unequal_station_counts": 4,
        "non_increasing_time": 18,
    })
    assert all(p["lineId"] in {node.split(":", 1)[0] for node in ids}
               for p in data["patterns"])
    deadhead = {"复兴门始发空车", "四惠东出库车", "四惠出库车"}
    withheld_names = {
        name for detail in data["withheldDetails"]
        for name in detail.get("routeNames", [])
    }
    assert deadhead.issubset(withheld_names)
    for day in range(1, 8):
        rides = set()
        for p in data["patterns"]:
            if day not in p["weekdays"]:
                continue
            stops = [n for i, n in enumerate(p["nodes"]) if i not in p["passing"]]
            rides.update(zip(stops, stops[1:]))
        assert {a for a, _ in rides} == {b for _, b in rides} == ids
        assert ("CAE:code:9827", "CAE:code:9825") in rides
        assert ("CAE:code:9825", "CAE:code:9827") not in rides


def test_matching_columns_and_no_invented_walk(data):
    assert sum(w["seconds"] is None for w in data["walks"]) == 4
    assert Counter(w["status"] for w in data["walks"]) == Counter({
        "source_estimate": 157,
        "reverse_estimate": 56,
        "unknown_assumption": 4,
    })
    for p in data["patterns"]:
        assert p["runs"]
        for run in p["runs"]:
            assert len(run) == len(p["nodes"]) + 2
            assert all(a < b for a, b in zip(run[2:], run[3:]))
        for prev, nxt in zip(p["runs"], p["runs"][1:]):
            assert all(a <= b for a, b in zip(prev[2:], nxt[2:]))
    assert data == json.loads(Path("apps/mobile/assets/network_timetable.json").read_bytes())
