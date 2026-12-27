from tools.data_pipeline.network_data_diff import diff_documents


def test_network_data_diff_reports_pattern_walk_and_promotion_changes():
    before = {
        "schema": "v1",
        "routingEligible": False,
        "productionPromotionAllowed": False,
        "patterns": [{"lineId": "L1", "direction": "东行", "dateGroup": "工作日", "runs": [1]}],
        "walks": [{"fromNode": "a", "toNode": "b", "seconds": None}],
        "withheld": {"old": 1},
    }
    after = {
        "schema": "v2",
        "routingEligible": False,
        "productionPromotionAllowed": False,
        "patterns": [{"lineId": "L1", "direction": "东行", "dateGroup": "工作日", "runs": [2]},
                      {"lineId": "L2", "direction": "外环", "dateGroup": "周末", "runs": [1]}],
        "walks": [{"fromNode": "a", "toNode": "b", "seconds": 60}],
        "withheld": {"new": 2},
    }
    result = diff_documents(before, after)
    assert result["patterns"]["changed"] == ["L1|东行|工作日"]
    assert result["patterns"]["added"] == ["L2|外环|周末"]
    assert result["walks"]["changed"] == ["a|b"]
    assert result["promotionChanged"] is False


def test_diff_detects_changes_to_earlier_patterns_in_the_same_direction():
    base = {"lineId": "L", "direction": "东行", "dateGroup": "工作日", "runs": [[1]]}
    other = {**base, "runs": [[2]]}
    before = {"patterns": [base, other]}
    assert diff_documents(before, {"patterns": [other, base]})["patterns"]["changed"] == []
    changed = {"patterns": [{**base, "runs": [[3]]}, other]}
    diff = diff_documents(before, changed)["patterns"]
    assert diff["changed"] == ["L|东行|工作日"]
    assert diff["before"] == 2
