"""Independent comparison of Xizhimen and Capital Airport station minutes.

Run entirely in memory. No V11 file, active package or boarding warning is
changed. Inbound T2 departures do not stand in for outbound arrivals.
"""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote, quote

from .json5_adapter import parse_line_json5
from .line10_evidence import _blob, _tree, HISTORY, UPSTREAM, GIT, API
from .line10_loop import RAW, DATE, ARCHIVE_COMMIT, PEER, active_view
from .official_crosscheck import published_boundaries
from .p0_evidence import service_departures, minute_digest
from .p0_refresh import encode, rows, digest, PENDING, PUBLIC
from .pareto_reference import RoundReference
from .service_day import explicit_schedule

STUDY = Path("data/sources/station_trials_2026-12-29")
FILES = {"L13": "line13.json5", "CAE": "capital-airport-express.json5"}
REVISIONS = {
    "L13": "1b7e4ddfa3f7379ce9dd9cd06d86ccb41819191d",
    "CAE": "ee0ec08b3f0dee1e114b5bdf022d8ace46140f0c",
}
OLD = "c367ecc0522402a15ad7c0936e7b014eafc5d993"
IMAGES = {
    "images/514.jpg",
    "images/80.jpg",
    "images/2018.jpg",
    "images/2019.jpg",
    "images/2073.jpg",
    "images/2074.jpg",
}


def trial_view(table, edits):
    if table["productionPromotionAllowed"] is not False or table["routingEligible"] is not False:
        raise ValueError("站图试验仅适用于研究包")
    pending = defaultdict(list)
    used = set()
    for edit in edits:
        key = edit["node"], edit["firstEventId"]
        if key in used or edit["sourceKey"] not in IMAGES:
            raise ValueError("站图试算事件重复或来源未核实")
        used.add(key)
        pending[edit["firstEventId"]].append(edit)
    out = []
    for p in table["patterns"]:
        runs = []
        for row in p["runs"]:
            changes = pending.pop(row[0], [])
            values = list(row) if changes else row
            for e in changes:
                if any(e[k] != p[k] for k in ("lineId", "dateGroup", "direction")) or (
                    e["lineId"],
                    e["direction"],
                ) not in {("L13", "东行"), ("CAE", "进城")}:
                    raise ValueError("禁止将进城、出城、工作日、周五和双休日混用")
                i = p["nodes"].index(e["node"], 0, min(p["boardLimit"], len(p["nodes"]) - 1))
                if (
                    i in p["passing"]
                    or row[i + 2] != e["previous"]
                    or type(e["observed"]) is not int
                    or not 0 <= e["observed"] < 2880
                    or (p["lineId"] == "L13" and i != 0)
                    or (p["lineId"] == "CAE" and i not in (1, 2))
                ):
                    raise ValueError("基准事件或上车范围不符")
                values[i + 2] = e["observed"]
            if changes and any(a >= b for a, b in zip(values[2:], values[3:])):
                raise ValueError("试算站间时序冲突")
            runs.append(values)
        if p["lineId"] in FILES and any(
            any(x > y for x, y in zip(a[2:], b[2:])) for a, b in zip(runs, runs[1:])
        ):
            raise ValueError("试算出现越行")
        out.append({**p, "runs": runs})
    if pending:
        raise ValueError("未找到原始发车事件")
    return {**table, "patterns": out}


def _read(path):
    return json.loads(path.read_bytes())


def _schedules(root):
    proof = {}
    for path in sorted(root.rglob("*.meta")):
        row = _read(path)
        file = path.with_suffix("")
        if (
            row["key"] != file.relative_to(root).as_posix()
            or digest(file) != row["sha256"]
            or row["bytes"] != file.stat().st_size
            or not row["collectedAt"].startswith("2026-12-29")
        ):
            raise ValueError("站图试验来源文件发生变化")
        proof[row["key"]] = {
            **row,
            "licenseStatus": (
                "MIT_upstream_third_party_rights_pending_review" if file.suffix == ".json5" else PENDING
            ),
        }
    raw = {}
    for lid, name in FILES.items():
        for sha in [OLD, REVISIONS[lid], PEER]:
            key = "github/" + ("" if sha == PEER else sha[:8] + "-") + name
            if proof[key]["url"] != f"{GIT}{UPSTREAM}/{sha}/data/beijing/{name}":
                raise ValueError("开源对照版本不匹配")
            raw[lid, sha] = parse_line_json5(root / key)
    return proof, raw


