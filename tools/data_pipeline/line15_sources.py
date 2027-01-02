"""Verify immutable evidence for the Line 15 and directed walking review.

The 2026-12 collection is dated. The service month and time precision of
an individual train cannot be inferred from a download or a commit date.
"""

from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, unquote
import argparse
import re

from .json5_adapter import parse_json5, parse_line_json5
from .line10_evidence import _blob, UPSTREAM, HISTORY, API, GIT
from .line10_loop import ARCHIVE_COMMIT, PEER
from .line15_evidence import audit_line
from .minute_sources import _jsonl, _sha, load, OLD
from .minute_transfers import _key, pair_controls, derive_approaches, TIMES
from .minute_review import REPORTS as PRIOR, network_view
from .official_crosscheck import LINES
from .platform_evidence import ASSET, BASE, DATE, FLAGS, PIN, REPORTS, WORK, _project
from .p0_refresh import PENDING, digest, rows, encode

REPOS = {
    "boy": "BoyInTheSun/beijing-subway-schedule",
    "andy": "Andy-transport/BJSubway-Station",
    "next": "limboking/metro-next",
    "hao": "HaoOuyang49/beijing-subway-route-planner",
    "james": "JamesZBL/subway-finder",
    "robot": "RCrobotcat/Beijing-Subway-Route-Navigation-System",
}
HOSTS = {
    "api.github.com",
    "raw.githubusercontent.com",
    "www.bjsubway.com",
    "map.bjsubway.com",
    "eos-beijing-2.cmecloud.cn",
    "www.bjmoa.cn",
    "www.mtr.bj.cn",
    "jtw.beijing.gov.cn",
    "jtgl.beijing.gov.cn",
    "fgw.beijing.gov.cn",
    "www.beijing.gov.cn",
    "kfqgw.beijing.gov.cn",
}
FILES = {
    "panels": "station_checks.jsonl",
    "events": "event_evidence.jsonl",
    "chains": "chain_checks.jsonl",
    "boundary": "first_boundary_checks.jsonl",
    "versions": "station_version_history.jsonl",
    "outliers": "derived_outliers.jsonl",
    "transfers": "transfer_directions.jsonl",
    "history": "transfer_version_history.jsonl",
    "checks": "planner_checks.jsonl",
    "receipts": "receipts.jsonl",
}


def _git_sources(root):
    trees = {}
    for alias, project in {"bst": UPSTREAM, "mn": HISTORY, **REPOS}.items():
        if alias in ("mn", "bst"):
            tree = load(root / f"git/{alias}-tree.json")
            head = load(root / f"git/{alias}-recent.json")[0]["sha"]
        else:
            tree = load(root / f"explore/{alias}/tree.json")
            head = load(root / f"explore/{alias}/head.json")[0]["sha"]
        if (
            tree["sha"] != head
            or tree["truncated"]
            or (alias == "bst" and head != PEER)
            or (alias == "mn" and head != ARCHIVE_COMMIT)
        ):
            raise ValueError("GitHub 提交与目录证据不匹配")
        trees[project] = (head, {r["path"]: r["sha"] for r in tree["tree"] if r["type"] == "blob"})
    return trees


