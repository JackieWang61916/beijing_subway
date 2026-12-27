"""Render an offline lookup for reviewed station pairs. No new routing decisions."""

import argparse
import csv
import json
import re
from functools import lru_cache
from pathlib import Path

from .p0_all_pairs import DATES, SCENARIOS
from .p0_refresh import digest


@lru_cache(None)
def service_minute(value):
    match = re.fullmatch(r"(次日 )?([01]\d|2[0-3]):([0-5]\d)", value)
    if not match:
        raise ValueError(f"无法识别的站台时间 {value}")
    return (1440 if match[1] else 0) + 60 * int(match[2]) + int(match[3])


def build_lookup(path, summary):
    if (
        summary["csvSha256"] != digest(path)
        or summary["mismatches"]
        or summary["productionPromotionAllowed"] is not False
    ):
        raise ValueError("末班矩阵未经核验或内容已变更")
    names = {}
    clock_sets = {}
    n = summary["stationGroups"]
    if n * (n - 1) != summary["orderedPairs"]:
        raise ValueError("站对数量与车站数不符")
    index = [-1] * (n * n)
    header = ["起点", "终点", *[r[0] + "·" + day for r in SCENARIOS.values() for day in DATES.values()]]
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        if next(reader) != header:
            raise ValueError("末班矩阵列顺序不符")
        for row in reader:
            if len(row) != len(header) or not row[0] or not row[1]:
                raise ValueError("站点或日期不完整")
            i, j = [names.setdefault(name, len(names)) for name in row[:2]]
            if i >= n or j >= n or i == j or index[i * n + j] != -1:
                raise ValueError("站对重复或不合法")
            values = tuple(map(service_minute, row[2:]))
            if any(v > values[k % 4] for k, v in enumerate(values[4:])):
                raise ValueError("加入限制后发车时刻反而推迟")
            index[i * n + j] = clock_sets.setdefault(values, len(clock_sets))
    if len(names) != n or index.count(-1) != n:
        raise ValueError("站对有遗漏")
    return dict(
        stations=list(names),
        index=index,
        profiles=[list(r) for r in clock_sets],
        date=summary["asOf"],
        days=list(DATES.values()),
    )


def render(csv_path, metadata, output):
    data = build_lookup(csv_path, json.loads(metadata.read_bytes()))
    template = Path(__file__).with_name("p0_matrix_report.html").read_text(encoding="utf8")
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    output.write_text(template.replace("__PAYLOAD__", text), encoding="utf8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="p0_all_pairs 输出目录")
    args = parser.parse_args()
    render(
        args.directory / "latest_departures.csv",
        args.directory / "all_station_cutoffs.json",
        args.directory / "last_train.html",
    )
