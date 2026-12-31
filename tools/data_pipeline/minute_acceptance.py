"""Network-wide gate, separate from the narrowly defined 33-event review.

The candidate clock itself is not an independent reference. A full printed
column must match a prior operator image digest (including order and repeats)
or the event is classified as lacking evidence. A matching minute does not
prove a physical turn, arrival semantics or an applicable service month.
"""

from collections import Counter
from datetime import datetime
import argparse
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from .line10_loop import ARCHIVE_COMMIT, PEER
from .line10_evidence import _blob, UPSTREAM, HISTORY, GIT
from .json5_adapter import _read_json5
from .minute_impact import RELEASE
from .minute_review import ASSET, DATE, PIN, REPORTS, WORK, REVIEW_DATE, FINAL_WORK, network_view
from .minute_sources import load, _jsonl, _sha, verify_public
from .p0_refresh import ARCHIVE, PUBLIC, PENDING, digest, rows, encode
from .minute_coverage import _coverage


def _revalidate(work, archive, inventory, *, date=DATE):
    # The server may return 304. Re-verify the exact bytes that backed the
    # If-Modified-Since check. A 304 never counts as a new image download.
    linked = {}
    pages = {}
    proof = []
    current = work / "sources"
    for f in sorted((work / "net-audit").rglob("*.meta")):
        r = load(f)
        key = r["key"]
        origin = archive / key
        if (
            key != f.with_suffix("").relative_to(work / "net-audit").as_posix()
            or not origin.resolve().is_relative_to(archive.resolve())
            or digest(origin) != r["priorSha256"]
            or r["status"] not in ("GET", "not_modified", "current_receipt")
            or not r["collectedAt"].startswith(date)
            or datetime.fromisoformat(r["collectedAt"]).tzinfo is None
            or urlsplit(r["url"]).scheme != "https"
            or load(Path(str(origin) + ".meta"))["url"] != r["url"]
        ):
            raise ValueError(f"回查来源、日期或摘要不符 {key}")
        path = origin
        if r["status"] == "current_receipt":
            specific = key + (".json" if r["kind"] == "detail" else "")
            if r["kind"] in {"moa", "mtr-lines"} and not specific.endswith(".html"):
                specific += ".html"
            path = current / specific
        elif r["status"] == "not_modified":
            if (
                not r["lastModified"]
                or load(Path(str(origin) + ".meta"))["lastModified"] != r["lastModified"]
            ):
                raise ValueError("缓存校验器不符")
        elif r["sha256"] != r["priorSha256"]:
            path = f.with_suffix("")
        if digest(path) != r["sha256"]:
            raise ValueError(f"原始内容已变 {key}")
        if r["kind"] == "image":
            if r["url"] != inventory[key]["url"] or r["sha256"] != inventory[key]["sha256"]:
                raise ValueError(f"站图有新版本，需要重新提取 {key}")
        elif r["kind"] == "detail":
            raw = load(path)["data"]
            prior = load(origin)["data"]
            st = raw["station"] or {}
            if raw["lines"] != prior["lines"] or (st.get("trainSchedules") or []) != (
                (prior["station"] or {}).get("trainSchedules") or []
            ):
                raise ValueError(f"车站线路或站图列表发生变化 {key}")
            for poster in st.get("trainSchedules", []) or []:
                k = "images/" + poster["id"] + ".jpg"
                if k not in inventory or unquote(inventory[k]["url"]) != poster["imagePath"]:
                    raise ValueError(f"北京地铁官网已更换站图 {k}")
                linked.setdefault(k, key)
        else:
            b = path.read_bytes()
            if re.findall(rb"\b[0-2]?\d:[0-5]\d\b", b) != re.findall(
                rb"\b[0-2]?\d:[0-5]\d\b", origin.read_bytes()
            ):
                raise ValueError(f"发布页的时钟文本有更新 {key}")
            pages[key] = b
        proof.append(dict(**r, licenseStatus=PENDING))
    tr = work / (
        "sources/extra/line22-stations.html"
        if date == REVIEW_DATE
        else "supplemental-sources/line22-stations.html"
    )
    meta = load(Path(str(tr) + ".meta"))
    if (
        digest(tr) != meta["sha256"]
        or digest(tr) != digest(archive / "tr22")
        or meta["url"] != "https://www.bjmoa.cn/trainTimeList_363.html?sline=31"
    ):
        raise ValueError("22 号线时刻入口内容有变")
    pages[meta["key"]] = tr.read_bytes()
    for k, q in inventory.items():
        if q["provider"] != "bjsubway":
            filename = q["url"].split("/")[-1].encode()
            linked[k] = next((p for p, b in pages.items() if filename in b), None)
    if len(proof) != 2686 or linked.keys() != inventory.keys() or not all(linked.values()):
        raise ValueError("方向图未与官方入口关联")
    for r in proof:
        if r["kind"] == "image":
            r["pageKey"] = linked[r["key"]]
    return proof, dict(**meta, licenseStatus=PENDING)