def _receipts(root):
    inventory = {}
    trees = _git_sources(root)
    history = {
        name: {m["sha"] for m in load(root / f"git/history-{name}.json")}
        for name in ("line15", "metadata")
    }
    for f in sorted(root.rglob("*.meta")):
        path = f.with_suffix("")
        key = path.relative_to(root).as_posix()
        row = load(f)
        url = urlsplit(row["url"])
        if (
            row["key"] != key
            or url.scheme != "https"
            or url.hostname not in HOSTS
            or url.username
            or url.password
            or not path.resolve().is_relative_to(root.resolve())
            or key in inventory
            or not row["collectedAt"].startswith("2026-12-")
            or datetime.fromisoformat(row["collectedAt"]).tzinfo is None
            or row["bytes"] != path.stat().st_size
            or row["sha256"] != digest(path)
        ):
            raise ValueError(f"采集回执或日期不正确 {key}")
        rec = {k: row[k] for k in ("key", "url", "sha256", "bytes", "collectedAt", "lastModified")}
        status = PENDING
        if url.hostname == "raw.githubusercontent.com":
            owner, repo, commit, filename = unquote(url.path).lstrip("/").split("/", 3)
            project = owner + "/" + repo
            head, tree = trees[project]
            if commit == head:
                if tree.get(filename) != _blob(path):
                    raise ValueError(f"提交与文件对象不一致 {key}")
                rec["gitBlob"] = tree[filename]
            else:
                name = Path(filename).stem
                if not (
                    project == UPSTREAM
                    and filename in ("data/beijing/line15.json5", "data/beijing/metadata.json5")
                    and (
                        (commit == OLD and key == "git/base-line15.json5")
                        or (
                            commit in history[name]
                            and key == "git/history/" + commit[:10] + "-" + name + ".json5"
                        )
                    )
                ):
                    raise ValueError("未知的上游修订文件")
            rec.update(revision=commit, project=project)
            if project in (UPSTREAM, REPOS["next"], REPOS["robot"]):
                status = "MIT_upstream_third_party_rights_pending_review"
            elif project == REPOS["boy"]:
                status = "CC_BY_SA_4_0_upstream_image_rights_pending_review"
            else:
                status = "unknown_pending_review"
        if key.startswith("git/october/") and not row["url"].startswith(
            f"{GIT}{HISTORY}/{ARCHIVE_COMMIT}/data/2026/2026-10/raw/bjsubway/images/"
        ):
            raise ValueError("十月历史图版本错误")
        inventory[key] = dict(**rec, provider=url.hostname, licenseStatus=status)
    for k in ("lineStations", "getTimeinfos"):
        if inventory[f"official/{k}.json"]["url"] != API + k:
            raise ValueError("官网接口不匹配")
    for key, rec in inventory.items():
        if (
            key.startswith(("official/detail/", "transfer-sites/"))
            and rec["url"] != API + "getStationDetail?accLocation=" + Path(key).stem
        ):
            raise ValueError("站点入口编号不匹配")
    for current in ("line15.json5", "metadata.json5"):
        if (
            inventory["git/current/" + current]["url"]
            != f"{GIT}{UPSTREAM}/{PEER}/data/beijing/{current}"
        ):
            raise ValueError("当前参考版本不匹配")
    for item in ("images/486.jpg", "images/535.jpg", "images/1863.jpg", "images/1864.jpg"):
        code = Path(item).stem
        rev = load(root / f"explore/boy/revisions/{code}.json")[0]["commit"]["committer"]["date"]
        if not rev.startswith("2024-01-23"):
            raise ValueError("历史参考图的时间已变动")
    return inventory


def _planner(root, work, receipts):
    checks = []
    controls = {}
    probes = []
    endpoints = set()
    signatures = defaultdict(set)
    for topic, filename in (("line15", "route-requests.jsonl"), ("walk", "walking-requests.jsonl")):
        for case in rows(work / filename):
            key = case["key"]
            rec = receipts[key]
            u = urlsplit(rec["url"])
            params = parse_qs(u.query)
            o, d, t = case["origin"], case["destination"], case["minute"]
            if (
                key in endpoints
                or not key.startswith(f"planner/{topic}/")
                or rec["url"] != case["url"]
                or u.netloc != "map.bjsubway.com"
                or u.path != "/searchstartend"
                or params["start"] != [o]
                or params["end"] != [d]
                or params["mintype"] != ["1"]
                or params["time"] != [f"{t//60:02d}:{t%60:02d}"]
            ):
                raise ValueError(f"运营方查询方向、站点或分钟不一致 {key}")
            endpoints.add(key)
            content = load(root / key)
            if (
                content["result"] != "success"
                or content["reach"] is not None
                or content["reachfangan"]
                or len(content["fangan"]) != 1
            ):
                raise ValueError("出现新的运营方时刻或可达性证据，需重新审核")
            plan = content["fangan"][0]["p"]
            if plan[0][0][1] != o or plan[-1][-1][1] != d:
                raise ValueError(f"运营方返回站序错误 {key}")
            kind = case.get(
                "kind",
                "reviewed_candidate" if "reviewed_candidate" in case.get("tags", []) else "comparison",
            )
            if topic == "line15":
                if len(plan) != 1 or _key(plan[0], t) != ("15", o, d, t):
                    raise ValueError("15 号线相邻区间不匹配")
            elif kind == "control":
                (leg,) = plan
                signature = _key(leg, t)
                if signature in controls or int(leg[0][2]) != 0:
                    raise ValueError("单段计时基准异常")
                controls[signature] = (int(leg[1][2]), key)
            elif kind in ("transfer", "cutoff"):
                probes.append((case, plan))
            else:
                raise ValueError("未知换乘查询种类")
            signatures[topic, o, d].add(_sha(content["fangan"]))
            checks.append(
                dict(
                    sourceKey=key,
                    topic=topic,
                    kind=kind,
                    origin=o,
                    destination=d,
                    minute=t,
                    sha256=rec["sha256"],
                    reach=None,
                    timetableProof=False,
                    lines=[LINES[part[0][0]][0] for part in plan],
                    planSha256=_sha(content["fangan"]),
                )
            )
    if endpoints != {k for k in receipts if k.startswith("planner/")} or any(
        len(q) != 1 for q in signatures.values()
    ):
        raise ValueError("时段间存在不同规划结果或有未核验的响应")
    if Counter(r["kind"] for r in checks) != {
        "reviewed_candidate": 192,
        "comparison": 64,
        "transfer": 60,
        "control": 72,
        "cutoff": 32,
    }:
        raise ValueError("运营方查询矩阵不完整")
    return checks, probes, controls


