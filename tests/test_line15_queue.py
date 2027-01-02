from pathlib import Path
import json
from tools.data_pipeline.platform_evidence import ASSET, REPORTS, WORK
from tools.data_pipeline.p0_refresh import rows


def test_live_queue_identifies_the_two_types_of_conflict_and_the_independent_first_train():
    items = rows(REPORTS.parent / "network_timetable_review_queue.jsonl")
    target = [
        q
        for q in items
        if q["lineId"] == "L15"
        and q["dateGroup"] == "双休日"
        and q["issueType"] == "poster_sequence_difference"
    ]
    assert len(target) == 4 and sum(len(q["eventIds"]) for q in target) == 192
    assert all(
        q["currentCandidate"]["warningAtBoarding"] and q["manualReview"]["retimed"] is False
        for q in target
    )
    assert all(
        q["manualReview"]["oldVersionConfirmed"] and not q["manualReview"]["sameServiceMonthProven"]
        for q in target
    )
    assert sum(len(q["currentCandidate"]["noCompatiblePrint"]) for q in target) == 80
    assert sum(len(q["currentCandidate"]["otherPrintUnconfirmed"]) for q in target) == 112
    for q in target:
        cp = q["currentCandidate"]
        assert sorted(cp["noCompatiblePrint"] + cp["otherPrintUnconfirmed"]) == q["eventIds"]
        assert cp["printedCount"] == 158 and cp["boardingCount"] == 150 and cp["commonCount"] == 102
        assert "git/issue-35.json" in {r["key"] for r in q["sourceCandidates"]}
    (early,) = [q for q in items if q["queueId"] == "p0-boundary-029"]
    assert early["reviewStatus"] == "warn_earlier_first_summary"
    assert set(early["eventIds"]) == {171185, 171026}
    assert early["currentCandidate"]["publishedFirst"] == 306
    assert early["currentCandidate"]["postedFirst"] == 307
    assert not set(early["eventIds"]) & {n for q in target for n in q["eventIds"]}
    outliers = [q for q in items if q["issueType"] == "derived_clock_disagreement"]
    assert len(outliers) == 4 and all(not q["currentCandidate"]["retimed"] for q in outliers)
    assert all(q["manualReview"]["physicalTripConfirmed"] is False for q in outliers)


def test_transfer_evidence_is_explicit_only_for_two_forward_platforms():
    q = rows(REPORTS.parent / "network_transfer_review_queue.jsonl")
    assert len(q) == 4 and all(r["currentCandidate"]["timingSeconds"] is None for r in q)
    assert all(r["currentCandidate"]["assumptionSeconds"] == 300 for r in q)
    eligible = [r for r in q if r["currentCandidate"]["trialAllowed"]]
    assert len(eligible) == 1
    trial = eligible[0]["currentCandidate"]
    assert trial["fromNode"] == "YZ:code:9637" and trial["toNode"] == "YZ-T1:code:7929"
    assert trial["transferType"] == "out_of_station"
    assert {r["toDirection"]: r["estimateSeconds"] for r in trial["approaches"]} == {
        "东北行": 210,
        "西南行": 180,
    }
    assert sum(r["manualReview"]["plannerQueries"] for r in q) == 92
    assert not any(r["currentCandidate"]["trialDefaultEnabled"] for r in q)
    assert not any(r["manualReview"]["measuredWalkingTime"] for r in q)


def test_public_summary_schema_and_optional_contract():
    import jsonschema

    v = jsonschema.Draft202012Validator(
        json.loads(Path("contracts/schemas/platform_evidence.schema.json").read_bytes())
    )
    jsonschema.Draft202012Validator.check_schema(v.schema)
    cases = json.loads(Path("contracts/golden_tests/line15_and_transfers.json").read_bytes())
    assert {r["day"] for r in cases} == {1, 5, 6, 7}
    assert {r["from"] for r in cases} >= {
        "奥林匹克公园",
        "望京西",
        "苏庄",
        "紫草坞",
        "荣京东街",
        "亦创会展中心",
    }
    assert {r.get("trialSeconds") for r in cases} == {None, 210, 180}
    path = WORK / ASSET
    if path.is_file():
        o = json.loads(path.read_bytes())
        v.validate(o)
        for change in (
            dict(serviceMonth="2026-12"),
            dict(trialDefaultEnabled=True),
            dict(physicalTripConfirmed=True),
            dict(scopes=o["scopes"][:-1]),
        ):
            assert not v.is_valid({**o, **change})
        o["walkTrial"]["directionEstimates"][0]["seconds"] = 0
        assert not v.is_valid(o)
