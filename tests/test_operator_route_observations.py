import hashlib
import json
from pathlib import Path

import pytest


def _response(*paths):
    return json.dumps({
        "result": "success",
        "fangan": [{"p": path, "m": 6, "t": "1,2"} for path in paths],
        "price": 3,
        "reach": None,
        "reachfangan": [],
    }).encode()


def _row(name, seconds, index, stopping="true", line="01"):
    return [line, name, seconds, index, stopping, "0", "0", "0"]


def test_ordered_planner_path_retains_cumulative_seconds_and_stop_flags():
    from tools.data_pipeline.operator_route_observations import parse_route_response

    path = [[_row("古城", "0", "1"), _row("八角游乐园", "180", "2", "false"),
             _row("八宝山", "360", "3")]]
    result = parse_route_response(_response(path), "01", ["古城", "八角游乐园", "八宝山"])

    assert result["status"] == "matched"
    assert result["stops"] == [
        {"stationName": "古城", "sourceSequenceIndex": 1, "cumulativeSec": 0, "stopping": True},
        {"stationName": "八角游乐园", "sourceSequenceIndex": 2, "cumulativeSec": 180, "stopping": False},
        {"stationName": "八宝山", "sourceSequenceIndex": 3, "cumulativeSec": 360, "stopping": True},
    ]
    assert result["edges"] == [
        {"fromStation": "古城", "toStation": "八角游乐园", "plannerDeltaSec": 180},
        {"fromStation": "八角游乐园", "toStation": "八宝山", "plannerDeltaSec": 180},
    ]


@pytest.mark.parametrize("path", [
    [[_row("A", "0", "0", line="13"), _row("B", "100", "1", line="13")]],
    [[_row("B", "0", "1"), _row("A", "100", "0")]],
    [[_row("A", "0", "0"), _row("X", "90", "1"), _row("B", "200", "2")]],
    [[_row("A", "0", "0"), _row("X", "100", "1")], [_row("X", "160", "1"), _row("B", "260", "2")]],
    [[_row("A", "0", "0"), _row("B", "0", "1")]],
])
def test_other_routes_and_invalid_elapsed_times_supply_no_edges(path):
    from tools.data_pipeline.operator_route_observations import parse_route_response

    result = parse_route_response(_response(path), "01", ["A", "B"])

    assert result["status"] == "no_matching_path"
    assert result["edges"] == []


def test_distinct_eligible_plans_supply_no_arbitrary_seconds():
    from tools.data_pipeline.operator_route_observations import parse_route_response

    first = [[_row("A", "0", "0"), _row("B", "100", "1")]]
    second = [[_row("A", "0", "0"), _row("B", "101", "1")]]

    result = parse_route_response(_response(first, second), "01", ["A", "B"])

    assert result["status"] == "conflicting_matching_paths"
    assert result["edges"] == []


def test_offline_replay_verifies_raw_hash_before_using_observations(tmp_path, monkeypatch):
    from tools.data_pipeline import operator_route_observations as observations

    raw = _response([[_row("A", "0", "0"), _row("B", "135", "1")]])
    request_url = "https://map.bjsubway.com/searchstartend?start=A&end=B&mintype=2&startacc=123&endacc=124&time="
    monkeypatch.setattr(observations, "_request_payload", lambda url: (raw, url))
    xml_path = tmp_path / "beijing.xml"
    xml_path.write_text('<sw><l lcode="01"><p st="true" lb="A" acc="123"/><p st="true" lb="B" acc="124"/></l></sw>', encoding="utf-8")
    archive = tmp_path / "archive"

    observations.collect_archive(archive, xml_path, {"a-b": ("01", ("A", "B"))})
    replayed = observations.read_archive(archive)

    item = replayed["observations"][0]
    assert item["url"] == request_url
    assert item["sha256"] == hashlib.sha256(raw).hexdigest()
    assert item["edges"][0]["plannerDeltaSec"] == 135
    with pytest.raises(FileExistsError):
        observations.collect_archive(archive, xml_path, {"a-b": ("01", ("A", "B"))})
    (archive / "a-b.json").write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="SHA-256"):
        observations.read_archive(archive)


def test_full_query_plan_covers_reviewed_rings_and_airport_loop():
    from tools.data_pipeline.operator_route_observations import full_route_cases

    cases = full_route_cases(Path("data/raw/bjsubway_map/beijing.xml"))
    edges = {(code, a, b) for code, stops in cases.values() for a, b in zip(stops, stops[1:])}

    assert len(cases) == 84
    assert len(edges) == 1031
    assert ("02", "车公庄", "西直门") in edges
    assert ("10", "首经贸", "丰台站") in edges
    assert ("11", "新首钢", "模式口") not in edges
    assert ("98", "2号航站楼", "三元桥") in edges
    assert ("98", "2号航站楼", "3号航站楼") not in edges
    assert ("17", "永安里", "潘家园西") in edges
    assert all("老观里" not in (a, b) for _, a, b in edges)
