"""Mixed versions must not be paired by nearest clock or promoted to measured service."""

from collections import Counter
import json

import pytest

from tools.data_pipeline.line15_evidence import align_column, audit_chain, compare_panel_versions
from tools.data_pipeline.platform_evidence import REPORTS, WORK, ASSET, PIN
from tools.data_pipeline.p0_refresh import rows, digest


def test_the_full_column_is_required_to_identify_a_historical_version():
    old = [300, 307, 314, 321, 328]
    new = [300, 308, 316, 324]
    assert compare_panel_versions(old, old, new) == "earlier_sequence"
    assert compare_panel_versions(new, old, new) == "later_sequence"
    assert compare_panel_versions([300, 302, 314, 321, 328], old, new) == "neither_sequence"
    assert compare_panel_versions(new, new, new) == "unchanged"
    with pytest.raises(ValueError):
        compare_panel_versions([300, 307, 307, 321, 328], old, new)


def test_unique_print_between_consecutive_neighbors_still_does_not_confirm_a_train():
    # Old times on either bound are not interior, nor may two old trains be
    # merged to fit new ranks. The projected clock is never overwritten.
    active = [(300, 100), (308, 101), (316, 102), (324, 103)]
    lo = [297, 305, 313, 321]
    hi = [302, 310, 318, 326]
    old = [300, 307, 313, 318, 324]
    decisions = align_column(active, lo, hi, old, [101, 102])
    assert [q["firstEventId"] for q in decisions] == [101, 102]
    assert [q["betweenPrinted"] for q in decisions] == [[307], []]
    assert [(q["candidate"], q["disposition"]) for q in decisions] == [
        (308, "unconfirmed_other_print"),
        (316, "no_compatible_print"),
    ]
    assert all(q["retimed"] is False and q["observedDeparture"] is None for q in decisions)
    for bad in [old[:2] + [309] + old[2:], old[1:], old[::-1]]:
        with pytest.raises(ValueError):
            align_column(active, lo, hi, bad, [101, 102])
    for left, right in [(lo[:-1], hi), (hi, lo), ([297, 308, 313, 321], hi)]:
        with pytest.raises(ValueError):
            align_column(active, left, right, old, [101, 102])
    with pytest.raises(ValueError):
        align_column(active, lo, hi, old, [101])
    with pytest.raises(ValueError):
        align_column([(300, 100), (308, 101), (316, 101), (324, 103)], lo, hi, old, [101, 102])


def test_chain_must_use_its_own_direction_and_reject_skipped_or_reordered_neighbors():
    p = dict(
        lineId="L15",
        direction="东行",
        dateGroup="双休日",
        weekdays=[6, 7],
        routeNames=["全程车"],
        nodes=["A", "B", "C", "D", "E"],
        passing=[],
        boardLimit=5,
    )
    run = [101, 0, 300, 303, 306, 309, 312]
    book = {"A": [300, 305], "C": [306, 311]}
    assert audit_chain(p, run, "东行", {"B", "D"}, book) == 2
    for other in (
        dict(direction="西行"),
        dict(dateGroup="工作日"),
        dict(weekdays=[6]),
        dict(passing=[2]),
        dict(routeNames=["马泉营出库车"]),
        dict(boardLimit=4),
    ):
        with pytest.raises(ValueError):
            audit_chain({**p, **other}, run, "东行", {"B", "D"}, book)
    with pytest.raises(ValueError):
        audit_chain(p, run, "东行", {"B", "D"}, {**book, "C": [305, 311]})


