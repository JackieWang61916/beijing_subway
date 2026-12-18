import hashlib
import json

import pytest


@pytest.fixture
def map_fixture(tmp_path):
    xml_path = tmp_path / "beijing.xml"
    xml_path.write_text(
        """<sw c="北京">
  <l lb="1号线八通线" lcode="01" loop="false">
    <p st="true" n="0" lb="古城" scode="0104" x="10" y="20"/>
    <p st="false" n="1" x="15.5" y="22"/>
    <p st="true" n="2" lb="八角游乐园" scode="0105" x="30" y=" 25 " iu="false"/>
  </l>
  <l lb="亦庄T1线" lcode="79" loop="false">
    <p st="true" n="0" lb="古城" scode=" 0791 " x="5" y="6"/>
    <p st="true" n="1" lb="老观里" scode="" x="8" y="9" iu="false"/>
  </l>
</sw>""",
        encoding="utf-8",
    )
    (tmp_path / "source.json").write_text(
        json.dumps(
            {
                "source_id": "beijing_subway_operator_map",
                "source_url": "https://map.bjsubway.com/subwaymap/beijing.xml?v=20260630",
                "provider": "北京市地铁运营有限公司",
                "collected_at": "2026-12-08T14:00:00+08:00",
                "license_status": "pending_review",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return xml_path


def test_operator_map_preserves_station_order_geometry_and_source_codes(map_fixture):
    from tools.data_pipeline.operator_map import build_operator_map

    document = build_operator_map(map_fixture)
    first, second = document["lines"]
    assert (first["lineName"], first["lineCode"]) == ("1号线八通线", "01")
    assert [
        (station["sequenceIndex"], station["stationName"], station["stationCode"])
        for station in first["stations"]
    ] == [(1, "古城", "0104"), (2, "八角游乐园", "0105")]
    assert [
        (point["x"], point["y"], point["stationSequenceIndex"])
        for point in first["schematicGeometry"]
    ] == [(10, 20, 1), (15.5, 22, None), (30, 25, 2)]
    assert first["schematicGeometry"][1]["sourceAttributes"]["n"] == "1"
    assert document["summary"]["lineStationCount"] == 4
    assert second["stations"][0]["stationName"] == "古城"
    assert second["stations"][0]["stationCode"] == " 0791 "
    assert second["stations"][1]["stationCode"] is None
    assert second["stations"][1]["sourceAttributes"]["scode"] == ""


def test_operator_map_keeps_provenance_and_does_not_classify_raw_status(map_fixture):
    from tools.data_pipeline.operator_map import build_operator_map

    document = build_operator_map(map_fixture)
    assert document["source"]["sha256"] == hashlib.sha256(map_fixture.read_bytes()).hexdigest()
    assert document["source"]["url"].startswith("https://map.bjsubway.com/")
    assert document["source"]["licenseStatus"] == "pending_review"
    assert document["coordinateSystem"]["type"] == "operator_schematic"
    first = document["lines"][0]
    assert "isLoop" not in first
    assert first["sourceAttributes"]["loop"] == "false"
    station = first["stations"][1]
    assert station["sourceAttributes"]["iu"] == "false"
    assert "operationalStatus" not in station
    assert "physicalStationId" not in station


def test_operator_map_rejects_non_finite_coordinate(map_fixture):
    from tools.data_pipeline.operator_map import build_operator_map

    map_fixture.write_text(
        map_fixture.read_text(encoding="utf-8").replace('x="15.5"', 'x="nan"'),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="坐标"):
        build_operator_map(map_fixture)
