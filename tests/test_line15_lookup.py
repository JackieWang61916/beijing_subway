"""The offline proof reader uses the same warnings as the app, without retiming."""

from collections import Counter
import csv
import pytest

from tools.data_pipeline.platform_evidence import ASSET, PIN, REPORTS, RELEASE
from tools.data_pipeline.p0_refresh import rows


def test_orientation_and_clock_must_both_match():
    from tools.data_pipeline.line15_lookup import bind

    event = rows(REPORTS / "event_evidence.jsonl")[0]
    first = rows(REPORTS / "first_boundary_checks.jsonl")[0]

    def make(q, t, warning):
        return dict(
            lineId="L15",
            node=q["node"],
            direction=q["direction"],
            group=q["dateGroup"],
            station="望京西",
            days=q["weekdays"],
            sourceKeys=[q["sourceKey"]],
            times=[[t, q["firstEventId"], 1, warning]],
        )

    good = make(event, event["candidate"], "站图分钟待核实")
    early = make(first, first["minute"], None)
    bind([good, early], [event], [first])
    assert early["times"][0][3] == first["message"]
    assert good["proof"][str(event["firstEventId"])] == [
        event["previousStation"],
        event["leftMinute"],
        event["betweenPrinted"],
        event["rightMinute"],
        event["nextStation"],
    ]
    for bad in (
        dict(group="工作日"),
        dict(direction="东行"),
        dict(sourceKeys=[]),
        dict(days=[5]),
        dict(times=[[event["candidate"] + 1, event["firstEventId"], 1, "待核实"]]),
    ):
        with pytest.raises(ValueError):
            bind([{**good, **bad}], [event], [])
    with pytest.raises(ValueError):
        bind([good], [event, event], [])


def test_proof_rows_and_walking_summaries_keep_unknowns_empty(tmp_path):
    from tools.data_pipeline.line15_lookup import export_review

    export_review(tmp_path)

    def read(file):
        with (tmp_path / file).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    stamps = read("event_decisions.csv")
    assert len(stamps) == 192 and len({r["首事件"] for r in stamps}) == 96
    assert sum(not x["邻站之间的站图分钟"] for x in stamps) == 80
    assert all(x["已确认真实发车"] == "" for x in stamps)
    checks = read("walking_comparison.csv")
    assert len(checks) == 10 and all(r["已核实步行秒数"] == "" for r in checks)
    assert Counter(r["可选正向估值（秒）"] for r in checks) == {"": 6, "180": 2, "210": 2}


@pytest.mark.skipif(not (RELEASE / "assets" / ASSET).exists(), reason="local data only")
def test_bound_lookup_has_no_missing_warnings():
    from tools.data_pipeline.line15_lookup import assemble

    data = assemble(RELEASE / "assets")
    assert data["reference"] == PIN
    assert len(data["columns"]) == 2114
    all_times = [r for c in data["columns"] for r in c["times"]]
    assert len(all_times) == 385915
    assert sum(bool(r[3]) for r in all_times) == 256
    assert sum(len(c.get("proof", {})) for c in data["columns"]) == 192
    assert sum(bool(r[3]) and "05:06" in r[3] for r in all_times) == 2
