import pytest

from tools.data_pipeline.official_crosscheck import compare_boundaries


def test_midnight_short_service_does_not_extend_full_last_train():
    sources = [
        {
            "lineCode": "01",
            "flTimes": [
                {
                    "stationName": "甲",
                    "upFirstTime": "05:13",
                    "upLastTime": "23:16",
                    "upDestName": "丙",
                    "upHalfLastTime": "0:03",
                    "upHalfDestName": "乙",
                },
                {"stationName": "乙"},
                {"stationName": "丙"},
            ],
        }
    ]
    graph = {
        "nodes": [{"id": x, "name": x, "lineId": "L1-BT", "canBoardInCandidate": True} for x in "甲乙丙"]
    }

    def pattern(nodes, rows):
        return dict(
            nodes=list(nodes),
            boardLimit=len(nodes),
            lineId="L1-BT",
            direction="东行",
            passing=[],
            weekdays=[1, 5, 6, 7],
            runs=rows,
        )

    table = {
        "patterns": [
            pattern("甲乙丙", [[1, 0, 313, 315, 317], [2, 0, 1396, 1398, 1400]]),
            pattern("甲乙", [[3, 0, 1443, 1445]]),
        ]
    }
    rows = [r for r in compare_boundaries(graph, table, sources) if r["station"] == "甲"]
    assert len(rows) == 4
    assert all(
        r["status"] == "match"
        and r["officialLast"] == 1443
        and r["candidateFullLast"] == r["officialFullLast"] == 1396
        for r in rows
    )
    table["patterns"][0]["runs"][1][2] = 1395
    assert {r["status"] for r in compare_boundaries(graph, table, sources) if r["station"] == "甲"} == {
        "full_last_diff"
    }


def test_transfer_observation_is_directional_and_does_not_claim_walk_time():
    from tools.data_pipeline.official_crosscheck import operator_plan

    f = {
        "m": 8,
        "p": [
            [["95", "苏庄", "0", "14", "true"], ["95", "阎村东", "195", "15", "true", "51", "41"]],
            [["92", "阎村东", "353", "8", "true", "51", "41"], ["92", "紫草坞", "491", "7", "true"]],
        ],
    }
    info = operator_plan(f)
    assert info["transfers"] == [
        {"from": ("95", "阎村东"), "to": ("92", "阎村东"), "plannerGapSec": 158}
    ]
    assert info["plannerMinutes"] == 8
    assert info["rideSeconds"] == 333
    f["p"][1][0][2] = "100"
    with pytest.raises(ValueError):
        operator_plan(f)


def test_operator_sunday_exception_is_not_applied_to_saturday_or_airport_bound_trains():
    from tools.data_pipeline.official_crosscheck import service_reference

    baseline = dict(officialFirst=360, officialLast=1380, officialFullLast=1380)
    key = ("DAE", "大兴机场", "进城")
    assert service_reference(key, 6, baseline)["officialLast"] == 1380
    assert service_reference(key, 7, baseline)["officialLast"] == 1410
    assert service_reference(("DAE", "大兴新城", "进城"), 7, baseline)["officialLast"] == 1422
    assert service_reference(("DAE", "大兴新城", "出城"), 7, baseline)["officialLast"] == 1380
    assert baseline["officialLast"] == 1380


def test_crosscheck_keeps_missing_reach_unknown_even_when_a_plan_and_price_exist():
    from tools.data_pipeline.p0_report import compare_query

    payload = {
        "result": "success",
        "reach": None,
        "price": 4,
        "fangan": [
            {"t": "1", "m": 3, "p": [[["22", "甲", "0", "0", "true"], ["22", "乙", "180", "1", "true"]]]}
        ],
    }
    missed = {"from": "甲", "to": "乙", "day": 7, "minute": 1425, "options": []}
    result = compare_query(missed, payload)
    assert result["officialReachable"] is None
    assert result["lineSequenceMatch"] is None
    assert result["elapsedDifferenceSec"] is None
    assert result["plannerMinutes"] == 3
    assert result["candidateReachable"] is False
    result = compare_query(
        {
            **missed,
            "from": "甲",
            "to": "乙",
            "options": [{"elapsed": 240, "steps": [{"line": "L22", "walkBasis": None}]}],
        },
        payload,
    )
    assert result["lineSequenceMatch"] and result["elapsedDifferenceSec"] == 60
    with pytest.raises(ValueError):
        compare_query({**missed, "to": "丙"}, payload)


