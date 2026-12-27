import hashlib
import json
from pathlib import Path

import pytest

from tools.data_pipeline.p0_evidence import (
    summarize_posters,
    minute_digest,
    compare_versions,
    verify_inventory,
    PUBLIC,
)


def test_peer_changes_preserve_station_date_and_count_identical_minutes():
    base = {
        ("L8", "海户屯", "南行", "工作日"): [500, 1401],
        ("L8", "海户屯", "南行", "双休日"): [500, 1401],
    }
    later = {
        ("L8", "海户屯", "南行", "工作日"): [500, 1402],
        ("L8", "海户屯", "南行", "双休日"): [500, 1401],
        ("L22", "红庙", "东行", "工作日"): [600],
    }
    report, changes = compare_versions(base, later)
    assert report["aligned"] == 1 and report["changed"] == 1 and report["peerOnly"] == 1
    assert changes[0]["station"] == "海户屯" and changes[0]["dateGroup"] == "工作日"
    assert changes[0]["baselineSha256"] == minute_digest([500, 1401])
    assert base["L8", "海户屯", "南行", "工作日"][-1] == 1401
    assert minute_digest([500, 500]) != minute_digest([500])
    assert minute_digest([490, 500]) != minute_digest([500, 490])


def test_missing_posted_minutes_require_an_exact_independent_reading_and_served_stop():
    from tools.data_pipeline.p0_evidence import boarding_gaps

    key = ("L9", "甲", "北行", "双休日")
    a = [299, 356, 362]
    b = [299, 354, 362]
    row = dict(
        key="images/288.jpg",
        status="operator_conflict",
        lineId="L9",
        station="甲",
        direction="北行",
        dateGroup="双休日",
        observedSha256=minute_digest(b),
        referenceSha256=minute_digest(a),
    )
    graph = dict(nodes=[dict(id="X", lineId="L9", name="甲", canBoardInCandidate=True)])
    pattern = dict(
        lineId="L9",
        dateGroup="双休日",
        direction="北行",
        weekdays=[6, 7],
        nodes=["X", "Y"],
        boardLimit=2,
        passing=[],
        runs=[[1, 0, 299, 301], [2, 0, 356, 358], [3, 0, 362, 365]],
    )
    table = dict(patterns=[pattern])
    (gap,) = boarding_gaps(graph, table, [row], {key: a}, {key: b})
    assert gap["firstEventIds"] == [2] and gap["node"] == "X"
    assert not list(boarding_gaps(graph, table, [row], {key: a}, {key: [299, 355, 362]}))
    assert not list(boarding_gaps(graph, table, [row], {key: a}, {key: [299, 356, 362]}))
    pattern["passing"] = [0]
    assert not list(boarding_gaps(graph, table, [row], {key: a}, {key: b}))


def test_excluded_no_stop_markers_cannot_delete_a_real_boarding():
    from tools.data_pipeline.p0_evidence import boarding_gaps

    key = ("CP", "甲", "进城", "工作日")
    marker = dict(
        key="images/1527.jpg",
        status="operator_conflict",
        lineId="CP",
        station="甲",
        direction="进城",
        dateGroup="工作日",
        observedSha256=minute_digest([441]),
        referenceSha256=minute_digest([442]),
        excludedFromPeer=[437],
        nonBoardingMarks=1,
    )
    table = dict(
        patterns=[
            dict(
                lineId="CP",
                direction="进城",
                dateGroup="工作日",
                weekdays=[1],
                nodes=["X", "Y"],
                boardLimit=2,
                passing=[],
                runs=[[2, 0, 442, 449]],
            )
        ]
    )
    graph = dict(nodes=[dict(id="X", lineId="CP", name="甲", canBoardInCandidate=True)])

    def build():
        return list(boarding_gaps(graph, table, [marker], {key: [442]}, {key: [437, 441]}))

    assert build()[0]["firstEventIds"] == [2]
    table["patterns"][0]["runs"].insert(0, [1, 0, 437, 443])
    with pytest.raises(ValueError):
        build()


def test_poster_verification_rejects_silent_retiming_and_unbound_content(tmp_path):
    (tmp_path / "images").mkdir()
    photo = tmp_path / "images" / "17.jpg"
    photo.write_bytes(b"example")
    row = dict(
        key="images/17.jpg",
        url="https://example.com/17.jpg",
        sha256=hashlib.sha256(photo.read_bytes()).hexdigest(),
        collectedAt="2026-12-27T07:00:00+00:00",
        licenseStatus="publicly_viewable_reuse_permission_pending_review",
        lineId="L8",
        station="甲",
        provider="bjsubway",
        octoberComparison="no_previous_url",
        status="sequence_aligned",
        direction="北行",
        dateGroup="工作日",
        observedCount=2,
        referenceCount=2,
        method="digit_screen",
        observedSha256=minute_digest([431, 441]),
        referenceSha256=minute_digest([431, 441]),
    )
    verify_inventory([row], tmp_path)
    with pytest.raises(ValueError):
        verify_inventory([row, row], tmp_path)
    with pytest.raises(ValueError):
        verify_inventory([{**row, "observedSha256": minute_digest([431, 442])}], tmp_path)
    with pytest.raises(ValueError):
        verify_inventory([{**row, "key": "../outside.jpg"}], tmp_path)
    photo.write_bytes(b"changed")
    with pytest.raises(ValueError):
        verify_inventory([row], tmp_path)


def test_public_poster_and_peer_evidence_can_be_audited_without_redistributing_photos():
    posters = [
        json.loads(line) for line in (PUBLIC / "poster_inventory.jsonl").read_text("utf8").splitlines()
    ]
    verify_inventory(posters)
    totals = summarize_posters(posters)
    assert totals["images"] == 2052 and totals["lines"] == 27
    assert totals["providerCounts"] == {"bjsubway": 1440, "mtr": 460, "bjmoa": 152}
    assert sum(totals["reviewCounts"].values()) == 2052
    assert totals["reviewCounts"]["sequence_aligned"] > 1800
    assert totals["octoberComparison"]["same_image"] == 1254
    assert totals["octoberComparison"]["changed_image"] == 181
    assert totals["productionPromotionAllowed"] is False
    assert totals == json.loads((PUBLIC / "poster_summary.json").read_bytes())
    data = json.loads((PUBLIC / "peer_summary.json").read_bytes())
    assert data["changed"] == 63 and data["aligned"] == 1965
    assert data["peerOnly"] == 80 and data["baselineOnly"] == 4
    assert data["productionPromotionAllowed"] is False
    assert len((PUBLIC / "peer_versions.jsonl").read_text("utf8").splitlines()) == 29