def _walks(root, graph, table, probes, controls):
    latest = parse_json5(root / "git/current/metadata.json5")["transfers"]
    watched = rows(PRIOR / "walking_evidence.jsonl")
    directed = {(q["origin"], q["destination"]): q for q in watched}
    links = {(r["fromNode"], r["toNode"]): r for r in table["walks"] if r["seconds"] is None}
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    lines = {q["id"]: q["name"] for q in graph["lines"]}
    rides = defaultdict(set)
    for p in table["patterns"]:
        for i, (a, b) in enumerate(zip(p["nodes"], p["nodes"][1:])):
            if i < p["boardLimit"] and i not in p["passing"] and i + 1 not in p["passing"]:
                rides[a, b].add(p["direction"])
    groups = defaultdict(list)
    for record, legs in probes:
        key = record["origin"], record["destination"]
        ref = directed[key]
        entry = legs[0][-1]
        if (
            LINES[legs[0][0][0]][0] != ref["fromLine"]
            or LINES[legs[1][0][0]][0] != ref["toLine"]
            or entry[1] != legs[1][0][1]
            or entry[1] != ref["station"]
        ):
            raise ValueError("复核未经过指定换乘站或线路")
        groups[key].append((record, legs))
    output = []
    for pair, ref in directed.items():
        a, b = ref["fromNode"], ref["toNode"]
        hub = ref["station"]
        edge = links[a, b]
        if (
            edge["kind"] != ref["transferType"]
            or edge["topologyStatus"] != "official_confirmed"
            or edge["directionStatus"] != "official_confirmed"
            or edge["basis"] != "unknown"
            or names[a] != hub
            or names[b] != hub
            or (names[ref["originNode"]], names[ref["targetNode"]]) != pair
            or rides[ref["originNode"], a] != {ref["fromDirection"]}
            or rides[b, ref["targetNode"]] != {ref["toDirection"]}
        ):
            raise ValueError("换乘站轨道方向、站内站外或基础用时已变化")
        estimate = derive_approaches(
            latest[hub],
            lines[ref["fromLine"]],
            ref["fromDirection"],
            lines[ref["toLine"]],
            ref["toDirection"],
        )
        if any(ref[k] != v for k, v in estimate.items()):
            raise ValueError("换乘估计或方向依据发生变化")
        single = []
        stamps = []
        findings = []
        for req, legs in groups[pair]:
            diff = int(legs[1][0][2]) - int(legs[0][-1][2])
            if req["kind"] == "transfer":
                stamps.append(req["minute"])
                diff, ids = pair_controls(legs, req["minute"], controls)
                single.extend(ids)
            if diff != ref["plannerGapSeconds"]:
                raise ValueError("规划累计差已变化，无法核为步行")
            findings.append(req["key"])
        if sorted(stamps) != TIMES or len(single) != 12:
            raise ValueError("换乘与同分钟单段对照不齐")
        source = "reverse_only" if estimate["basis"] == "reverse_not_observed" else "direct"
        output.append(
            dict(
                **{
                    k: ref[k]
                    for k in (
                        "station",
                        "fromNode",
                        "toNode",
                        "fromDirection",
                        "toDirection",
                        "origin",
                        "destination",
                        "originNode",
                        "targetNode",
                        "transferType",
                        "samePlatform",
                        "requiresExit",
                        "reentryRequired",
                        "plannerGapSeconds",
                        "plannerGapMeaning",
                    )
                },
                **estimate,
                sourceDirection=source,
                probeCount=len(findings),
                probeKeys=findings,
                controls=single,
                entryRestrictions="not_proven",
                verifiedOn=DATE,
                sourceKeys=[
                    "git/current/metadata.json5",
                    "git/current/transfer.py",
                    *(
                        [
                            "official/yan-historical.html",
                            "official/bjmoa-7276.html",
                            "walk/context-0.html",
                            "transfer-sites/151019307.json",
                            "transfer-sites/151018533.json",
                        ]
                        if hub == "阎村东"
                        else [
                            "walk/context-1.html",
                            "walk/context-2.html",
                            "official/rong-overpass.html",
                            "transfer-sites/151019557.json",
                            "transfer-sites/151015197.json",
                        ]
                    ),
                ],
            )
        )
    if {r["fromNode"] for r in output} != {n[0] for n in links} or len(output) != 10 or len(links) != 4:
        raise ValueError("未知步行方向覆盖范围发生改变")
    (rule,) = [
        e for e in graph["transferEdges"] if (e["from"], e["to"]) == ("YZ:code:9637", "YZ-T1:code:7929")
    ]
    entries = []
    for e in rule["evidence"]:
        if e.get("sourceType") != "github_candidate":
            continue
        segment = e["payload"]
        if segment not in latest["荣昌东街"] or "from_direction" in segment or "apply_time" in segment:
            raise ValueError("参考方向不再是单个目标站台条件")
        direction = segment["to_direction"]
        references = {
            q["estimateSeconds"]
            for q in output
            if q["fromNode"] == rule["from"] and q["toDirection"] == direction
        }
        if references != {int(60 * segment["minutes"])} or not min(references) > 0:
            raise ValueError("参考耗时与给定平台不符")
        entries.append(
            dict(toDirection=direction, seconds=min(references), sourceRowId=e["sourceRowId"])
        )
    if rule["transferType"] != "out_of_station" or len(entries) != 2:
        raise ValueError("不能改变已核实的出站属性")
    trial = dict(
        fromNode=rule["from"],
        toNode=rule["to"],
        station="荣昌东街",
        kind=rule["transferType"],
        directionEstimates=entries,
        defaultEnabled=False,
        measured=False,
        serviceMonth=None,
        scope="forward_only",
        sourceKey="git/current/metadata.json5",
        sourceSha256=digest(root / "git/current/metadata.json5"),
    )
    history = []
    for path in sorted((root / "git/history").glob("*-metadata.json5")):
        data = parse_json5(path)["transfers"]
        history.append(
            dict(
                sourceKey=path.relative_to(root).as_posix(),
                sha256=digest(path),
                revision=load(Path(str(path) + ".meta"))["url"].split("/")[5],
                measurementsConfirmed=False,
                entries={
                    hub: [
                        dict(
                            fromDirection=r.get("from_direction"),
                            toDirection=r.get("to_direction"),
                            minutes=r["minutes"],
                            distance=r.get("distance"),
                        )
                        for r in data.get(hub, [])
                    ]
                    for hub in ("阎村东", "荣昌东街")
                },
            )
        )
    return output, history, trial