def _departures(payload, name, direction, day):
    if name == "大钟寺":
        name = "大钟寺(13号线)"
    spec = payload["timetable"][name][direction][day]
    routes = payload["train_routes"][direction]
    return [
        (m, list(r))
        for m, r in explicit_schedule(spec, routes).values()
        if not any(routes[k].get("ends_with") == name for k in r)
    ]


def load_trial(raw, graph, table):
    root = raw / "station-followup"
    proof, github = _schedules(root)
    tree = _tree(raw / "sources", ARCHIVE_COMMIT)
    meta = _read(raw / "sources/lineStations.json")["data"]
    sources = rows(PUBLIC / "poster_inventory.jsonl")
    charts = [row for row in sources if row["lineId"] in FILES]
    if (
        Counter(q["lineId"] for q in charts) != {"L13": 64, "CAE": 14}
        or {q["key"] for q in charts if q["status"] != "sequence_aligned"} != IMAGES
    ):
        raise ValueError("图组范围错误")
    detail = {}
    for line in meta:
        if line["lineCnName"] not in ("13号线", "首都机场线"):
            continue
        for station in line["stations"]:
            code = str(station["accLocation"])
            key = f"detail/{code}.json"
            if proof[key]["url"] != API + "getStationDetail?accLocation=" + code:
                raise ValueError("车站详情 URL 不符")
            for item in _read(root / key)["data"]["station"]["trainSchedules"]:
                photo = f"images/{item['id']}.jpg"
                if photo in proof:
                    if item["stationNameCn"] != station["stationName"] or unquote(
                        proof[photo]["url"]
                    ) != unquote(item["imagePath"]):
                        raise ValueError("站图未与本站详情关联")
                    detail[photo] = key
    boundaries = published_boundaries(_read(raw / "sources/getTimeinfos.json")["data"])
    names = {(v["lineId"], v["name"]): v["id"] for v in graph["nodes"]}
    labels = {r[0]: p["routeNames"] for p in table["patterns"] if p["lineId"] in FILES for r in p["runs"]}
    all_events = service_departures(table)
    held = {r["sourceKey"]: r["firstEventIds"] for r in table["boardingGaps"]}
    stations, tables, edits = [], [], []
    for item in charts:
        k, lid, st, dr, day = (item[x] for x in ("key", "lineId", "station", "direction", "dateGroup"))
        node = names[lid, st]
        hist = "github/october/" + Path(k).name
        sourcepath = "data/2026/2026-10/raw/bjsubway/images/" + unquote(item["url"]).split("/")[-1]
        if (
            proof[k]["url"] != item["url"]
            or proof[k]["sha256"] != item["sha256"]
            or proof[hist]["sha256"] != item["octoberSha256"]
            or proof[hist]["url"] != f"{GIT}{HISTORY}/{ARCHIVE_COMMIT}/" + quote(sourcepath)
            or _blob(root / hist) != tree[sourcepath]
        ):
            raise ValueError("原图或归档指纹错误")
        prior = sorted((m, eid, labels[eid]) for eid, m in all_events[node, dr, day].items())
        latest = _departures(github[lid, PEER], st, dr, day)
        dates = github[lid, PEER]["date_groups"][day]["weekday"]
        minutes = [v[0] for v in latest]
        if (
            len(latest) != len(prior)
            or minute_digest(minutes) != item["observedSha256"]
            or minute_digest([v[0] for v in prior]) != item["referenceSha256"]
            or [r for _, r in latest] != [r for _, _, r in prior]
        ):
            raise ValueError(f"站图、事件序号或交路不一致 {k}")
        record = dict(
            lineId=lid,
            station=st,
            node=node,
            direction=dr,
            dateGroup=day,
            weekdays=dates,
            sourceKey=k,
            imageSha256=item["sha256"],
            archiveKey=hist,
            archiveSha256=item["octoberSha256"],
            archiveMatch=item["sha256"] == item["octoberSha256"],
            detailKey=detail[k],
            boardingCount=len(prior),
            postedSha256=item["observedSha256"],
            peerSha256=minute_digest(minutes),
            baselineSha256=item["referenceSha256"],
        )
        changes = []
        if k in IMAGES:
            local = raw / "extra-transcripts" / (Path(k).stem + ".json")
            read = _read(local)
            if (
                read["sourceKey"] != k
                or read["sourceSha256"] != item["sha256"]
                or [tuple(p) for p in read["observed"]] != latest
                or _departures(github[lid, REVISIONS[lid]], st, dr, day) != latest
                or _departures(github[lid, OLD], st, dr, day) != [(v, route) for v, _, route in prior]
            ):
                raise ValueError(f"逐行复核、原始版本或修订版本不符 {k}")
            record["transcriptSha256"] = digest(local)
            for (a, eid, _), (b, route) in zip(prior, latest, strict=True):
                if a != b:
                    changes.append(
                        dict(
                            sourceKey=k,
                            node=node,
                            lineId=lid,
                            firstEventId=eid,
                            previous=a,
                            observed=b,
                            direction=dr,
                            dateGroup=day,
                        )
                    )
            if {v["firstEventId"] for v in changes} != set(held[k]):
                raise ValueError("原始事件警告不匹配")
            edits += changes
            b = boundaries.get((lid, st, dr))
            record.update(
                first=minutes[0],
                last=minutes[-1],
                fullLast=max(m for m, r in latest if r == ["全程车"]),
                printedShortRuns=sum(route == ["霍营回库车"] for _, route in latest),
                officialFirst=b["officialFirst"] if b else None,
                officialLast=b["officialLast"] if b else None,
                officialFullLast=b["officialFullLast"] if b else None,
            )
            tables.append(
                dict(
                    **record,
                    clocks=[[m, n, eid, r[0]] for (m, eid, _), (n, r) in zip(prior, latest, strict=True)],
                )
            )
        elif [m for m, eid, r in prior] != minutes:
            raise ValueError("试验范围外仍有异动")
        record["changes"] = len(changes)
        stations.append(record)
    trial_view(table, edits)
    return dict(stations=stations, tables=tables, edits=edits, receipts=[proof[k] for k in sorted(proof)])