def _fresh_sources(final, archive, inventory):
    root = final / "sources"
    pinned = {r["key"]: r for r in rows(REPORTS / "receipts.jsonl")}
    line_files = {Path(r["sourceKey"]).name: r for r in rows(PUBLIC / "peer_versions.jsonl")}
    proof = []
    for alias, revision, repo in (("bst", PEER, UPSTREAM), ("mn", ARCHIVE_COMMIT, HISTORY)):
        tree = load(root / f"gh/{alias}-tree.json")
        if (
            tree["truncated"]
            or tree["sha"] != revision
            or load(root / f"gh/{alias}-history.json")[0]["sha"] != revision
        ):
            raise ValueError(f"GitHub 版本已改变，需重新核查 {repo}")
        if alias == "bst":
            blobs = {e["path"]: e["sha"] for e in tree["tree"] if e["type"] == "blob"}
    for file in sorted(root.rglob("*.meta")):
        path = file.with_suffix("")
        r = load(file)
        key = path.relative_to(root).as_posix()
        u = urlsplit(r["url"])
        if (
            r["key"] != key
            or u.scheme != "https"
            or digest(path) != r["sha256"]
            or path.stat().st_size != r["bytes"]
            or not r["collectedAt"].startswith(REVIEW_DATE)
            or not path.resolve().is_relative_to(root.resolve())
        ):
            raise ValueError(f"12 月 31 日回查文件与索引不符 {key}")
        kind = "public_page"
        if key.startswith("gh/") and key.endswith(".json5"):
            name = path.name
            ghpath = "data/beijing/" + name
            if r["url"] != f"{GIT}{UPSTREAM}/{PEER}/{ghpath}" or blobs[ghpath] != _blob(path):
                raise ValueError(f"Git 版本或内容未锁定 {name}")
            if name in line_files:
                q = line_files[name]
                if r["sha256"] != q["sha256"]:
                    raise ValueError(f"运营时刻来源已更新 {name}")
                kind = "line_schedule"
                r["lineId"] = q["lineId"]
            elif name == "metadata.json5" and r["sha256"] == pinned[key]["sha256"]:
                kind = "transfer_metadata"
            else:
                raise ValueError("换乘资料版本改变")
        elif key.startswith("images/"):
            if r["url"] != inventory[key]["url"] or r["sha256"] != inventory[key]["sha256"]:
                raise ValueError(f"12 月站图变化 {key}")
            kind = "station_image"
        elif key.startswith(("detail/", "transfer-sites/", "moa/")) or key in (
            "official/getTimeinfos.json",
            "official/lineStations.json",
        ):
            if r["url"] != pinned[key]["url"] or r["sha256"] != pinned[key]["sha256"]:
                raise ValueError("车站或首末班信息发生变化")
            kind = "station_detail_or_boundary"
        elif key.startswith("gh/"):
            if r["url"] != pinned[key]["url"]:
                raise ValueError("GitHub 版本证据缺失")
            kind = "git_tree_or_history"
        proof.append(
            dict(
                **r,
                kind=kind,
                provider=u.hostname,
                licenseStatus=(
                    "MIT_upstream_third_party_rights_pending_review"
                    if key.endswith(".json5")
                    else PENDING
                ),
            )
        )
    if len(line_files) != 29 or {r.get("lineId") for r in proof if r["kind"] == "line_schedule"} != {
        q["lineId"] for q in line_files.values()
    }:
        raise ValueError("缺少全网版本指纹")
    keys = {q["key"] for q in proof}
    if not {r["sourceKey"] for r in rows(REPORTS / "decisions.jsonl")} <= keys:
        raise ValueError("未逐一更新全部争议站图")
    notice = load(root / "extra/nye.html.meta")
    text = (root / "extra/nye.html").read_text(encoding="utf8")
    if (
        not notice["url"].startswith("https://www.beijing.gov.cn/")
        or "2026-12-31" not in text
        or "适时加开列车" not in text
    ):
        raise ValueError("临时加车公告发生变化")
    exceptions = []
    for line, stops in (
        ("L1-BT", ["苹果园", "环球度假区"]),
        ("L4-DX", ["国家图书馆", "西红门"]),
        ("L6", ["金安桥", "潞阳"]),
        ("L12", ["驼房营", "高家园"]),
    ):
        if any(s not in text for s in stops):
            raise ValueError(f"加车站点无公告支持 {line}")
        exceptions.append(
            dict(
                serviceDate=REVIEW_DATE,
                lineId=line,
                namedBoardingStations=stops,
                sourceKey=notice["key"],
                sourceSha256=notice["sha256"],
                type="temporary_additional_service",
                applied=False,
                annual=False,
                reason="no_full_station_schedule",
            )
        )
    return proof, exceptions