def build(work=WORK, *, parse=parse_line_json5):
    root = work / "sources"
    graph = load(BASE / "assets/beijing_route_candidate.json")
    table = network_view(BASE / "assets")
    receipts = _receipts(root)
    data = audit_line(work, graph, table, receipts, parse)
    charts = data.pop("scopes")
    checks, probes, controls = _planner(root, work, receipts)
    transfers, history, trial = _walks(root, graph, table, probes, controls)
    data.update(transfers=transfers, history=history, checks=checks, receipts=list(receipts.values()))
    disputed = {(r["station"], r["nextStation"], r["candidate"]) for r in data["events"]}
    if disputed != {
        (r["origin"], r["destination"], r["minute"])
        for r in checks
        if r["kind"] == "reviewed_candidate"
    }:
        raise ValueError("192 处上车分钟没有逐一匹配官方规划器查询")
    proof = {filename: sha256(_jsonl(data[key])).hexdigest() for key, filename in FILES.items()}
    reference = dict(
        **FLAGS,
        previousViewSha256=_sha(table),
        graphSha256=digest(BASE / "assets/beijing_route_candidate.json"),
        evidence=proof,
        scopes=charts,
        firstBoundaries=data["boundary"],
        walkTrial=trial,
        unknownWalkEdges=[
            dict(
                fromNode=q["fromNode"],
                toNode=q["toNode"],
                kind=q["kind"],
                seconds=None,
                walkMeasured=False,
                defaultAssumptionSeconds=300,
            )
            for q in table["walks"]
            if q["seconds"] is None
        ],
    )
    view = _project(table, reference)
    summary = dict(
        schema="metromind.line15_audit.v1",
        asOf=DATE,
        productionPromotionAllowed=False,
        serviceMonthProven=False,
        physicalTripConfirmed=False,
        verifiedWalkingSeconds=0,
        unknownWalkDirections=len(reference["unknownWalkEdges"]),
        referenceSha256=_sha(reference),
        previousViewSha256=_sha(table),
        reviewedViewSha256=_sha(view),
        proof=proof,
        panels=len(data["panels"]),
        printedMinutes=sum(r["printedCount"] for r in data["panels"]),
        boardingPositions=sum(r["boardingCount"] for r in data["panels"]),
        affectedBoardings=len(data["events"]),
        affectedChains=len(data["chains"]),
        otherStopsChecked=sum(r["otherStopsChecked"] for r in data["chains"]),
        findings=Counter(r["disposition"] for r in data["events"]),
        readings=sum(r["printedCount"] for r in data["panels"] if r["target"]),
        earlierVersionOnly=sum(r["version"] == "earlier_sequence" for r in data["panels"]),
        calendarDifferenceCount=len(data["boundary"]),
        derivedDifferences=len(data["outliers"]),
        retimedBoardings=0,
        originalWarningsRetained=True,
        additionalFirstWarnings=len(data["boundary"]),
        trialDefaultEnabled=False,
        transferConditions=len(transfers),
        routeProbes=Counter(q["kind"] for q in checks),
        confirmedByOfficialPlanner=0,
        receipts=len(receipts),
    )
    return dict(**data, reference=reference, summary=summary)