def apply_findings(items):
    proof = {row["sourceKey"]: row for row in rows(STUDY / "station_replay.jsonl") if row["changes"]}
    sources = {row["key"]: row for row in rows(STUDY / "receipts.jsonl")}
    for item in items:
        if item["lineId"] not in FILES or item["issueType"] != "poster_sequence_difference":
            continue
        key = item["sourceCandidates"][0]["key"]
        r = proof.pop(key)
        if (
            r["changes"] != len(item["eventIds"])
            or r["station"] != item["station"]
            or r["imageSha256"] != sources[key]["sha256"]
            or r["postedSha256"] != r["peerSha256"]
        ):
            raise ValueError("对照试算与原队列不符")
        lid = r["lineId"]
        files = ["github/" + h[:8] + "-" + FILES[lid] for h in [OLD, REVISIONS[lid]]]
        item["sourceCandidates"] = [
            sources[k] for k in (key, r["detailKey"], r["archiveKey"], *files, "github/" + FILES[lid])
        ]
        item["reviewStatus"] = "station_trial_only"
        item["conclusion"] = (
            "hold_conflicting_first_full_and_short_boundaries"
            if lid == "L13"
            else "inbound_departure_only_no_shared_arrival_inference"
        )
        item["manualReview"].update(
            checkedOn=DATE,
            secondsEvidence=False,
            physicalTripConfirmed=False,
            defaultApplied=False,
            sourceMonthKnown=False,
            completeImageRead=True,
            matchedOrder=True,
            postedFirst=r["first"],
            postedLast=r["last"],
            postedFullLast=r["fullLast"],
            officialFirst=r["officialFirst"],
            officialLast=r["officialLast"],
            officialFullLast=r["officialFullLast"],
            transcriptSha256=r["transcriptSha256"],
        )
    if proof:
        raise ValueError("对照试算未关联旧记录")