def _group_by_line(graph, coverage, bounds, table):
    result = []
    for info in sorted(graph["lines"], key=lambda x: x["id"]):
        lid = info["id"]
        sections = [r for r in coverage if r["lineId"] == lid]
        bs = [r for r in bounds if r["lineId"] == lid]
        if not sections or {r["day"] for r in bs} != {1, 5, 6, 7}:
            raise ValueError(f"缺少线路日期组记录 {lid}")
        result.append(
            dict(
                lineId=lid,
                name=info["name"],
                boardingNodes=len({r["node"] for r in sections}),
                directions=sorted({r["direction"] for r in sections}),
                dateGroups=sorted({r["dateGroup"] for r in sections}),
                scopes=len(sections),
                boardingEvents=sum(r["boardingCount"] for r in sections),
                scopesWithoutChart=sum(not r["sourceKeys"] for r in sections),
                boardingsWithoutChart=sum(r["boardingCount"] for r in sections if not r["sourceKeys"]),
                unmatchedBoardings=sum(r["unmatchedBoardings"] or 0 for r in sections),
                reportedBoundaries=Counter(r["status"] for r in bs),
                withheldChains=sum(r["lineId"] == lid for r in table["withheldDetails"]),
                clockBasis="station_departure_minutes",
                serviceMonth=None,
                routingEligible=False,
            )
        )
    return result


