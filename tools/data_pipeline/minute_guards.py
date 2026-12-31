"""Try every displayed risk at its exact platform minute in both routing modes."""

from collections import Counter
from pathlib import Path

from .minute_impact import RELEASE
from .minute_review import ASSET, REPORTS, PIN, WORK, network_view
from .minute_sources import load, _jsonl
from .p0_all_pairs import DATES
from .p0_refresh import digest
from .p0_report import _run_engine


def check(assets: Path, work: Path):
    table = network_view(assets)
    if digest(assets / ASSET) != PIN:
        raise ValueError("争议过滤核验的数据版本不一致")
    names = {q["id"]: q["name"] for q in load(assets / "beijing_route_candidate.json")["nodes"]}
    warnings = {(q["node"], e) for q in table["boardingGaps"] for e in q["firstEventIds"]}
    warnings.update((q["node"], q["firstEventId"]) for q in table["boardingDisputes"])
    requests = []
    inputs = []
    for p in table["patterns"]:
        for i, station in enumerate(p["nodes"][: min(p["boardLimit"], len(p["nodes"]) - 1)]):
            if i in p["passing"]:
                continue
            for r in p["runs"]:
                if (station, r[0]) not in warnings:
                    continue
                warnings.remove((station, r[0]))
                nxt = next(j for j in range(i + 1, len(p["nodes"])) if j not in p["passing"])
                for day in sorted(set(p["weekdays"]) & DATES.keys()):
                    row = dict(
                        node=station,
                        station=names[station],
                        direction=p["direction"],
                        lineId=p["lineId"],
                        firstEventId=r[0],
                        day=day,
                        minute=r[i + 2],
                        nextNode=p["nodes"][nxt],
                    )
                    inputs.append(row)
                    for avoid in (False, True):
                        requests.append(
                            {
                                "from": row["station"],
                                "to": names[row["nextNode"]],
                                "day": day,
                                "minute": row["minute"],
                                "platformLine": p["lineId"],
                                "limit": 1,
                                "avoidDisputed": avoid,
                            }
                        )
    if warnings or len(inputs) != 508:
        raise ValueError("未覆盖全部争议位置和日期组")
    work.mkdir(exist_ok=True, parents=True)
    result = _run_engine(assets, work, requests, [], "guard-results")["cases"]
    for expected, actual in zip(requests, result, strict=True):
        if any(actual[k] != v for k, v in expected.items()):
            raise ValueError("争议检查的输入或顺序有误")
    proof = []
    for row, standard, strict in zip(inputs, result[::2], result[1::2], strict=True):
        (trip,) = standard["options"]
        step = trip["steps"][0]
        if (
            not trip["boardingWarnings"]
            or step["nodes"][0] != row["node"]
            or step["firstEvent"] != row["firstEventId"]
            or step["start"] != row["minute"] * 60
        ):
            raise ValueError(f"一般模式未展示该站的预警 {row} {step}")
        for other in strict["options"]:
            if other["boardingWarnings"] or any(
                s["firstEvent"] == row["firstEventId"]
                and s["nodes"][0] == row["node"]
                and not s["through"]
                for s in other["steps"]
            ):
                raise ValueError(f"严格模式仍使用该站的争议上车事件 {row}")
        proof.append(
            dict(
                **row,
                warningVisible=True,
                excludedInStrictMode=True,
                strictAlternative=bool(strict["options"]),
                minuteReferenceSha256=PIN,
            )
        )
    (REPORTS / "boarding_guard_checks.jsonl").write_bytes(_jsonl(proof))
    return len(proof) * 2, Counter(q["strictAlternative"] for q in proof)


if __name__ == "__main__":
    print(check(RELEASE / "assets", WORK / "engine"))