def boundaries(draft, table, standard, groups):
    from .p0_all_pairs import DATES, compute
    from .p0_matrix_report import build_lookup

    proposed = trial_view(table, draft["edits"])
    before = build_lookup(standard / "latest_departures.csv", _read(standard / "all_station_cutoffs.json"))
    names = before["stations"]
    if [g["name"] for g in groups] != names:
        raise ValueError("站点排序不一致")
    n = len(names)
    result = []
    checks = 0
    for idx, day in enumerate(DATES):
        matrix = compute(proposed, groups, day, 300, 0, False)
        changes = []
        for a, row in enumerate(matrix):
            for b, value in enumerate(row):
                if a == b:
                    continue
                prior = before["profiles"][before["index"][a * n + b]][idx]
                if value != prior:
                    changes.append((a, b, prior, value))
        print(day, len(changes), Counter(t - u for _, _, u, t in changes), flush=True)
        tester = RoundReference(proposed, day)
        for a, b, prior, value in changes:
            for minute, can_ride in [(value, True), (value + 1, False)]:
                if bool(tester.frontier(groups[a]["ids"], set(groups[b]["ids"]), minute)) != can_ride:
                    raise ValueError(f"逐轮复算失败 {names[a]} {names[b]} {day} {minute}")
                checks += 1
            result.append((day, names[a], names[b], prior, value))
    return result, checks


def write_results(draft, changes, checks, output, study=STUDY):
    from .p0_all_pairs import DATES
    from .p0_report import _format

    study.mkdir(exist_ok=True, parents=True)
    output.mkdir(exist_ok=True, parents=True)
    stats = dict(
        asOf=DATE,
        serviceMonth=None,
        defaultApplied=False,
        productionPromotionAllowed=False,
        physicalTripIdentity="not_proven",
        directionalPosters=len(draft["stations"]),
        historicalFiles=sum(r["archiveMatch"] for r in draft["stations"]),
        boardingCount=sum(r["boardingCount"] for r in draft["stations"]),
        manuallyRead=sum(len(r["clocks"]) for r in draft["tables"]),
        differences=Counter(e["lineId"] for e in draft["edits"]),
        datePairs=4 * 440 * 439,
        changedOD=len({(r[1], r[2]) for r in changes}),
        changedDatePairs=len(changes),
        forwardBoundaryChecks=checks,
        deltas=Counter(str(y - x) for _, _, _, x, y in changes),
        byDay={str(day): sum(r[0] == day for r in changes) for day in DATES},
        changesSha256=hashlib.sha256(encode(changes)).hexdigest(),
    )
    if checks != 2 * len(changes):
        raise ValueError("变化边界未全部复核")
    for name, rr in (("receipts", draft["receipts"]), ("station_replay", draft["stations"])):
        (study / (name + ".jsonl")).write_bytes(b"".join(map(encode, rr)))
    (study / "trial_impact.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    with (output / "station_trial_changes.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["日期组", "起点", "终点", "默认最晚站台时间", "对照试算（未启用）", "差值（分）"])
        writer.writerows((DATES[d], a, b, _format(x), _format(y), y - x) for d, a, b, x, y in changes)
    template = Path(__file__).with_name("station_trials.html").read_text("utf8")
    payload = encode({"tables": draft["tables"], "changes": changes}).decode("utf8").replace("<", r"\u003c")
    (output / "station_trial.html").write_text(
        template.replace("__TRIAL__", payload), encoding="utf8", newline="\n"
    )
    return stats


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=RAW)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--baseline", type=Path, default=RAW / "all-pairs-final")
    parser.add_argument("--output", type=Path, default=RAW / "station-report")
    args = parser.parse_args()
    table = active_view(args.assets)
    doc = load_trial(args.archive, _read(args.assets / "beijing_route_candidate.json"), table)
    baseline = _read(args.baseline / "all_station_cutoffs.json")
    if any(digest(args.assets / k) != v for k, v in baseline["sourceSha256"].items()):
        raise ValueError("基础时刻文件发生变化")
    groups = _read(args.baseline / "groups.json")["groups"]
    diff, checks = boundaries(doc, table, args.baseline, groups)
    print(write_results(doc, diff, checks, args.output))
