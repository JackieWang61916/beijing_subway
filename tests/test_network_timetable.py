import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from collections import Counter

from tools.data_pipeline.network_timetable import compile_timetable


@pytest.fixture(scope="module")
def data():
    return compile_timetable()


def test_only_provably_complete_ranks_survive_a_missing_derived_terminal(data):
    """The replay has four missing *first* terminal rows, not 42 bad trips."""
    gaps = [r for r in data["withheldDetails"] if r["lineId"] == "L1-BT"]
    assert {tuple(r.get("heldEventIds", []))[-1:] for r in gaps} == {
        (42072,), (42250,), (42251,), (42252,)
    }
    assert sum(r["recoveredCompleteRuns"] for r in gaps) == 38
    rows = [r for p in data["patterns"]
            if p["lineId"] == "L1-BT" and p["dateGroup"] == "工作日"
            and p["routeNames"] in (["四惠出库车"], ["四惠东出库车"])
            for r in p["runs"]]
    assert len(rows) == 38
    assert not {43316, 44342, 47123, 47337}.intersection(r[0] for r in rows)
    assert {r[0]: r[-2:] for r in rows if r[0] in (43318, 44343)} == {
        43318: [361, 366], 44343: [366, 371]
    }
    assert data["routingEligible"] is False


def test_all_stations_and_directions(data):
    graph = json.loads(Path("apps/mobile/assets/beijing_route_candidate.json").read_bytes())
    ids = {n["id"] for n in graph["nodes"] if n["canBoardInCandidate"]}
    assert data["auditStatus"] == "p0_crosschecked_2026-12-27"
    assert data["routingEligible"] is data["productionPromotionAllowed"] is False
    assert len(data["walks"]) == 265
    assert len(ids) == 561
    assert Counter(x["reason"] for x in data["withheldDetails"]) == Counter({
        "unequal_station_counts": 4,
        "non_increasing_time": 18,
        "official_chart_conflict": 2,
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
        "source_estimate": 182,
        "reverse_estimate": 79,
        "unknown_assumption": 4,
    })
    unknown = [w for w in data["walks"] if w["status"] == "unknown_assumption"]
    assert all(w["topologyStatus"] == "official_confirmed" for w in unknown)
    assert all(w["directionStatus"] == "official_confirmed" for w in unknown)
    for p in data["patterns"]:
        assert p["runs"]
        for run in p["runs"]:
            assert len(run) == len(p["nodes"]) + 2
            assert all(a < b for a, b in zip(run[2:], run[3:]))
        for prev, nxt in zip(p["runs"], p["runs"][1:]):
            assert all(a <= b for a, b in zip(prev[2:], nxt[2:]))
    assert data == json.loads(Path("apps/mobile/assets/network_timetable.json").read_bytes())


def test_l2_l10_loop_continuations_match_the_next_station_and_keep_order():
    root = Path(__file__).resolve().parents[1]
    index = root / "data/staging/fastest_route/2026-12-10-v6/timetable_index.sqlite"
    network = root / "apps/mobile/assets/beijing_route_candidate.json"
    timetable = root / "apps/mobile/assets/network_timetable.json"
    if not index.is_file() or not network.is_file() or not timetable.is_file():
        pytest.skip("Local full-network research assets are required")
    nodes = {row["id"]: row["name"] for row in json.loads(network.read_bytes())["nodes"]}
    patterns = json.loads(timetable.read_bytes())["patterns"]
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        for pattern in patterns:
            if pattern["lineId"] not in {"L2", "L10"}:
                continue
            for run in pattern["runs"]:
                if not run[1]:
                    continue
                first = db.execute(
                    "SELECT station,direction,date_group,departure_minute "
                    "FROM departure_events WHERE event_id=?", (run[0],)
                ).fetchone()
                continuation = db.execute(
                    "SELECT station,direction,date_group,departure_minute "
                    "FROM departure_events WHERE event_id=?", (run[1],)
                ).fetchone()
                boundary_index = pattern["boardLimit"]
                assert first is not None and continuation is not None
                assert first[1:] == (
                    pattern["direction"], pattern["dateGroup"], run[2]
                )
                assert continuation[:3] == (
                    nodes[pattern["nodes"][boundary_index]],
                    pattern["direction"], pattern["dateGroup"],
                )
                assert run[boundary_index + 2] > run[boundary_index + 1]


def test_unknown_transfer_directions_remain_explicitly_conditional():
    graph = json.loads(Path("apps/mobile/assets/beijing_route_candidate.json").read_bytes())
    unknown_pairs = {
        ("FS:code:9543", "YF:code:9237"),
        ("YF:code:9237", "FS:code:9543"),
        ("YZ-T1:code:7929", "YZ:code:9637"),
        ("YZ:code:9637", "YZ-T1:code:7929"),
    }
    edges = {(edge["from"], edge["to"]): edge for edge in graph["transferEdges"]}
    for pair in unknown_pairs:
        edge = edges[pair]
        assert edge["availableForTopologyQuery"] is True
        assert any(item.get("sourceType") == "official_transfer_link"
                   for item in edge["evidence"])
        conditional = [item for item in edge["evidence"] if item.get("hasConditions")]
        if pair in {
            ("FS:code:9543", "YF:code:9237"),
            ("YZ:code:9637", "YZ-T1:code:7929"),
        }:
            assert conditional
