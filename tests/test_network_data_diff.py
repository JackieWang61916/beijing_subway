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
