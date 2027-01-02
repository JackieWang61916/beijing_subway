"""Render an offline lookup for reviewed station pairs. No new routing decisions."""

import argparse
import csv
import json
import re
from functools import lru_cache
from pathlib import Path

from .p0_all_pairs import DATES, SCENARIOS
from .p0_refresh import digest, rows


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


def add_estimates(data, path, report, baseline):
    n = len(data["stations"])
    if (
        report["mismatches"]
        or report["productionPromotionAllowed"] is not False
        or report["sourceSha256"] != baseline["sourceSha256"]
        or report["measured"] is not False
        or report["defaultEnabled"] is not False
        or report["checks"] != 8 * n * (n - 1)
        or digest(path) != report["csvSha256"]
    ):
        raise ValueError("分时估值与基准版本不匹配")
    lookup = {name: i for i, name in enumerate(data["stations"])}
    changes = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        if next(reader) != [
            "日期组",
            "起点",
            "终点",
            "默认最晚站台时间",
            "方向试算最晚站台时间" if report.get("scenario")=="directional_trial" else "分时估算最晚站台时间",
            "差值（分）",
        ]:
            raise ValueError("分时差异列不完整")
        for group, a, b, x, y, delta in reader:
            idx = lookup[a] * n + lookup[b]
            day = data["days"].index(group)
            position = 4 * idx + day
            before, after = service_minute(x), service_minute(y)
            if (
                a == b
                or position in changes
                or after <= before
                or int(delta) != after - before
                or data["profiles"][data["index"][idx]][day] != before
            ):
                raise ValueError("分时估值对应的日期或末班基准错误")
            changes[position] = after
    if len(changes) != report["changedDatePairs"] or len({k // 4 for k in changes}) != report["changedOD"]:
        raise ValueError("分时估值覆盖数不符合核验结果")
    return changes


def add_cutoff_notices(data, changes, paths):
    names = {n: i for i, n in enumerate(data["stations"])}

    def key(r):
        return r["origin"], r["destination"], r["day"]

    by_key = {key(r): r for r in paths}
    if len(changes) != len(paths) or len(paths) != len(by_key):
        raise ValueError("差值与行程数量不符")
    found = {}
    for r in changes:
        a, b, d = key(r)
        if (a, b, d) not in by_key or a not in names or b not in names or a == b or d not in DATES:
            raise ValueError("差值与行程的站对不符")
        proof = by_key.pop((a, b, d))
        index = names[a] * len(names) + names[b]
        day = list(DATES).index(d)
        if (
            r["mode"] != "standard"
            or proof["mode"] != "standard"
            or data["profiles"][data["index"][index]][day] != r["after"]
            or r["after"] - r["before"] != proof["delta"]
            or not proof["firstEventIds"]
        ):
            raise ValueError("末班变化未对应默认站台分钟与已核验行程")
        found[4 * index + day] = [r["before"], proof["waitingMarginZero"]]
    return found


def walk_lookup(data, records):
    """Allow selection of certified assumptions only; never interpolate a transfer."""
    names = {n:i for i,n in enumerate(data["stations"])}
    times = [1,2,3,5,8,10,15]
    grouped = {}
    for r in records:
        if (r["from"] not in names or r["to"] not in names or r["from"] == r["to"]
            or r["day"] not in DATES or r["assumptionMinutes"] not in times
            or type(r["avoidDisputed"]) is not bool or r["seconds"] is not None
            or not r["reached"] or r["reachedAfter"]):
            raise ValueError("步行时长假设或边界证据不符")
        pair = names[r["from"]] * len(names) + names[r["to"]]
        d = list(DATES).index(r["day"])
        x = grouped.setdefault(4 * pair + d, [[None]*7,[None]*7])
        seq = x[int(r["avoidDisputed"])]
        idx = times.index(r["assumptionMinutes"])
        if seq[idx] is not None:
            raise ValueError("步行假设重复")
        seq[idx] = r["cutoff"]
    for slot, (ordinary, safe) in grouped.items():
        pair,d = divmod(slot,4)
        base = data["profiles"][data["index"][pair]]
        if (any(None in seq or sorted(seq,reverse=True)!=seq for seq in (ordinary,safe))
            or any(a<b for a,b in zip(ordinary,safe)) or ordinary[3]!=base[d]
            or safe[3]!=base[d+4] or ordinary[-1]!=base[d+12]):
            raise ValueError("步行假设未与全网末班矩阵对应")
    if len(grouped)!=40:
        raise ValueError("方向或日期组覆盖不完整")
    return grouped


def trial_lookup(data, samples, paths):
    """Only show the direction and slack when they belong to the actual trip."""
    indexes = {name:i for i,name in enumerate(data["stations"])}
    scoped = {}
    affected = set()
    def location(row):
        a,b,d = row["origin"],row["destination"],row["day"]
        if a not in indexes or b not in indexes or a == b or d not in DATES:
            raise ValueError("方向试算的站对或日期不符")
        pair = indexes[a] * len(indexes) + indexes[b]
        day = list(DATES).index(d)
        return 4 * pair + day, data["profiles"][data["index"][pair]][day]
    for row in samples:
        slot, before = location(row)
        direct = row["origin"] in ("荣京东街", "同济南路")
        sec = {"亦创会展中心":210,"亦庄同仁":180}.get(row["destination"]) if direct else None
        if (slot in scoped or slot not in data["walking"] or row["applied"] is not (sec is not None)
                or row["referenceSeconds"] != sec or row["cutoff"] != data["trial"].get(slot, before)):
            raise ValueError("方向试算与换乘样本或末班分钟不符")
        scoped[slot] = [sec, None]
    if scoped.keys() != data["walking"].keys():
        raise ValueError("方向试算未覆盖全部换乘样本")
    for row in paths:
        slot,before = location(row)
        sec, spare = row["walkSeconds"], row["spareSeconds"]
        if (slot in affected or slot not in data["trial"] or row["before"] != before
            or row["after"] != data["trial"][slot] or row["measured"] is not False
            or (sec, row["sourceRowId"]) != {"东北行":(210,219), "西南行":(180,220)}.get(row["toDirection"])
            or type(spare) is not int or spare < 0 or spare + sec != row["availableSeconds"]
            or slot in scoped and scoped[slot][0] != sec):
            raise ValueError("方向试算的时间差与重放行程不符")
        affected.add(slot)
        scoped[slot] = [sec, spare]
    if affected != data["trial"].keys():
        raise ValueError("未重放全部受影响的站对")
    return scoped


def render(csv_path, metadata, output, *, estimates=None):
    summary = json.loads(metadata.read_bytes())
    data = build_lookup(csv_path, summary)
    if estimates is not None:
        delta, cert = estimates
        data["estimates"] = add_estimates(data, delta, json.loads(cert.read_bytes()), summary)
    if "line13_airport_reference.json" in summary.get("sourceSha256", {}):
        changes = csv_path.with_name("default_cutoff_changes.jsonl")
        paths = csv_path.with_name("default_change_paths.jsonl")
        if changes.exists() or paths.exists():
            data["notices"] = add_cutoff_notices(data, rows(changes), rows(paths))
    if "network_minute_reference.json" in summary.get("sourceSha256", {}):
        data["walking"] = walk_lookup(data, rows(csv_path.with_name("walking_sensitivity.jsonl")))
    if "platform_evidence.json" in summary.get("sourceSha256", {}):
        trial_path=csv_path.with_name("directional_cutoff_changes.csv")
        cert=json.loads(csv_path.with_name("directional_cutoffs.json").read_bytes())
        if cert.get("scenario")!="directional_trial" or cert.get("platformEvidenceSha256")!=summary["sourceSha256"]["platform_evidence.json"]:
            raise ValueError("有向步行对照与当前版不符")
        data["trial"]=add_estimates(data,trial_path,cert,summary)
        samples=json.loads(csv_path.with_name("directional_samples.json").read_bytes())
        data["scoped"]=trial_lookup(data,samples,rows(csv_path.with_name("trial_change_paths.jsonl")))
    template = Path(__file__).with_name("p0_matrix_report.html").read_text(encoding="utf8")
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    output.write_text(template.replace("__PAYLOAD__", text), encoding="utf8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="p0_all_pairs 输出目录")
    args = parser.parse_args()
    estimates = (args.directory / "transfer_cutoff_changes.csv", args.directory / "estimated_cutoffs.json")
    render(
        args.directory / "latest_departures.csv",
        args.directory / "all_station_cutoffs.json",
        args.directory / "last_train.html",
        estimates=estimates if any(f.exists() for f in estimates) else None,
    )
