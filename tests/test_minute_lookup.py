import csv
import json
from pathlib import Path

import pytest

from tools.data_pipeline.minute_lookup import assemble, export_review, render
from tools.data_pipeline.minute_review import ASSET, REPORTS, PIN
from tools.data_pipeline.p0_refresh import rows

ASSETS = Path("apps/mobile/assets")


def test_csv_and_event_ledger_have_identical_scope(tmp_path):
    export_review(tmp_path)
    with (tmp_path / "event_decisions.csv").open(encoding="utf-8-sig", newline="") as f:
        docs = list(csv.DictReader(f))
    assert len(docs) == 34 and len({(r["站位"], r["首事件"]) for r in docs}) == 34
    assert len([r for r in docs if r["采用值"] == r["站图"]]) == 28
    assert len([r for r in docs if r["采用值"] == r["原候选"]]) == 6
    assert all(r["图片 SHA-256"] and r["站图 URL"].startswith("https://") for r in docs)


@pytest.fixture(scope="module")
def data():
    if not (ASSETS / ASSET).is_file():
        pytest.skip("requires private boarding clocks")
    return assemble(ASSETS)


def test_reader_exposes_only_eligible_boardings_and_respects_page_scope(data):
    assert len(data["columns"]) == 2114 and len({c["node"] for c in data["columns"]}) == 561
    assert sum(len(c["times"]) for c in data["columns"]) == 385915
    assert data["reference"] == PIN
    published = {(r["node"], r["firstEventId"]) for r in rows(REPORTS / "unmatched_boardings.jsonl")}
    warnings = {(c["node"], e[1]) for c in data["columns"] for e in c["times"] if e[3]}
    assert published <= warnings and len(warnings) == 254
    by_id = {c["node"]: c for c in data["columns"] if c["direction"] == "南行" and 1 in c["days"]}
    assert not any(e[1] == 243119 or e[0] == 1266 for e in by_id["L4-DX:code:467"]["times"])
    assert next(e for e in by_id["L4-DX:code:465"]["times"] if e[1] == 243119)[0] == 1264
    for c in data["columns"]:
        assert c["times"] == sorted(c["times"])
        assert all(e[0] < 2880 and len(e) == 4 for e in c["times"])
        assert bool(c["sourceKeys"]) == (c["lineId"] not in ("XJ", "YZ-T1"))


def test_render_is_self_contained_and_bound_to_the_release(tmp_path, data):
    render(ASSETS, tmp_path)
    document = (tmp_path / "departures.html").read_text("utf8")
    assert "fetch(" not in document and "<script src=" not in document
    assert "__DATA__" not in document and PIN in document
    actual = json.loads(
        document.split('<script id="source" type="application/json">', 1)[1].split("</script>", 1)[0]
    )
    assert actual == data
    assert "公益西桥" in document and "站台" in document