def virtual_links(walks, graph, docs):
    """Audit only GitHub's directed links, including two distinct Fuxingmen approaches."""
    stations = {s["id"]: s for s in graph["nodes"]}
    lines = {s["id"]: s["name"].split("/")[0] for s in graph["lines"]}

    def scope(station):
        return re.sub(r"\(\d+号线\)$", "", station)

    pending = {
        (scope(q["from_station"]), t["from"], scope(q["to_station"]), t["to"]): t["minutes"] * 60
        for q in docs
        for t in q["times"]
    }
    if len(pending) != sum(len(q["times"]) for q in docs):
        raise ValueError("重复的开源站外连接")
    result = []
    for r in walks:
        if r["kind"] != "virtual":
            if (
                r["topologyStatus"] != "official_confirmed"
                or r["directionStatus"] != "official_confirmed"
            ):
                raise ValueError("正式换乘边缺少方向依据")
            continue
        a, b = stations[r["fromNode"]], stations[r["toNode"]]
        key = (a["name"], lines[a["lineId"]], b["name"], lines[b["lineId"]])
        expected = pending.pop(key, None)
        if (
            type(r["seconds"]) is not int
            or r["seconds"] <= 0
            or r["seconds"] != expected
            or r["basis"] != "github_candidate"
            or r["topologyStatus"] != "candidate"
            or r["directionStatus"] != "candidate"
        ):
            raise ValueError("站外连接与开源方向、估计时间或可信度不符")
        result.append(
            dict(
                fromNode=a["id"],
                toNode=b["id"],
                fromStation=a["name"],
                toStation=b["name"],
                estimatedSeconds=r["seconds"],
                observedSeconds=None,
                kind="virtual",
                sourceKey="gh/metadata.json5",
                checkedOn=REVIEW_DATE,
                status="candidate_only",
            )
        )
    if pending:
        raise ValueError("开源站外连接未完整核对")
    return result


def _freshness(proof):
    images = [r for r in proof if r["kind"] == "image"]
    return dict(
        downloaded=sum(r["status"] != "not_modified" for r in images),
        notModified=sum(r["status"] == "not_modified" for r in images),
        changed=sum(r["priorSha256"] != r["sha256"] for r in images),
    )


def public_gate(folder):
    verify_public(folder)
    result = load(folder / "acceptance.json")
    if (
        result["minuteReferenceSha256"] != PIN
        or result["candidateChecksPass"] is not True
        or result["productionPromotionAllowed"] is not False
        or result["finalMinuteAccepted"] is not False
        or any(Path(f).name != f or digest(folder / f) != sha for f, sha in result["proof"].items())
    ):
        raise ValueError("验收证书未绑定当前资料")
    proof = rows(folder / "network_revalidation.jsonl")
    inventory = {q["key"]: q for q in rows(PUBLIC / "poster_inventory.jsonl")}
    seen = set()
    for r in proof:
        if (
            r["key"] in seen
            or not r["licenseStatus"]
            or not r["url"].startswith("https://")
            or not r["collectedAt"].startswith(DATE)
            or not r["lastCheckedAt"].startswith(REVIEW_DATE)
        ):
            raise ValueError("全网来源回执重复或没有日期")
        seen.add(r["key"])
        if r["kind"] == "image" and not (
            r["pageKey"] and r["sha256"] == r["currentSha256"] == inventory[r["key"]]["sha256"]
        ):
            raise ValueError("站图指纹与入口未闭合")
    if not inventory.keys() <= seen or len(inventory) != 2052:
        raise ValueError("缺少核验图片")
    guards = rows(folder / "boarding_guard_checks.jsonl")
    tested = {(r["node"], r["firstEventId"]) for r in guards}
    if (
        len(tested) != result["allMarkedBoardings"]
        or len(guards) * 2 != result["guardChecks"]
        or any(
            not r["warningVisible"]
            or not r["excludedInStrictMode"]
            or r["minuteReferenceSha256"] != PIN
            for r in guards
        )
        or not {(r["node"], r["firstEventId"]) for r in rows(folder / "unmatched_boardings.jsonl")}
        <= tested
    ):
        raise ValueError("争议过滤未覆盖全部待核发车位置")
    spans = rows(folder / "boarding_coverage.jsonl")
    lines = rows(folder / "by_line.jsonl")
    if (
        not all(set(r["sourceKeys"]) <= inventory.keys() for r in spans)
        or len(lines) != 29
        or result["scopes"] != len(spans)
        or result["boardingEvents"] != sum(x["boardingCount"] for x in spans)
        or result["unmatchedBoardings"] != sum(x["unmatchedBoardings"] or 0 for x in spans)
        or result["unmatchedBoardings"] != len(rows(folder / "unmatched_boardings.jsonl"))
        or result["candidateOnlyWithoutPanels"]
        != sum(x["boardingCount"] for x in spans if not x["sourceKeys"])
    ):
        raise ValueError("线路或可乘发车范围无法汇总")
    for name in ("all_station_cutoffs.json", "estimated_cutoffs.json", "route_quality.json"):
        proof = load(folder / name)
        if (
            proof["sourceSha256"][ASSET] != PIN
            or proof.get("mismatches", proof.get("differences")) != 0
        ):
            raise ValueError("算法证据与安装包不一致")
    return result