def test_all_192_events_have_bidirectional_witnesses_but_no_new_clock():
    data = rows(REPORTS / "event_evidence.jsonl")
    assert len(data) == 192 and len({r["firstEventId"] for r in data}) == 96
    assert Counter(q["direction"] for q in data) == {"东行": 96, "西行": 96}
    assert Counter(q["disposition"] for q in data) == {
        "no_compatible_print": 80,
        "unconfirmed_other_print": 112,
    }
    assert Counter(Counter(q["firstEventId"] for q in data).values()) == {2: 96}
    assert all(q["dateGroup"] == "双休日" and q["weekdays"] == [6, 7] for q in data)
    assert all(
        q["leftMinute"] < q["candidate"] < q["rightMinute"]
        and all(q["leftMinute"] < m < q["rightMinute"] for m in q["betweenPrinted"])
        for q in data
    )
    assert all(
        not r["retimed"]
        and r["observedDeparture"] is None
        and r["warning"]
        and not r["physicalTripConfirmed"]
        for r in data
    )
    assert all(r["candidate"] == r["peerDerived"] for r in data)
    assert sum(q["otherStopsChecked"] for q in rows(REPORTS / "chain_checks.jsonl")) == 1632
    old = rows(REPORTS.parent / "minute_review_2026-12-31/unmatched_boardings.jsonl")
    assert {(r["firstEventId"], r["node"], r["candidate"]) for r in data} == {
        (r["firstEventId"], r["node"], r["minute"]) for r in old if r["lineId"] == "L15"
    }


def test_station_evidence_includes_all_76_panels_and_westbound_outliers():
    panels = rows(REPORTS / "station_checks.jsonl")
    assert len(panels) == len({r["sourceKey"] for r in panels}) == 76
    assert len({(r["station"], r["direction"], r["dateGroup"]) for r in panels}) == 76
    assert len({r["station"] for r in panels}) == 20
    q = [r for r in panels if r["target"]]
    assert len(q) == 4 and all(x["version"] == "earlier_sequence" for x in q)
    assert all(
        (x["printedCount"], x["boardingCount"], x["commonCount"], x["candidateOnly"], x["posterOnly"])
        == (158, 150, 102, 48, 56)
        for x in q
    )
    assert sum(1 for r in panels if not r["octoberSameBytes"]) == 4
    assert all(r["octoberSameBytes"] for r in panels if r["dateGroup"] == "双休日")
    assert sum(x["secondArchiveMatches"] for x in panels) == 70
    differences = rows(REPORTS / "derived_outliers.jsonl")
    assert {(q["station"], q["kept"], q["derived"]) for q in differences} == {
        ("望京西", 307, 306),
        ("望京西", 347, 346),
        ("奥林匹克公园", 317, 318),
        ("奥林匹克公园", 357, 358),
    }
    assert all(q["retimed"] is False and q["direction"] == "西行" for q in differences)
    assert all(r["kept"] not in (306, 346, 318, 358) for r in differences)
    summary = json.loads((REPORTS / "summary.json").read_bytes())
    assert summary["referenceSha256"] == PIN
    assert not summary["serviceMonthProven"] and not summary["productionPromotionAllowed"]


def test_provenance_manifest_covers_current_and_historical_artifacts():
    from tools.data_pipeline.line15_sources import verify_public

    verify_public(REPORTS)
    files = {r["key"]: r for r in rows(REPORTS / "receipts.jsonl")}
    assert all(r["url"].startswith("https://") and r["licenseStatus"] for r in files.values())
    assert len([k for k in files if k.startswith("git/october/")]) == 76
    assert len([k for k in files if k.startswith("images/")]) == 76
    assert len([k for k in files if k.startswith("official/detail/")]) == 20
    assert not any("token=" in q["url"] for q in files.values())
    assert all(r["sha256"] and r["collectedAt"].startswith("2026-12") for r in files.values())
    assert len(rows(REPORTS / "first_boundary_checks.jsonl")) == 2
    assert len(rows(REPORTS / "station_version_history.jsonl")) == 12


def test_originals_rebuild_the_shipped_digest():
    if not (WORK / "sources/git/current/line15.json5").is_file():
        pytest.skip("operator files stay local")
    from tools.data_pipeline.line15_sources import build
    from tools.data_pipeline.p0_refresh import encode

    result = build(WORK)
    assert encode(result["reference"]) == (WORK / ASSET).read_bytes()
    assert digest(WORK / ASSET) == PIN
    assert result["summary"] == json.loads((REPORTS / "summary.json").read_bytes())
