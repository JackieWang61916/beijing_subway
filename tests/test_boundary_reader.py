from pathlib import Path
from copy import deepcopy
import json
import pytest

from tools.data_pipeline.boundary_audit import BASE, RELEASE, OUT, verify
from tools.data_pipeline.p0_refresh import rows, digest


def test_offline_reader_checks_scope_date_and_node():
    from tools.data_pipeline.boundary_reader import attach

    r = next(r for r in rows(OUT / "boundaries.jsonl") if r["station"] == "复兴门" and r["day"] == 1)
    c = dict(
        station=r["station"],
        node=r["node"],
        direction=r["direction"],
        group=r["dateGroup"],
        days=[1, 2, 3, 4, 5],
        sourceKeys=[r["poster"]],
        times=[[r["candidateFirst"], r["firstEvents"][0]], [r["candidateLast"], r["lastEvents"][0]]],
    )
    out = deepcopy(c)
    attach([out], [r], [])
    assert out["boundaries"]["1"]["officialFirst"] == 308
    assert out["times"] == c["times"]
    for patch in (
        dict(days=[6, 7]),
        dict(node="L2:code:1"),
        dict(direction="东行"),
        dict(times=[[1, 1]]),
    ):
        with pytest.raises(ValueError):
            attach([{**c, **patch}], [r], [])
    with pytest.raises(ValueError):
        attach([c], [r, r], [])


def test_public_reader_and_workbench_have_four_states():
    for i, scene in enumerate(("departures", "first-last", "cutoffs", "walk"), 9):
        source = Path(f"design/{i:02d}-{scene}.html").read_text("utf8")
        assert (
            f'data-scene="{scene}"' in source
            and "metro-review-data" in source
            and "metro-lookup" in source
        )
    assert "metro-review-data.html" in Path(".gitignore").read_text("utf8")
    survey = verify()
    assert survey["unchangedImages"] == 168
    assert survey["missingPanelBoardings"] == 5109


@pytest.mark.skipif(not (RELEASE / "sqlite/manifest.json").exists(), reason="local research data")
def test_offline_pair_lookup_and_station_counts():
    from tools.data_pipeline.boundary_reader import prepare

    data = prepare(RELEASE)
    assert len(data["departures"]["columns"]) == 2114
    assert sum(len(q.get("boundaries", {})) for q in data["departures"]["columns"]) == 142
    assert sum(bool(q.get("missing")) for q in data["departures"]["columns"]) == 46
    assert len(data["matrix"]["stations"]) == 440 and len(data["matrix"]["trial"]) == 1816
    assert len(data["matrix"]["walking"]) == 40
    assert digest(BASE / "latest_departures.csv") == digest(RELEASE / "latest_departures.csv")


@pytest.mark.skipif(not (RELEASE / "sqlite/manifest.json").exists(), reason="local snapshots")
def test_all_published_scopes_include_terminal_and_short_workings():
    from tools.data_pipeline.boundary_reader import prepare

    payload = prepare(RELEASE)["departures"]
    assert len(payload["colors"]) == 29
    assert len(payload["published"]) == 4168
    assert "XJ|巴沟|进城|1" not in payload["published"]
    assert "YZ-T1|定海园|西南行|1" not in payload["published"]
    assert payload["published"]["L1-BT|复兴门|西行|1"] == [308, 1435, 1414, "苹果园", [["古城", 1435]]]
    assert payload["published"]["DAE|大兴机场|进城|7"][1] == 1410
    assert payload["published"]["DAE|大兴新城|进城|7"][1] == 1422


def test_workbench_restores_only_pinned_export(tmp_path):
    from tools.data_pipeline.boundary_reader import restore
    from tools.data_pipeline.boundary_delivery import LOCAL

    if not LOCAL.exists() or not (RELEASE / "departures.html").exists():
        pytest.skip("local delivery required")
    target = tmp_path / "metro-review-data.html"
    restore(RELEASE / "departures.html", target)
    assert target.read_text("utf8").startswith('<script type="application/octet-stream"')
    previous = target.read_bytes()
    other = tmp_path / "departures.html"
    other.write_bytes((RELEASE / "departures.html").read_bytes() + b"x")
    with pytest.raises(ValueError):
        restore(other, target)
    assert target.read_bytes() == previous


def test_scenarios_are_written_outside_historical_release(monkeypatch, tmp_path):
    from tools.data_pipeline.boundary_reader import scenarios
    from tools.data_pipeline import network_route_quality

    calls = []

    def record(assets, work, standard, *, directional_trial=False, report_dir=None):
        assert report_dir == tmp_path / "cert"
        assert standard == BASE and assets == BASE / "assets"
        calls.append((work.name, directional_trial))

    monkeypatch.setattr(network_route_quality, "certify", record)
    scenarios(tmp_path)
    assert calls == [("estimates", False), ("directional", True)]
