"""Exhaustively check latest platform departures on the local Beijing service graph.

The public report contains counts and digests only. All OD clocks and
the exact replay inputs remain in the private research archive.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from .last_train_reference import reverse_reachability
from .line9_weekend import ASSET
from .line10_loop import ASSET as LOOP_ASSET, DATE as LOOP_DATE
from .departure_review import ASSET as DEPARTURE_ASSET
from .minute_review import ASSET as MINUTE_ASSET, REVIEW_DATE
from .platform_evidence import ASSET as PLATFORM, reviewed_view
from .p0_refresh import ARCHIVE, DATE, digest, encode
from .p0_report import DAYS, _format, _run_engine

SCENARIOS = {
    "standard": ("默认", 300, 0, False),
    "cautious": ("避开争议上车", 300, 0, True),
    "margin": ("每次预留2分钟", 300, 120, False),
    "slow_walk": ("未知步行按15分钟", 900, 0, False),
}
DATES = {1: "周一至周四", 5: "周五", 6: "周六", 7: "周日"}


def compute(table, groups, day, unknown, margin, strict):
    ids = [g["ids"] for g in groups]
    for earliest in (1080, 465, 0):
        latest = []
        reverse_reachability(
            table,
            ids,
            day,
            [earliest],
            all_latest=latest,
            unknown=unknown,
            margin=margin,
            avoid_disputed=strict,
        )
        if all(m is not None for i, row in enumerate(latest) for j, m in enumerate(row) if i != j):
            return latest
    raise ValueError(f"日组 {day} 中即使回溯至首班仍有不可达站对，需单独核验")


def verify_day(assets, work, scenario, day, groups, table, base, *, estimates=False, directional_trial=False):
    name, unknown, margin, strict = SCENARIOS[scenario]
    names = [g["name"] for g in groups]
    matrix = compute(table, groups, day, unknown, margin, strict)
    probe = dict(names=names, rows=matrix, day=day, unknown=unknown, buffer=margin, avoidDisputed=strict)
    if estimates and directional_trial:
        raise ValueError("两个可选估值需要分别核验")
    if estimates:
        probe["estimates"] = True
    if directional_trial:
        probe["directionalTrial"] = True
    stem = f"{scenario}-{day}"
    reply = _run_engine(assets, work, [], [], stem, certify=[probe])
    (certificate,) = reply["certificates"]
    total = len(groups) * (len(groups) - 1)
    if certificate["checks"] != 2 * total or certificate["day"] != day:
        raise ValueError("正向验证未完整覆盖末班及下一分钟")
    changes, largest, min_time, max_time = 0, 0, 2880, 0
    for i, row in enumerate(matrix):
        for j, minute in enumerate(row):
            if i == j:
                continue
            min_time = min(min_time, minute)
            max_time = max(max_time, minute)
            if base is None:
                continue
            advance = base[i][j] - minute
            if advance < 0:
                raise ValueError(f"增加约束后可达性反而提高 {names[i]} → {names[j]}")
            changes += int(advance > 0)
            largest = max(largest, advance)
    item = dict(
        scenario=scenario,
        label=name,
        day=day,
        originDestinationPairs=total,
        firstCutoff=min_time,
        lastCutoff=max_time,
        earlierThanDefault=changes,
        maxAdvanceMinutes=largest,
        checks=certificate["checks"],
        mismatches=0,
        forwardSearches=certificate["forwardSearches"],
        matrixSha256=hashlib.sha256(encode(probe)).hexdigest(),
    )
    print(stem, total, changes, largest, certificate["forwardSearches"], flush=True)
    return matrix, item


def load_schedules(assets):
    files = ["network_timetable.json", "beijing_route_candidate.json"]
    files.extend(name for name in (ASSET, LOOP_ASSET, DEPARTURE_ASSET, MINUTE_ASSET, PLATFORM) if (assets / name).is_file())
    signatures = {name: digest(assets / name) for name in files}
    return reviewed_view(assets), signatures


def run(assets, work):
    work.mkdir(parents=True, exist_ok=True)
    groups = _run_engine(assets, work, [], [], "groups")["groups"]
    names = [g["name"] for g in groups]
    if len(set(names)) != len(groups):
        raise ValueError("存在同名站组，需补充站点编号")
    table, signatures = load_schedules(assets)
    reports = []
    matrices = {}
    for scenario in SCENARIOS:
        for day in DAYS:
            base = matrices.get(("standard", day))
            matrix, info = verify_day(assets, work, scenario, day, groups, table, base)
            matrices[scenario, day] = matrix
            reports.append(info)
    if any(
        (assets / name).exists() != (name in signatures) for name in (ASSET, LOOP_ASSET, DEPARTURE_ASSET, MINUTE_ASSET, PLATFORM)
    ) or any(digest(assets / name) != value for name, value in signatures.items()):
        raise ValueError("核验过程中时刻版本发生改变，取消输出")
    out = work / "latest_departures.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["起点", "终点", *[SCENARIOS[key][0] + "·" + DATES[day] for key, day in matrices]])
        for i, a in enumerate(names):
            for j, b in enumerate(names):
                if i != j:
                    writer.writerow([a, b, *[_format(matrix[i][j]) for matrix in matrices.values()]])
    totals = dict(
        schema="metromind.latest_departure_checks.v1",
        asOf=REVIEW_DATE if MINUTE_ASSET in signatures else LOOP_DATE if LOOP_ASSET in signatures else DATE,
        sourceSha256=signatures,
        productionPromotionAllowed=False,
        physicalTripIdentity="not_proven",
        timeBasis="platform_service_minute",
        stationGroups=len(groups),
        orderedPairs=len(groups) * (len(groups) - 1),
        baselineDatePairs=len(DAYS) * len(groups) * (len(groups) - 1),
        rows=reports,
        checks=sum(r["checks"] for r in reports),
        mismatches=0,
        csvSha256=digest(out),
        csvBytes=out.stat().st_size,
    )
    (work / "all_station_cutoffs.json").write_text(
        json.dumps(totals, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--work", type=Path, default=ARCHIVE / "all-pairs")
    args = parser.parse_args()
    print(run(args.assets, args.work)["checks"])
