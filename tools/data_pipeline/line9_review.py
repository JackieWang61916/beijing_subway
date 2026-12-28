"""Render local, operator-restricted station comparisons from the verified inputs."""

import argparse
import csv
import json
from pathlib import Path

from .line9_weekend import ASSET, CHECKS, reference_view
from .p0_refresh import rows
from .p0_report import _format


def station_deltas(assets):
    base = json.loads((assets / "network_timetable.json").read_bytes())
    reference = json.loads((assets / ASSET).read_bytes())
    view = reference_view(base, reference)
    proof = {r["sourceKey"]: r for r in rows(CHECKS / "station_checks.jsonl")}
    result = []
    for old, new in zip(base["patterns"], view["patterns"], strict=True):
        if old is new:
            continue
        if old["lineId"] != "L9" or old["weekdays"] != [6, 7]:
            raise ValueError("存在计划外线路改动")
        (section,) = [s for s in reference["directions"] if s["direction"] == old["direction"]]
        for i, station in enumerate(section["stations"]):
            key = station["sourceKey"]
            source = proof.pop(key)
            entries = [
                [a[i + 2], b[i + 2], a[0], b[0]] for a, b in zip(old["runs"], new["runs"], strict=True)
            ]
            if (
                source["manualSha256"] != station["minutesSha256"]
                or source["node"] != station["node"]
                or sum(a != b for a, b, *_ in entries) != source["differentMinutes"]
            ):
                raise ValueError("差异记录与站图核验结果不符")
            result.append(
                dict(
                    station=station["station"],
                    direction=section["direction"],
                    terminal=section["terminal"]["station"],
                    sourceKey=key,
                    entries=entries,
                    official=source["officialUrl"],
                    archive=source["githubUrl"],
                    hash=source["imageSha256"],
                )
            )
    if proof:
        raise ValueError("有未追溯的站图")
    return result


def render(assets, output):
    data = station_deltas(assets)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "station_minutes.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "方向",
                "终点",
                "车站",
                "当日顺序",
                "冻结分钟",
                "复核分钟",
                "差值（分）",
                "原始首事件ID",
                "站图候选ID",
                "原图索引",
            ]
        )
        for item in data:
            for rank, (old, new, first, event) in enumerate(item["entries"], 1):
                writer.writerow(
                    [
                        item["direction"],
                        item["terminal"],
                        item["station"],
                        rank,
                        _format(old),
                        _format(new),
                        new - old,
                        first,
                        event,
                        item["sourceKey"],
                    ]
                )
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (output / "line9_weekend.html").write_text(
        template.replace("__LINE9_DATA__", payload), encoding="utf8", newline="\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    render(args.assets, args.output)