def test_inconsistent_official_totals_are_not_an_error_target():
    from tools.data_pipeline.p0_report import compare_query

    payload = {
        "result": "success",
        "reach": None,
        "fangan": [
            {
                "t": "1,2",
                "m": 4,
                "p": [
                    [["96", "荣京东街", "0", "7", "true"], ["96", "荣昌东街", "134", "8", "true"]],
                    [["79", "荣昌东街", "434", "4", "true"], ["79", "亦庄同仁", "564", "6", "true"]],
                ],
            }
        ],
    }
    row = compare_query(
        {
            "from": "荣京东街",
            "to": "亦庄同仁",
            "day": 1,
            "minute": 465,
            "options": [
                {
                    "elapsed": 660,
                    "steps": [{"line": "YZ", "walkBasis": None}, {"line": "YZ-T1", "walkBasis": None}],
                }
            ],
        },
        payload,
    )
    assert row["lineSequenceMatch"] is True
    assert row["plannerCumulativeSec"] == 564
    assert row["durationComparable"] is False
    assert row["elapsedDifferenceSec"] is None


def test_legacy_direction_estimates_never_create_transfers_or_override_unknown():
    from tools.data_pipeline.official_crosscheck import legacy_defaults

    graph = {
        "nodes": [
            {"id": k, "name": "甲", "lineId": k, "canBoardInCandidate": True} for k in ("L1-BT", "L2")
        ]
    }
    data = b'<exs><ex fl="0" s="&#30002;" tl="1" t="90"/><ex fl="1" s="&#30002;" tl="0" t="180"/></exs>'
    result = legacy_defaults(data, graph)
    assert result == {("L1-BT", "L2"): 90, ("L2", "L1-BT"): 180}
    assert legacy_defaults(data.replace(b'tl="1"', b'tl="11"'), graph) == {("L2", "L1-BT"): 180}
    with pytest.raises(ValueError):
        legacy_defaults(data.replace(b'tl="1"', b'tl="21"'), graph)


def test_durations_are_compared_only_for_identical_boarding_and_alighting_stations():
    from tools.data_pipeline.p0_report import compare_query

    response = {
        "result": "success",
        "reach": None,
        "fangan": [
            {
                "t": "1",
                "m": 7,
                "p": [
                    [["01", "甲", "0", "0", "true"], ["01", "乙", "150", "1", "true"]],
                    [["02", "乙", "300", "2", "true"], ["02", "丙", "420", "3", "true"]],
                ],
            }
        ],
    }
    trip = {
        "from": "甲",
        "to": "丙",
        "day": 1,
        "minute": 465,
        "options": [
            {
                "elapsed": 480,
                "walk": 60,
                "steps": [
                    dict(
                        line="L1-BT",
                        walkBasis=None,
                        start=60,
                        end=240,
                        wait=60,
                        buffer=0,
                        **{"from": "甲", "to": "乙"},
                    ),
                    dict(
                        line="L1-BT",
                        walkBasis="github_candidate",
                        start=240,
                        end=300,
                        wait=0,
                        buffer=0,
                        **{"from": "乙", "to": "乙"},
                    ),
                    dict(
                        line="L2",
                        walkBasis=None,
                        start=360,
                        end=480,
                        wait=60,
                        buffer=0,
                        **{"from": "乙", "to": "丙"},
                    ),
                ],
            }
        ],
    }
    result = compare_query(trip, response)
    assert result["sameLegs"] and result["waitSec"] == 120
    assert result["rideGapSec"] == 30 and result["walkVsPlannerGapSec"] == -90
    trip["options"][0]["steps"][0]["to"] = "丁"
    diff = compare_query(trip, response)
    assert diff["lineSequenceMatch"] and not diff["sameLegs"]
    assert diff["rideGapSec"] is None and diff["walkVsPlannerGapSec"] is None


def test_independently_detects_a_plausible_but_slower_forward_result():
    from tools.data_pipeline.p0_report import check_arrivals

    table = {
        "patterns": [
            {
                "nodes": ["A", "B"],
                "boardLimit": 2,
                "passing": [],
                "weekdays": [1],
                "direction": "进城",
                "runs": [[1, 0, 500, 510], [2, 0, 501, 512]],
            }
        ],
        "walks": [],
    }
    groups = [{"name": "甲", "ids": ["A"]}, {"name": "乙", "ids": ["B"]}]
    sample = {"from": "甲", "to": "乙", "day": 1, "minute": 500, "firstEndSeconds": 510 * 60}
    assert check_arrivals(table, groups, [sample]) == 1
    for wrong in (509 * 60, 512 * 60, None):
        with pytest.raises(ValueError, match="最早到达"):
            check_arrivals(table, groups, [{**sample, "firstEndSeconds": wrong}])
