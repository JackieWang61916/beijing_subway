"""Independent service-day scan uses the candidate clocks, not planner elapsed seconds."""

from tools.data_pipeline.last_train_reference import reverse_reachability


def test_last_departure_exact_connection_and_gate_cutoff():
    groups = [[name] for name in ("A", "X", "Y", "Z")]

    def path(nodes, day, first, last, eid):
        return dict(
            nodes=nodes,
            passing=[],
            boardLimit=2,
            direction="东行",
            weekdays=[day],
            runs=[[eid, 0, first, last]],
        )

    walk = dict(
        fromNode="X",
        toNode="Y",
        seconds=180,
        directionEstimates=[{"fromDirection": "东行", "toDirection": "东行", "seconds": 120}],
    )
    table = {
        "patterns": [
            path(["A", "X"], 1, 1437, 1439, 1),
            path(["Y", "Z"], 1, 1441, 1444, 2),
            path(["Y", "Z"], 7, 1440, 1444, 3),
        ],
        "walks": [walk],
    }

    def reachable(day, minute):
        return reverse_reachability(table, groups, day, [minute])[minute][0]

    assert reachable(1, 1437) == {1, 2, 3}
    assert reachable(1, 1438) == set()
    assert reachable(7, 1437) == set()
    assert reverse_reachability(table, groups, 1, [1437], margin=1)[1437][0] == {1, 2}
    walk["entryWindows"] = [{"startMinute": 300, "endMinute": 1439}]
    assert reachable(1, 1437) == {1}


def test_a_late_route_can_be_checked_on_the_final_minute_and_one_minute_later():
    table = {
        "walks": [],
        "patterns": [
            dict(
                nodes=["A", "X", "Y"],
                boardLimit=3,
                passing=[],
                direction="东行",
                weekdays=[5],
                runs=[[1, 0, 1320, 1322, 1324]],
            ),
            dict(
                nodes=["A", "X"],
                boardLimit=2,
                passing=[],
                direction="东行",
                weekdays=[5],
                runs=[[2, 0, 1380, 1382]],
            ),
        ],
    }
    pairs = {(0, 1): None, (0, 2): None}
    got = reverse_reachability(table, [["A"], ["X"], ["Y"]], 5, [1200, 1320, 1321], latest=pairs)
    assert pairs == {(0, 1): 1380, (0, 2): 1320}
    assert got[1320][0] == {1, 2}
    assert got[1321][0] == {1}


def test_sensitivity_analysis_excludes_only_the_disputed_origin():
    table = {
        "walks": [],
        "patterns": [
            dict(
                nodes=["A", "X", "Y"],
                boardLimit=3,
                passing=[],
                direction="出城",
                weekdays=[7],
                runs=[[1, 0, 1339, 1342, 1345], [2, 0, 1350, 1352, 1354]],
            )
        ],
        "boardingDisputes": [{"firstEventId": 2, "node": "A"}],
    }
    groups = [["A"], ["X"], ["Y"]]
    dates = {(0, 2): None, (1, 2): None}
    normal = reverse_reachability(table, groups, 7, [1300, 1340], latest=dates)
    assert dates == {(0, 2): 1350, (1, 2): 1352} and normal[1340][0] == {1, 2}
    strict = reverse_reachability(table, groups, 7, [1300, 1340], latest=dates, avoid_disputed=True)
    assert dates == {(0, 2): 1339, (1, 2): 1352} and strict[1340][0] == set()


def test_through_service_continues_only_its_exact_marked_run():
    table = {
        "patterns": [
            dict(
                nodes=["A", "X"],
                passing=[],
                boardLimit=2,
                weekdays=[1],
                direction="进城",
                runs=[[12, 0, 440, 470], [13, 0, 452, 482]],
            ),
            dict(
                nodes=["Y", "B"],
                passing=[],
                boardLimit=2,
                weekdays=[1],
                direction="北行",
                runs=[[22, 0, 470, 480], [23, 0, 482, 492]],
            ),
        ],
        "throughServices": [dict(firstEventId=12, nextEventId=22)],
        "walks": [],
    }
    groups = [["A"], ["X", "Y"], ["B"]]
    result = reverse_reachability(table, groups, 1, [440, 441], margin=600)
    assert result[440][0] == {1, 2} and result[441][0] == {1}
    assert reverse_reachability(table, groups, 7, [440])[440][0] == set()


def test_independent_arrival_deadlines_include_seconds_and_wait_for_opening():
    table = {
        "patterns": [
            dict(
                nodes=["A", "X"],
                passing=[],
                boardLimit=2,
                weekdays=[7],
                direction="进城",
                runs=[[1, 0, 600, 612]],
            ),
            dict(
                nodes=["Y", "B"],
                passing=[],
                boardLimit=2,
                weekdays=[7],
                direction="西行",
                runs=[[2, 0, 619, 627]],
            ),
        ],
        "walks": [
            dict(
                fromNode="X", toNode="Y", seconds=80, entryWindows=[dict(startMinute=615, endMinute=620)]
            )
        ],
    }
    result = reverse_reachability(
        table,
        [["A"], ["X"], ["Y"], ["B"]],
        7,
        [600, 601],
        deadlines=[
            (1, 612 * 60 - 1),
            (1, 612 * 60),
            (2, 615 * 60 + 79),
            (2, 615 * 60 + 80),
            (3, 627 * 60 - 1),
            (3, 627 * 60),
        ],
    )
    assert result[600][0] == {1, 3, 5}
    assert result[601][0] == set()


def test_full_cutoffs_merge_platforms_exclude_self_and_keep_unreachable_unknown():
    table = {
        "walks": [],
        "patterns": [
            dict(
                nodes=["A1", "X", "Y"],
                passing=[],
                boardLimit=3,
                weekdays=[1],
                direction="出城",
                runs=[[1, 0, 1260, 1265, 1270], [2, 0, 1398, 1404, 1408]],
            ),
            dict(
                nodes=["A2", "X"],
                passing=[],
                boardLimit=2,
                weekdays=[1],
                direction="南行",
                runs=[[3, 0, 1410, 1418]],
            ),
        ],
    }
    matrix = []
    reverse_reachability(table, [["A1", "A2"], ["X"], ["Y"]], 1, [1200], all_latest=matrix)
    assert matrix == [[None, 1410, 1398], [None, None, 1404], [None, None, None]]
    empty = []
    reverse_reachability(table, [["A1", "A2"], ["X"], ["Y"]], 6, [1200], all_latest=empty)
    assert empty == [[None] * 3] * 3
