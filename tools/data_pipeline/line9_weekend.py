"""December Line 9 poster evidence. Never edit the frozen V6 / V11 service clocks.

Only the station-departure view is used for weekend trials. There is no claim
of a timetable effective date, second precision or operator vehicle identity.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .json5_adapter import parse_line_json5
from .official_crosscheck import published_boundaries, service_clock
from .p0_evidence import minute_digest
from .p0_refresh import PUBLIC, DATE, PENDING, digest, encode, rows
from .service_day import explicit_schedule

RAW = Path("data/staging/p0-line9-2026-12-27")
CHECKS = Path("data/sources/line9_weekends_2026-12-27")
ASSET = "line9_weekend_reference.json"
CURRENT = "4a2dcec6f3a7f74e781a26691f22a65d3e1ede1f"
SNAPSHOT = "974a979d8a522cb657be9c8c17796030d075fd3b"
VERSIONS = (
    "629ce448f5b749e6d7e318af3cb57ec705a4402e",
    "c043ddcd7b38ca5345a59cd98065c258086f21ce",
    "ee0ec08b3f0dee1e114b5bdf022d8ace46140f0c",
    "a5b7676323a418f44796f2171e5b8693e811a2de",
    CURRENT,
)
# IDs describe a candidate row (direction and first posted departure), not
# an operator train. Do not recycle event IDs from the old V6 minute index.
DIRECTIONS = {"北行": (2, "国家图书馆", 2, 3090000), "南行": (1, "郭公庄", 3, 3093000)}
FLAGS = dict(
    schema="metromind.line9_weekend_reference.v1",
    lineId="L9",
    dateGroup="双休日",
    weekdays=[6, 7],
    sourceId="bjsubway_line9_station_charts_20261227",
    checkedOn=DATE,
    observationMonth="2026-12",
    serviceMonth=None,
    timePrecision="minute",
    timeBasis="posted_departure",
    operatorTripId=None,
    physicalTripIdentity="not_proven",
    productionPromotionAllowed=False,
    routingEligible=False,
    licenseStatus=PENDING,
    evidenceLevel="published_station_minutes",
)
SHA = re.compile("[0-9a-f]{64}")


def validate_station(proof, minutes, peer, bounds, image_sha, github_sha):
    if (
        proof["lineId"] != "L9"
        or proof["direction"] not in DIRECTIONS
        or proof["dateGroup"] != "双休日"
        or len(minutes) != 151
        or any(type(x) != int or not 0 <= x < 1440 for x in minutes)
        or any(a >= b for a, b in zip(minutes, minutes[1:]))
        or (minutes[0], minutes[-1]) != bounds
        or image_sha != proof["sha256"]
        or github_sha != image_sha
        or minutes != peer
        or minute_digest(minutes) != proof["observedSha256"]
    ):
        raise ValueError(
            f"原图、逐列转读、开源资料或首末车不一致 {proof['station']} {proof['direction']}"
        )


def _sources(root):
    result = {}
    for r in rows(CHECKS / "receipts.jsonl"):
        key = r["key"]
        f = root / key
        if (
            key in result
            or not f.resolve().is_relative_to(root.resolve())
            or digest(f) != r["sha256"]
            or f.stat().st_size != r["bytes"]
        ):
            raise ValueError(f"来源文件不一致 {key}")
        if not r["collectedAt"].startswith(FLAGS["observationMonth"]) or not r["url"].startswith(
            "https://"
        ):
            raise ValueError(f"本月未核实的来源 {key}")
        result[key] = r
    return result


def _version_profiles(root, sources, rev):
    key = f"github/{rev[:8]}-line9.json5"
    if not sources[key]["url"].endswith(f"/{rev}/data/beijing/line9.json5"):
        raise ValueError("对照版本不符")
    raw = parse_line_json5(root / key)
    if raw["name"] != "9号线" or raw["date_groups"]["双休日"]["weekday"] != [6, 7]:
        raise ValueError("开源资料运营范围变化")
    result = {}
    for station, dirs in raw["timetable"].items():
        for dr, data in dirs.items():
            if "derive_from" in data:
                info = data["derive_from"]
                if (station, dr, info["station"], info["offset"], info.get("name", dr)) != (
                    "国家图书馆",
                    "北行",
                    "白石桥南",
                    2,
                    "北行",
                ):
                    raise ValueError("终点假设未复核")
                continue
            values = explicit_schedule(data["双休日"], raw["train_routes"][dr])
            if any(names != ("全程车",) for _, names in values.values()):
                raise ValueError("出现非全程交路，请复核")
            result[station, dr] = [m for m, _ in values.values()]
    result["国家图书馆", "北行"] = [m + 2 for m in result["白石桥南", "北行"]]
    return result


def _is_weekend(p):
    return p["lineId"] == "L9" and p["dateGroup"] == "双休日"


def _weekend_patterns(table):
    patterns = [p for p in table["patterns"] if _is_weekend(p)]
    if len(patterns) != 2 or {p["direction"] for p in patterns} != set(DIRECTIONS):
        raise ValueError("9号线双休日应有两个方向")
    for p in patterns:
        if (
            p["weekdays"] != [6, 7]
            or len(p["nodes"]) != 13
            or p["boardLimit"] != 13
            or p["passing"]
            or len(p["runs"]) != 151
            or p["routeNames"] != ["全程车"]
        ):
            raise ValueError("9号线交路已变更")
    return {p["direction"]: p for p in patterns}


def _official(root, sources):
    def payload(key):
        if urlsplit(sources[key]["url"]).netloc != "www.bjsubway.com":
            raise ValueError("非运营方站点")
        return json.loads((root / key).read_bytes())["data"]

    (line,) = [s for s in payload("lineStations.json") if s["lineCnName"] == "9号线"]
    named = {s["stationName"]: str(s["accLocation"]) for s in line["stations"]}
    times = published_boundaries([s for s in payload("getTimeinfos.json") if s["lineCode"] == "09"])
    details = {}
    for station, code in named.items():
        key = f"detail/{code}.json"
        if not sources[key]["url"].endswith("accLocation=" + code):
            raise ValueError("车站代码不一致")
        info = payload(key)
        for chart in info["station"]["trainSchedules"]:
            if chart["lineCode"] != "09" or "双休日" not in chart["imagePath"]:
                continue
            item = "images/" + chart["id"] + ".jpg"
            if (
                item in details
                or chart["stationNameCn"] != station
                or chart["imagePath"] != unquote(sources[item]["url"])
            ):
                raise ValueError("站图与车站不一致")
            details[item] = (info["lines"], key, station)
    if len(named) != 13 or len(details) != 25 or len(times) != 24:
        raise ValueError("9号线官网资料范围变化")
    return details, times


def compile_reference(directory, graph, base):
    root = directory / "sources"
    source = _sources(root)
    details, times = _official(root, source)
    old_sheets = {r["key"]: r for r in rows(PUBLIC / "poster_inventory.jsonl") if _is_weekend(r)}
    if set(old_sheets) != set(details):
        raise ValueError("复核目录与官网原图不匹配")
    github = json.loads((root / "github/tree-974a979d.json").read_bytes())
    if github["sha"] != SNAPSHOT or github["truncated"]:
        raise ValueError("原始图片归档版本不符")
    blobs = {r["path"].split("/")[-1]: r for r in github["tree"] if "/raw/bjsubway/images/" in r["path"]}
    image_hashes = {}
    for key, proof in old_sheets.items():
        name = unquote(source[key]["url"].split("/")[-1])
        blob = blobs[name]
        path = "github/october/" + Path(key).name
        old = (root / path).read_bytes()
        oid = hashlib.sha1(f"blob {len(old)}".encode() + bytes([0]) + old).hexdigest()
        if (
            blob["sha"] != oid
            or blob["size"] != len(old)
            or source[path]["sha256"] != source[key]["sha256"]
            or proof["sha256"] != source[key]["sha256"]
            or proof["octoberSha256"] != source[key]["sha256"]
        ):
            raise ValueError(f"历史原图与现行站图不一致 {key}")
        image_hashes[key] = (source[path]["sha256"], oid, blob["path"])
    pr = json.loads((root / "github/pr31.json").read_bytes())
    if not pr["merged_at"].startswith("2026-12") or pr["head"]["sha"] != VERSIONS[1]:
        raise ValueError("上游修订范围发生变化")
    old, peer, *later = [_version_profiles(root, source, rev) for rev in VERSIONS]
    if any(z != peer for z in later):
        raise ValueError("开源修订后的双休日时刻再次变化")
    patterns = _weekend_patterns(base)
    names = {
        n["id"]: n["name"] for n in graph["nodes"] if n["lineId"] == "L9" and n["canBoardInCandidate"]
    }
    if len(names) != 13:
        raise ValueError("9号线站位缺失")
    checks = []
    directions = []
    summary = dict(
        checkedOn=DATE,
        originalImages=len(details),
        originalImageMatches=len(image_hashes),
        excludedPanels=2,
        productionPromotionAllowed=False,
        serviceMonthProven=False,
        secondsEvidence=False,
        directions={},
        changedTerminals=0,
        changedBoardings=0,
        unchangedFirstLast=0,
    )
    for dr, (operator_dir, terminus, offset, namespace) in DIRECTIONS.items():
        p = patterns[dr]
        stations = []
        signed = Counter()
        for i, node in enumerate(p["nodes"]):
            name = names[node]
            previous = [r[i + 2] for r in p["runs"]]
            if previous != old[name, dr]:
                raise ValueError("冻结事件与开源底表不一致")
            if i == 12:
                if name != terminus or peer[name, dr] != [m + offset for m in stations[-1]["minutes"]]:
                    raise ValueError("终点参考时长与版本不一致")
                summary["changedTerminals"] += sum(
                    x != y for x, y in zip(previous, peer[name, dr], strict=True)
                )
                continue
            (proof,) = [s for s in old_sheets.values() if s["station"] == name and s["direction"] == dr]
            key = proof["key"]
            source_img = source[key]
            if not unquote(source_img["url"]).endswith(f"{terminus}站方向-双休日.jpg"):
                raise ValueError("图片方向未对应到终点")
            lines, detail, site = details[key]
            (info,) = [
                r
                for r in lines
                if r["lineCode"] == "09" and r["direction"] == operator_dir and not r["isHalf"]
            ]
            bounds = times["L9", name, dr]
            manual = json.loads((directory / "transcriptions" / (Path(key).stem + ".json")).read_bytes())
            if (
                site != name
                or manual["key"] != key
                or manual["station"] != name
                or manual["direction"] != dr
                or manual["sourceSha256"] != source_img["sha256"]
                or manual["dateGroup"] != "双休日"
                or info["destStationName"] != terminus
                or bounds["fullTo"] != terminus
                or bounds["short"]
                or minute_digest(previous) != proof["referenceSha256"]
            ):
                raise ValueError(f"车站、版次或图例不符 {key}")
            official = (bounds["officialFirst"], bounds["officialFullLast"])
            if official != (service_clock(info["firstTime"]), service_clock(info["lastTime"])):
                raise ValueError("站点与首末车汇总不一致")
            observations = manual["minutes"]
            archive_sha, blob_hash, git_path = image_hashes[key]
            validate_station(
                proof, observations, peer[name, dr], official, source_img["sha256"], archive_sha
            )
            delta = Counter(y - x for x, y in zip(previous, observations, strict=True))
            signed.update(delta)
            if (previous[0], previous[-1]) != official:
                raise ValueError("发生首末边界变化，请单独审核")
            shared = dict(
                node=node,
                station=name,
                sourceKey=key,
                imageSha256=source_img["sha256"],
                minutesSha256=minute_digest(observations),
                first=official[0],
                last=official[1],
            )
            stations.append(dict(**shared, minutes=observations))
            checks.append(
                dict(
                    **shared,
                    direction=dr,
                    terminal=terminus,
                    detailKey=detail,
                    officialUrl=source_img["url"],
                    collectedAt=source_img["collectedAt"],
                    githubUrl=f"https://github.com/MuNingWang/beijing-subway-timetables/blob/{SNAPSHOT}/{git_path}",
                    githubImageSha256=archive_sha,
                    gitBlobId=blob_hash,
                    firstLastMatch=True,
                    count=len(observations),
                    manualSha256=minute_digest(observations),
                    initialReadingSha256=proof["observedSha256"],
                    peerMinutesSha256=minute_digest(peer[name, dr]),
                    baselineSha256=minute_digest(previous),
                    differentMinutes=len(observations) - delta[0],
                    deltaCounts={str(k): v for k, v in sorted(delta.items())},
                    serviceMonthProven=False,
                    secondsEvidence=False,
                )
            )
            summary["unchangedFirstLast"] += 1
        terminal = dict(
            node=p["nodes"][-1],
            station=terminus,
            offsetMinutes=offset,
            boarding=False,
            basis="peer_derived_terminal_estimate",
        )
        directions.append(dict(direction=dr, stations=stations, terminal=terminal, namespace=namespace))
        changes = sum(signed.values()) - signed[0]
        summary["directions"][dr] = dict(
            boardingPositions=len(stations),
            count=sum(signed.values()),
            changed=changes,
            deltaCounts={str(k): v for k, v in sorted(signed.items())},
        )
        summary["changedBoardings"] += changes
    excluded = []
    for suffix, dr in (("north", "北行"), ("south", "南行")):
        record = json.loads((directory / f"transcriptions/153-{suffix}.json").read_bytes())
        if (
            record["key"] != "images/153.jpg"
            or record["direction"] != dr
            or len(record["minutes"]) != 181
            or record["sourceSha256"] != source["images/153.jpg"]["sha256"]
        ):
            raise ValueError("旧合图范围不符")
        excluded.append(
            dict(
                sourceKey=record["key"],
                direction=dr,
                minutesSha256=minute_digest(record["minutes"]),
                count=181,
                reason="old_combined_chart_incompatible_with_151_posted_departures",
            )
        )
    summary["excluded"] = excluded
    out = dict(
        **FLAGS,
        baseTimetableSha256=hashlib.sha256(encode(base)).hexdigest(),
        peerCommit=CURRENT,
        peerSha256=source["github/4a2dcec6-line9.json5"]["sha256"],
        receiptsSha256=digest(CHECKS / "receipts.jsonl"),
        directions=directions,
    )
    reference_view(base, out)
    return out, checks, summary


def reference_view(base, reference):
    """Build a transient candidate view; keep the historical JSON and all other scopes intact."""
    if any(k not in reference or reference[k] != v for k, v in FLAGS.items()):
        raise ValueError("站图试算范围或资格不符")
    if reference["baseTimetableSha256"] != hashlib.sha256(encode(base)).hexdigest():
        raise ValueError("站图与时刻底表不匹配")
    if (
        reference["peerCommit"] != CURRENT
        or not SHA.fullmatch(reference["peerSha256"])
        or not SHA.fullmatch(reference["receiptsSha256"])
    ):
        raise ValueError("缺少站图来源版本")
    patterns = _weekend_patterns(base)
    directions = reference["directions"]
    if len(directions) != 2 or set(r["direction"] for r in directions) != set(patterns):
        raise ValueError("缺少双向列车时刻")
    replacement = {}
    used = {r[0] for p in base["patterns"] for r in p["runs"]}
    source_keys = set()
    for row in directions:
        dr = row["direction"]
        original = patterns[dr]
        end = row["terminal"]
        stations = row["stations"]
        _, terminal, offset, namespace = DIRECTIONS[dr]
        if (
            [s["node"] for s in stations] + [end["node"]] != original["nodes"]
            or end["offsetMinutes"] != offset
            or end["boarding"] is not False
            or end["station"] != terminal
            or end["basis"] != "peer_derived_terminal_estimate"
            or row["namespace"] != namespace
        ):
            raise ValueError("车站顺序或终点语义不正确")
        for i, station in enumerate(stations):
            m = station["minutes"]
            key = station["sourceKey"]
            if (
                len(m) != 151
                or key in source_keys
                or not re.fullmatch(r"images/[0-9]+\.jpg", key)
                or not SHA.fullmatch(station["imageSha256"])
                or minute_digest(m) != station["minutesSha256"]
                or any(type(x) != int or not 0 <= x < 1440 for x in m)
                or any(x >= y for x, y in zip(m, m[1:]))
                or m[0] != station["first"]
                or m[-1] != station["last"]
                or m[0] != original["runs"][0][i + 2]
                or m[-1] != original["runs"][-1][i + 2]
            ):
                raise ValueError("站图时刻有误")
            source_keys.add(key)
        runs = []
        for columns in zip(*(s["minutes"] for s in stations), strict=True):
            eid = namespace + columns[0]
            if eid in used or any(x >= y for x, y in zip(columns, columns[1:])):
                raise ValueError("车次序号冲突或相邻站时刻不递增")
            used.add(eid)
            runs.append([eid, 0, *columns, columns[-1] + offset])
        replacement[dr] = {**original, "runs": runs}

    def pattern(p):
        return replacement[p["direction"]] if _is_weekend(p) else p

    return {
        **base,
        "patterns": [pattern(p) for p in base["patterns"]],
        "boardingGaps": [g for g in base["boardingGaps"] if not _is_weekend(g)],
    }


def read_view(assets):
    base = json.loads((assets / "network_timetable.json").read_bytes())
    overlay = assets / ASSET
    return reference_view(base, json.loads(overlay.read_bytes())) if overlay.exists() else base


def release(assets, output, ref):
    """Ship the three frozen assets unchanged plus the checked weekend reference."""
    import tempfile
    import shutil
    from .build_candidate_sqlite_release import build
    from .network_timetable_audit import audit_documents
    from .sync_p0_bundle import ASSET_NAMES

    if output.exists():
        raise FileExistsError(f"请指定新的发布目录 {output}")
    base = json.loads((assets / "network_timetable.json").read_bytes())
    if digest(assets / "network_timetable.json") != ref["baseTimetableSha256"]:
        raise ValueError("时刻底表字节发生改变")
    graph = json.loads((assets / "beijing_route_candidate.json").read_bytes())
    active = reference_view(base, ref)
    audit = audit_documents(graph, active)
    if audit["candidateStatus"] != "structurally_valid_withheld_evidence":
        raise ValueError(audit["structuralErrors"][:3] or audit["eventIntegrity"])
    audit["stationReference"] = dict(
        asset=ASSET,
        scope="L9_weekend_only",
        baseTimetableSha256=ref["baseTimetableSha256"],
        timePrecision="minute",
        terminalTimes="estimates",
        affectedWarnings=sum(len(r["firstEventIds"]) for r in base["boardingGaps"] if _is_weekend(r)),
        remainingWarnings=sum(len(r["firstEventIds"]) for r in active["boardingGaps"]),
    )
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / "publish"
        target = folder / "assets"
        target.mkdir(parents=True)
        for name in ASSET_NAMES:
            shutil.copyfile(assets / name, target / name)
        (target / ASSET).write_bytes(encode(ref))
        build(
            target / ASSET_NAMES[0],
            target / ASSET_NAMES[2],
            folder / "sqlite",
            "beijing-p0-2026-12-27-line9",
            schematic_path=target / ASSET_NAMES[1],
            station_reference_path=target / ASSET,
        )
        (folder / "audit.json").write_bytes(encode(audit))
        records = {
            p.relative_to(folder).as_posix(): dict(sha256=digest(p), sizeBytes=p.stat().st_size)
            for p in sorted(folder.rglob("*"))
            if p.is_file()
        }
        (folder / "bundle.json").write_bytes(
            encode(
                dict(
                    files=records,
                    asOf=DATE,
                    baseAsOf=base["baseAsOf"],
                    productionPromotionAllowed=False,
                    routingEligible=False,
                )
            )
        )
        folder.rename(output)
    return audit


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=RAW)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reports", type=Path, default=CHECKS)
    opts = parser.parse_args()
    graph = json.loads((opts.assets / "beijing_route_candidate.json").read_bytes())
    base = json.loads((opts.assets / "network_timetable.json").read_bytes())
    ref, checks, summary = compile_reference(opts.archive, graph, base)
    report = release(opts.assets, opts.output, ref)
    opts.reports.mkdir(parents=True, exist_ok=True)
    (opts.reports / "station_checks.jsonl").write_bytes(b"".join(map(encode, checks)))
    (opts.reports / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    print(report["stationReference"])
