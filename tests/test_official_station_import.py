import json
from pathlib import Path
from datetime import datetime

from tools.data_pipeline.official_station_import import (
    build_candidate,
    compare_record_sets,
    parse_station_csv,
    parse_station_rdf,
)


def test_parse_utf8_bom_station_csv_preserves_codes_and_order(tmp_path):
    source = tmp_path / "stations.csv"
    source.write_text(
        "\ufeff线路名称,站点编码,站点名称\n"
        "1-八通线,0103,苹果园\n"
        "1-八通线,0104,古城\n",
        encoding="utf-8",
    )

    records = parse_station_csv(source)

    assert [row["stationCode"] for row in records] == ["0103", "0104"]
    assert [row["stationName"] for row in records] == ["苹果园", "古城"]
    assert [row["sourceRowIndex"] for row in records] == [2, 3]


def test_parse_gb18030_station_csv_supports_legacy_export(tmp_path):
    source = tmp_path / "stations-gbk.csv"
    source.write_bytes(
        "线路名,站点编码,车站名\n1-八通线,0103,苹果园\n".encode("gb18030")
    )

    records = parse_station_csv(source)

    assert records[0]["lineName"] == "1-八通线"
    assert records[0]["stationName"] == "苹果园"


def test_parse_station_rdf_and_compare_zero_padded_codes(tmp_path):
    source = tmp_path / "stations.rdf"
    source.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<rdf:RDF xmlns:ex="http://example.org/ontology/"
 xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
 <rdf:Description rdf:about="urn:1">
  <ex:线路名>1-八通线</ex:线路名>
  <ex:站点编码>0103</ex:站点编码>
  <ex:车站名>苹果园</ex:车站名>
 </rdf:Description>
</rdf:RDF>""",
        encoding="utf-8",
    )

    records = parse_station_rdf(source)
    csv_records = [
        {
            "lineName": "1-八通线",
            "stationCode": "103",
            "stationName": "苹果园",
            "sourceRowIndex": 2,
        }
    ]
    comparison = compare_record_sets(csv_records, records)

    assert len(records) == 1
    assert comparison["identical"] is True
    assert comparison["codePaddingOnlyDifferences"] == 1


def test_parse_minimal_xlsx_station_sheet(tmp_path):
    import zipfile

    source = tmp_path / "stations.xlsx"
    workbook_files = {
        "[Content_Types].xml": """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>""",
        "xl/workbook.xml": """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>""",
        "xl/_rels/workbook.xml.rels": """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/></Relationships>""",
        "xl/sharedStrings.xml": """<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>线路名称</t></si><si><t>站点编码</t></si><si><t>站点名称</t></si><si><t>1号线</t></si><si><t>苹果园</t></si></sst>""",
        "xl/worksheets/sheet1.xml": """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row><row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2" t="inlineStr"><is><t>0103</t></is></c><c r="C2" t="s"><v>4</v></c></row></sheetData></worksheet>""",
    }
    with zipfile.ZipFile(source, "w") as archive:
        for name, payload in workbook_files.items():
            archive.writestr(name, payload)

    from tools.data_pipeline.official_station_import import parse_station_xlsx

    records = parse_station_xlsx(source)

    assert records[0]["lineName"] == "1号线"
    assert records[0]["stationCode"] == "0103"
    assert records[0]["stationName"] == "苹果园"


def test_build_candidate_does_not_infer_physical_station_identity():
    records = [
        {"lineName": "1号线", "stationCode": "101", "stationName": "苹果园", "sourceRowIndex": 2},
        {"lineName": "6号线", "stationCode": "601", "stationName": "苹果园", "sourceRowIndex": 3},
    ]

    candidate = build_candidate(records, "stations.csv")

    assert candidate["summary"]["recordCount"] == 2
    assert candidate["summary"]["exactStationNameCount"] == 1
    assert candidate["summary"]["physicalStationCount"] is None
    assert candidate["stationNameGroups"][0]["physicalIdentityStatus"].startswith(
        "unresolved"
    )


def test_build_candidate_records_source_provenance(tmp_path):
    source = tmp_path / "stations.csv"
    source.write_text("线路名称,站点编码,站点名称\n1号线,101,苹果园\n", encoding="utf-8")
    records = parse_station_csv(source)

    candidate = build_candidate(records, str(source))

    assert len(candidate["source"]["rawSha256"]) == 64
    assert candidate["source"]["rawFile"] == source.as_posix()
    datetime.fromisoformat(candidate["generatedAt"].replace("Z", "+00:00"))
    assert candidate["transform"]["fieldMapping"] == "data/sources/field_mapping.md"
    assert candidate["transform"]["reviewStatus"] == "candidate_unreviewed"


def test_parse_station_csv_rejects_missing_required_columns(tmp_path):
    source = tmp_path / "invalid.csv"
    source.write_text("line,code,name\n1号线,101,苹果园\n", encoding="utf-8")

    try:
        parse_station_csv(source)
    except ValueError as error:
        assert "缺少必需字段" in str(error)
    else:
        raise AssertionError("Expected missing columns to be rejected")
