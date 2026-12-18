import hashlib
import json
import subprocess
import sys
from urllib.parse import unquote

import pytest


NUMBERED_LINES = {f"line-{number}.html": f"{number}号线" for number in range(1, 20)}
NAMED_LINES = {
    "line-batong.html": "八通线",
    "line-cangping.html": "昌平线",
    "line-daxing.html": "大兴线",
    "line-daxingjichang.html": "大兴机场线",
    "line-fangshan.html": "房山线",
    "line-jichang.html": "首都机场线",
    "line-s1.html": "S1线",
    "line-xijiao.html": "西郊线",
    "line-yanfang.html": "燕房线",
    "line-yizhuang.html": "亦庄线",
    "Yizhuang T1 Line.html": "亦庄T1线",
}
LINE_PAGES = NUMBERED_LINES | NAMED_LINES
HEADER = "<tr><th>起始站名</th><th>目的站名</th><th>距离（米）</th></tr>"
ROW = "<tr><td>三元桥</td><td>3号航站楼</td><td>18322</td></tr>"


def _page(line, table=f"<table>{HEADER}{ROW}</table>"):
    return (
        f'<div><h1>{line}路网车站站间距信息</h1>\n'
        f'<div class="timetable"><div class="layout">{table}</div></div></div>'
        '<table><tr><td>站距栏目外的表格</td></tr></table>'
    ).encode("utf-8")


def _populate_snapshot(directory):
    for filename, line in LINE_PAGES.items():
        (directory / filename).write_bytes(_page(line))


def _run_converter(snapshot, output):
    return subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "tools.data_pipeline.operator_distances",
            "--html-dir",
            str(snapshot),
            "--retrieved-on",
            "2026-12-08",
            "--output",
            str(output),
        ],
        capture_output=True,
        encoding="utf-8",
    )


def test_offline_conversion_requires_every_source_page_and_records_provenance(tmp_path):
    _populate_snapshot(tmp_path)
    output = tmp_path / "distances.json"

    command = _run_converter(tmp_path, output)

    assert command.returncode == 0, command.stderr
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["formatVersion"] == 1
    assert payload["retrievedOn"] == "2026-12-08"
    assert payload["licenseStatus"] == "review_pending"
    assert payload["directionSemantics"] == "published_table_order"
    assert len(payload["lines"]) == 30
    assert {line["lineName"] for line in payload["lines"]} == set(LINE_PAGES.values())
    tram = next(line for line in payload["lines"] if line["lineName"] == "亦庄T1线")
    assert tram["heading"] == "亦庄T1线路网车站站间距信息"
    root = "https://www.mtr.bj.cn/service/line/distable/"
    assert tram["sourceUrl"] == root + "Yizhuang%20T1%20Line.html"
    source = tmp_path / unquote(tram["sourceUrl"].removeprefix(root))
    assert tram["rawSha256"] == hashlib.sha256(source.read_bytes()).hexdigest()

    first_result = output.read_bytes()
    command = _run_converter(tmp_path, output)
    assert command.returncode == 0, command.stderr
    assert output.read_bytes() == first_result


def test_invalid_source_page_does_not_replace_existing_output(tmp_path):
    _populate_snapshot(tmp_path)
    (tmp_path / "line-19.html").write_bytes(_page("18号线"))
    output = tmp_path / "distances.json"
    output.write_bytes(b"prior output")

    command = _run_converter(tmp_path, output)

    assert command.returncode != 0
    assert "line-19.html" in command.stderr
    assert output.read_bytes() == b"prior output"


def test_missing_source_page_does_not_create_output(tmp_path):
    _populate_snapshot(tmp_path)
    (tmp_path / "line-19.html").unlink()
    output = tmp_path / "distances.json"

    command = _run_converter(tmp_path, output)

    assert command.returncode != 0
    assert "line-19.html" in command.stderr
    assert not output.exists()


def test_parser_preserves_directed_rows_across_layout_tables():
    from tools.data_pipeline.operator_distances import parse_distance_page

    content = _page(
        "首都机场线",
        f"<table><thead>{HEADER}</thead><tbody>{ROW}</tbody></table>"
        f"<table>{HEADER.replace('th>', 'td>')}"
        "<tr><td> 3号航站楼 </td><td><span>2号</span>航站楼</td><td>7243</td></tr>"
        "<tr><td>2号航站楼</td><td> 三元桥 </td><td>20738</td></tr></table>",
    )

    heading, rows = parse_distance_page(content, "首都机场线")

    assert heading == "首都机场线路网车站站间距信息"
    assert rows == [
        {"fromStation": "三元桥", "toStation": "3号航站楼", "distanceM": 18322},
        {"fromStation": "3号航站楼", "toStation": "2号航站楼", "distanceM": 7243},
        {"fromStation": "2号航站楼", "toStation": "三元桥", "distanceM": 20738},
    ]


@pytest.mark.parametrize("bad_value", ["", "0", "-3", "12米"])
def test_parser_rejects_malformed_distance_in_active_table(bad_value):
    from tools.data_pipeline.operator_distances import parse_distance_page

    table = f"<table>{HEADER}{ROW.replace('18322', bad_value)}</table>"

    with pytest.raises(ValueError):
        parse_distance_page(_page("首都机场线", table), "首都机场线")


def test_parser_rejects_unclosed_second_table_instead_of_returning_partial_data():
    from tools.data_pipeline.operator_distances import parse_distance_page

    two_tables = f"<table>{HEADER}{ROW}</table><table>{HEADER}{ROW}"

    with pytest.raises(ValueError):
        parse_distance_page(_page("首都机场线", two_tables), "首都机场线")
