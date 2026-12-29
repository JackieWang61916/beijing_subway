import copy
import json
from pathlib import Path

import pytest

from tools.data_pipeline.departure_lookup import build_lookup, render
from tools.data_pipeline.departure_review import ASSET, REPORTS
from tools.data_pipeline.p0_refresh import rows

ASSETS = Path("apps/mobile/assets")


def test_held_boundary_and_adopted_minute_must_not_share_the_same_treatment(tmp_path):
    if not (ASSETS / ASSET).exists():
        pytest.skip("requires the reviewed local package")
    data = build_lookup(ASSETS)
    assert len(data["panels"]) == 78
    assert sum(len(q["clock"]) for q in data["panels"]) == 12256
    changes = [cell for q in data["panels"] for cell in q["clock"] if cell[0] != cell[1]]
    assert len(changes) == 411 and sum(c[2] == c[1] for c in changes) == 405
    assert all(cell[2] in (cell[0], cell[1]) for cell in changes)
    west = next(q for q in data["panels"] if q["key"] == "images/514.jpg")
    assert west["clock"][0][:3] == [334, 335, 334]
    assert west["clock"][1][:3] == [341, 342, 342]
    assert west["clock"][-1][:3] == [1434, 1435, 1434]
    path = tmp_path / "departures.html"
    render(ASSETS, tmp_path)
    body = path.read_text("utf8")
    assert "__DATA__" not in body and "<script src=" not in body
    assert (tmp_path / "event_decisions.csv").read_bytes().startswith(b"\xef\xbb\xbf")
    assert len((tmp_path / "event_decisions.csv").read_text("utf-8-sig").splitlines()) == 412


def test_lookup_rejects_wrong_sources():
    if not (ASSETS / ASSET).exists():
        pytest.skip("requires the reviewed local package")
    records = rows(REPORTS / "station_evidence.jsonl")
    for key in ["imageSha256", "observedMinutesSha256", "baselineMinutesSha256"]:
        bad = copy.deepcopy(records)
        bad[0][key] = "0" * 64
        with pytest.raises(ValueError):
            build_lookup(ASSETS, records=bad)