def build(work=WORK, final=FINAL_WORK, release=RELEASE):
    inventory = {q["key"]: q for q in rows(PUBLIC / "poster_inventory.jsonl")}
    original, extra = _revalidate(work, ARCHIVE, inventory)
    latest, _ = _revalidate(final, ARCHIVE, inventory, date=REVIEW_DATE)
    newest = {q["key"]: q for q in latest}
    proof = []
    for rec in original:
        r = newest[rec["key"]]
        if r["url"] != rec["url"]:
            raise ValueError("回查 URL 不同")
        proof.append(
            dict(
                **rec,
                lastCheckedAt=r["collectedAt"],
                latestStatus=r["status"],
                currentSha256=r["sha256"],
            )
        )
    evidence, notices = _fresh_sources(final, ARCHIVE, inventory)
    (REPORTS / "line22_page.json").write_bytes(encode(extra))
    graph = load(release / "assets/beijing_route_candidate.json")
    table = network_view(release / "assets")
    audit = load(release / "audit.json")
    bounds = rows(work / "engine/full_bounds.jsonl")
    snapshot = load(REPORTS / "summary.json")
    coverage, alerts = _coverage(table, graph, ARCHIVE, inventory)
    if (
        snapshot["projectedViewSha256"] != _sha(table)
        or coverage != rows(REPORTS / "boarding_coverage.jsonl")
        or alerts != rows(REPORTS / "unmatched_boardings.jsonl")
        or digest(REPORTS / "walking_evidence.jsonl")
        != load(release / "assets" / ASSET)["walkEvidenceSha256"]
    ):
        raise ValueError("全网核验未对应输入资产")
    marked = {(r["node"], e) for r in table["boardingGaps"] for e in r["firstEventIds"]}
    marked.update((r["node"], r["firstEventId"]) for r in table["boardingDisputes"])
    if not {(q["node"], q["firstEventId"]) for q in alerts} <= marked:
        raise ValueError("遗漏站位风险提示")
    lines = _group_by_line(graph, coverage, bounds, table)
    b = Counter(q["status"] for q in bounds)
    equal = b["match"]
    diffs = sum(n for k, n in b.items() if "diff" in k)
    unknown = sum(r["seconds"] is None for r in table["walks"])
    virtual = virtual_links(
        table["walks"], graph, _read_json5(final / "sources/gh/metadata.json5")["virtual_transfers"]
    )
    cutoffs = load(REPORTS / "all_station_cutoffs.json")
    estimates = load(REPORTS / "estimated_cutoffs.json")
    operator = load(REPORTS / "network_summary.json")
    if (
        operator["boundaryStatus"] != b
        or len(bounds) != equal + diffs + b["terminal_only"] + b["no_public_boundary"]
        or cutoffs["checks"] + estimates["checks"] != 7726400
        or audit["eventIntegrity"]["throughLinksChecked"] != 18
        or audit["structuralErrors"]
        or audit["candidateStatus"] != "structurally_valid_withheld_evidence"
        or any(
            q["missingIncomingNodes"] or q["missingOutgoingNodes"]
            for q in audit["dayCoverage"].values()
        )
        or len(virtual) != 5
        or len(table["walks"]) - len(virtual) != 260
        or operator["minuteReferenceSha256"] != PIN
    ):
        raise ValueError("结构、归档、方向或可达性证书未通过")
    for path, items in (
        ("virtual_links", virtual),
        ("network_revalidation", proof),
        ("december_followup", evidence),
        ("service_exceptions", notices),
        ("by_line", lines),
        ("boundary_exceptions", [r for r in bounds if r["status"] not in ("match", "terminal_only")]),
    ):
        (REPORTS / (path + ".jsonl")).write_bytes(_jsonl(items))
    required = [
        "summary.json",
        "virtual_links.jsonl",
        "network_revalidation.jsonl",
        "december_followup.jsonl",
        "by_line.jsonl",
        "line22_page.json",
        "service_exceptions.jsonl",
        "boundary_exceptions.jsonl",
        "walking_receipts.jsonl",
        "walking_evidence.jsonl",
        "walking_sensitivity.jsonl",
        "all_station_cutoffs.json",
        "estimated_cutoffs.json",
        "network_summary.json",
        "route_quality.json",
        "impact.json",
        "change_replay.json",
        "official_checks.jsonl",
        "direct_departure_checks.jsonl",
        "boarding_guard_checks.jsonl",
        "all_change_paths.jsonl",
        "default_cutoff_changes.jsonl",
        "default_change_paths.jsonl",
        "route_receipts.jsonl",
        "profile_checks.jsonl",
    ]
    data = dict(
        schema="metromind.network_minute_acceptance.v1",
        checkedOn=REVIEW_DATE,
        minuteReferenceSha256=PIN,
        candidateChecksPass=True,
        finalMinuteAccepted=False,
        productionPromotionAllowed=False,
        physicalTripIdentity=table["physicalTripIdentity"],
        sameServiceMonthProven=False,
        imageFreshness=_freshness(original),
        latestImageFreshness=_freshness(latest),
        scopes=len(coverage),
        stationGroups=cutoffs["stationGroups"],
        lines=len(lines),
        boardingNodes=len({q["node"] for q in coverage}),
        boardingEvents=sum(r["boardingCount"] for r in coverage),
        candidateOnlyWithoutPanels=sum(r["boardingCount"] for r in coverage if not r["sourceKeys"]),
        scopeStatus=Counter(q["status"] for q in coverage),
        matches=equal,
        boundaryDifferences=diffs,
        noPublishedBoundaries=b["no_public_boundary"],
        terminalOnly=b["terminal_only"],
        disputedBoundaryBoardings=snapshot["held"],
        unmatchedBoardings=len(alerts),
        warningsByCategory=Counter(q["category"] for q in alerts),
        allMarkedBoardings=len(marked),
        guardChecks=len(rows(REPORTS / "boarding_guard_checks.jsonl")) * 2,
        unknownWalkSeconds=unknown,
        transferStatuses=audit["transferEvidence"]["statusCounts"],
        virtualDirections=len(virtual),
        officialDirections=len(table["walks"]) - len(virtual),
        pendingServiceChains=len(table["withheldDetails"]),
        withheld=table["withheld"],
        loopLinksInferred=audit["eventIntegrity"]["loopLinksChecked"],
        throughCandidates=len(table["throughServices"]),
        temporaryServiceApplied=False,
        operatorGuarantee=False,
        blockers=[
            "unmatched_minutes",
            "missing_station_charts",
            "boundary_conflicts",
            "unknown_walk_duration",
            "candidate_only_virtual_links",
            "incomplete_calendar",
            "withheld_services",
            "inferred_connections",
            "unproven_service_month",
            "unproven_arrival_semantics",
            "unproven_operator_trip_identity",
            "reuse_permissions_pending",
        ],
        proof={name: digest(REPORTS / name) for name in required},
    )
    (REPORTS / "acceptance.json").write_bytes(encode(data))
    return public_gate(REPORTS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-only", action="store_true")
    args = parser.parse_args()
    result = public_gate(REPORTS) if args.public_only else build()
    print({k: v for k, v in result.items() if k != "proof"})
