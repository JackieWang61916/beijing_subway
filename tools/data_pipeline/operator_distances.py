"""Collect published Beijing rail station distances as local source evidence."""

from __future__ import annotations

import argparse
import hashlib
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import TypedDict
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

from tools.data_pipeline.official_station_import import _atomic_json_write


_BASE_URL = "https://www.mtr.bj.cn/service/line/distable/"
_LINE_PAGES = {
    **{f"{number}号线": f"line-{number}.html" for number in range(1, 20)},
    "八通线": "line-batong.html",
    "亦庄线": "line-yizhuang.html",
    "大兴线": "line-daxing.html",
    "昌平线": "line-cangping.html",
    "房山线": "line-fangshan.html",
    "首都机场线": "line-jichang.html",
    "S1线": "line-s1.html",
    "燕房线": "line-yanfang.html",
    "西郊线": "line-xijiao.html",
    "大兴机场线": "line-daxingjichang.html",
    "亦庄T1线": "Yizhuang T1 Line.html",
}
_HEADER = ["起始站名", "目的站名", "距离（米）"]


class DistanceRow(TypedDict):
    fromStation: str
    toStation: str
    distanceM: int


class DistancePage(TypedDict):
    lineName: str
    heading: str
    sourceUrl: str
    rawSha256: str
    distances: list[DistanceRow]


class _DistanceHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.headings: list[str] = []
        self.tables: list[list[list[str]]] = []
        self.timetable_count = 0
        self.div_depth = 0
        self.heading: list[str] | None = None
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.table: list[list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "h1":
            self.heading = []
        if tag == "div":
            if self.div_depth == 0:
                classes = (dict(attrs).get("class") or "").split()
                if "timetable" in classes:
                    self.timetable_count += 1
                    self.div_depth = 1
            else:
                self.div_depth += 1
        if self.div_depth == 0:
            return
        if tag == "table":
            if self.table is not None:
                raise ValueError("站间距表中出现嵌套表格")
            self.table = []
        elif self.table is not None and tag == "tr":
            if self.row is not None:
                raise ValueError("站间距表中的上一行未闭合")
            self.row = []
        elif self.row is not None and tag in ("th", "td"):
            if self.cell is not None:
                raise ValueError("站间距表中的上一单元格未闭合")
            self.cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1" and self.heading is not None:
            self.headings.append("".join(self.heading).strip())
            self.heading = None
        if self.div_depth == 0:
            return
        if tag == "div":
            self.div_depth -= 1
            if self.div_depth == 0 and self.table is not None:
                raise ValueError("站间距区域内存在未闭合的表格")
        elif tag in ("th", "td") and self.cell is not None and self.row is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            if self.cell is not None:
                raise ValueError("站间距行内存在未闭合的单元格")
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            if self.row is not None:
                raise ValueError("站间距表内存在未闭合的行")
            self.tables.append(self.table)
            self.table = None

    def handle_data(self, data: str) -> None:
        if self.heading is not None:
            self.heading.append(data)
        if self.cell is not None:
            self.cell.append(data)


def parse_distance_page(raw: bytes, expected_line: str) -> tuple[str, list[DistanceRow]]:
    """Read the labelled timetable tables in their published row and edge order."""
    parser = _DistanceHTML()
    parser.feed(raw.decode("utf-8-sig"))
    parser.close()

    expected_heading = f"{expected_line}路网车站站间距信息"
    if parser.headings != [expected_heading]:
        raise ValueError(f"预期标题 {expected_heading}，实际得到 {parser.headings!r}")
    if parser.timetable_count != 1 or parser.div_depth or not parser.tables:
        raise ValueError("未找到完整且唯一的站间距区域")

    distances: list[DistanceRow] = []
    for table in parser.tables:
        if len(table) < 2 or table[0] != _HEADER:
            raise ValueError("站间距表缺少预期表头或数据")
        for row in table[1:]:
            if len(row) != 3:
                raise ValueError(f"站间距行应包含三个字段 {row!r}")
            start, end, metres = row
            if not start or not end or not re.fullmatch(r"[0-9]+", metres) or int(metres) <= 0:
                raise ValueError(f"站间距行的站名或米数无效 {row!r}")
            distances.append({"fromStation": start, "toStation": end, "distanceM": int(metres)})
    return expected_heading, distances


def fetch_html(url: str) -> bytes:
    """Fetch only the public HTML response for a source page."""
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html"})
    with urlopen(request, timeout=20) as response:
        if response.headers.get_content_type() != "text/html":
            raise ValueError(f"站间距来源未返回 HTML {response.headers.get_content_type()}")
        return response.read()


def collect_distance_pages(read_html: Callable[[str], bytes]) -> list[DistancePage]:
    """Return the complete source set, raising on any failed or mislabelled page."""
    pages: list[DistancePage] = []
    for line, filename in _LINE_PAGES.items():
        url = _BASE_URL + quote(filename)
        try:
            raw = read_html(url)
            heading, distances = parse_distance_page(raw, line)
        except (OSError, ValueError) as error:
            raise ValueError(f"{line} {url}: {error}") from error
        pages.append(
            {
                "lineName": line,
                "heading": heading,
                "sourceUrl": url,
                "rawSha256": hashlib.sha256(raw).hexdigest(),
                "distances": distances,
            }
        )
    return pages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html-dir", type=Path, help="Read saved HTML pages by original filename.")
    parser.add_argument("--retrieved-on", type=date.fromisoformat, help="Source retrieval date in YYYY-MM-DD.")
    parser.add_argument(
        "--output", type=Path, default=Path("data/normalized/official_operator_distances.json")
    )
    args = parser.parse_args()
    if args.html_dir is not None and args.retrieved_on is None:
        parser.error("--html-dir requires the original --retrieved-on date")

    def read_html(url: str) -> bytes:
        if args.html_dir is None:
            return fetch_html(url)
        return (args.html_dir / unquote(url.removeprefix(_BASE_URL))).read_bytes()

    retrieved_on = args.retrieved_on or datetime.now(timezone(timedelta(hours=8))).date()
    try:
        pages = collect_distance_pages(read_html)
        _atomic_json_write(
            args.output,
            {
                "formatVersion": 1,
                "retrievedOn": retrieved_on.isoformat(),
                "sourcePublisher": "北京京港地铁有限公司",
                "licenseStatus": "review_pending",
                "sourceConfidence": "operator_published",
                "licenseSourceUrl": "https://www.mtr.bj.cn/statement/",
                "licenseNote": "官网公开站间距，法律声明保留网站内容权利并限制商业复制、发行。快照用于本地核对，再发布许可待核实。",
                "directionSemantics": "published_table_order",
                "lines": pages,
            },
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