def verify_public(output=REPORTS):
    summary = load(output / "summary.json")
    if (
        summary["referenceSha256"] != PIN
        or summary["productionPromotionAllowed"] is not False
        or summary["serviceMonthProven"] is not False
        or summary["retimedBoardings"] != 0
        or summary["proof"] != {fn: digest(output / fn) for fn in FILES.values()}
    ):
        raise ValueError("公开核验摘要与补充资料不匹配")
    ledger = {k: rows(output / f) for k, f in FILES.items()}
    receipts = {q["key"]: q for q in ledger["receipts"]}
    if len(receipts) != len(ledger["receipts"]) or len(receipts) != summary["receipts"]:
        raise ValueError("来源回执重复")
    for k, r in receipts.items():
        if (
            not r["licenseStatus"]
            or not r["url"].startswith("https://")
            or urlsplit(r["url"]).hostname not in HOSTS
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
        ):
            raise ValueError(f"公开来源记录不完整 {k}")
    checked = {q["sourceKey"]: q for q in ledger["panels"]}
    if len(checked) != 76 or len(ledger["panels"]) != 76:
        raise ValueError("15 号线方向图缺失")
    for k, r in checked.items():
        if (
            r["imageSha256"] != receipts[k]["sha256"]
            or r["archiveSha256"] != receipts[r["archiveKey"]]["sha256"]
            or r["detailKey"] not in receipts
        ):
            raise ValueError("逐站图与采集依据不一致")
    for r in ledger["events"]:
        left, right = checked[r["leftKey"]], checked[r["rightKey"]]
        panel = checked[r["sourceKey"]]
        if (
            not r["warning"]
            or r["retimed"]
            or r["observedDeparture"] is not None
            or r["candidate"] != r["peerDerived"]
            or panel["version"] != "earlier_sequence"
            or any(
                s["dateGroup"] != "双休日" or s["direction"] != r["direction"]
                for s in [panel, left, right]
            )
            or (left["node"], panel["node"], right["node"])
            != (r["leftNode"], r["node"], r["rightNode"])
        ):
            raise ValueError("上车证据的方向、来源或状态不符")
    for r in ledger["transfers"]:
        if (
            r["seconds"] is not None
            or r["walkMeasured"]
            or r["defaultApplied"]
            or not set(r["sourceKeys"] + r["probeKeys"] + r["controls"]) <= receipts.keys()
        ):
            raise ValueError("缺少换乘回执或误用估值")
    if (
        len(ledger["events"]) != 192
        or len(ledger["transfers"]) != 10
        or len(ledger["boundary"]) != 2
        or len(ledger["checks"]) != 420
        or any(
            q["reach"] is not None
            or q["timetableProof"]
            or receipts[q["sourceKey"]]["sha256"] != q["sha256"]
            for q in ledger["checks"]
        )
    ):
        raise ValueError("覆盖范围或规划回执不符")
    return summary


def write(result, work=WORK, output=REPORTS):
    if _sha(result["reference"]) != PIN:
        raise ValueError("原始资料或核验策略发生变化")
    output.mkdir(exist_ok=True, parents=True)
    for tag, filename in FILES.items():
        (output / filename).write_bytes(_jsonl(result[tag]))
    (output / "summary.json").write_bytes(encode(result["summary"]))
    (work / ASSET).write_bytes(encode(result["reference"]))
    return verify_public(output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--public-only", action="store_true")
    args = cli.parse_args()
    summary = verify_public() if args.public_only else write(build())
    print({k: v for k, v in summary.items() if k != "proof"})
