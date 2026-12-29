"""Merge Line 10 evidence into the live P0 queue, retaining the historical queue IDs."""

from collections import defaultdict
from pathlib import Path

from .line10_loop import CHECKS, DATE, line10_view
from .p0_refresh import digest, rows


def apply_reviews(queue, table, ref):
    line10_view(table, ref)
    if digest(CHECKS / "receipts.jsonl") != ref["receiptsSha256"]:
        raise ValueError("10 号线公开来源摘要与安装包不符")
    source = {q["key"]: q for q in rows(CHECKS / "receipts.jsonl")}
    checks = {q["sourceKey"]: q for q in rows(CHECKS / "station_checks.jsonl")}
    findings = {q["sourceKey"]: q for q in rows(CHECKS / "poster_decisions.jsonl")}
    seen = {}
    manual = dict(
        checkedOn=DATE, secondsEvidence=False, serviceMonthProven=False, physicalTripConfirmed=False
    )

    def attach(key, *extra):
        proof = checks[key]
        if proof["imageSha256"] != source[key]["sha256"]:
            raise ValueError("站图摘要不一致")
        return [source[k] for k in dict.fromkeys((key, proof["detailKey"], *extra))]

    for item in queue:
        if item["lineId"] != "L10":
            continue
        dr = item["direction"]
        if item["issueType"] == "station_boundary_discrepancy":
            seen[item["station"], dr] = item
            continue
        key = item["sourceCandidates"][0]["key"]
        hit = findings.pop(key)
        check = checks[key]
        if (
            hit["imageSha256"] != check["imageSha256"]
            or check["station"] != item["station"]
            or check["direction"] != dr
            or check["dateGroup"] != item["dateGroup"]
            or check["peerSha256"] != check["reviewedSha256"]
        ):
            raise ValueError("已复核差异与原始队列不符")
        action = hit["action"]
        item.update(
            reviewStatus=action,
            conclusion={
                "candidate_minute": "use_poster_minute_only_in_reference_view",
                "extra_print_withheld": "no_supported_neighboring_run_for_extra_print",
                "row_wrap_confirmed": "keep_confirmed_hour_in_existing_candidate",
            }[action],
            manualReview={**manual, "posterChecked": True, "adjacentEventIds": hit["adjacentEventIds"]},
        )
        item["currentCandidate"].update(
            warningAtBoarding=False,
            printed=hit["printed"],
            accepted=hit["accepted"],
            retimed=False,
            minuteReference=action == "candidate_minute",
            referenceCount=check["count"],
        )
        item["sourceCandidates"] = attach(
            key,
            *hit["adjacentPosters"],
            check["archiveKey"],
            "github/17a3c350-line10.json5",
            "github/TODO.md",
            *(["github/issue33.json"] if action == "candidate_minute" else []),
        )
    if findings:
        raise ValueError("有站图未关联原始队列")

    def entry(r, kind, suffix, target):
        key = r["sourceKey"]
        proof = checks[key]
        return dict(
            queueId=f"p0-l10-{suffix}",
            lineId="L10",
            direction=r["direction"],
            dateGroup=r["dateGroup"],
            station=proof["station"],
            toStation=target,
            issueType=kind,
            eventIds=[],
            currentCandidate={},
            manualReview=manual.copy(),
        )

    for q in ref["boundaryIssues"]:
        key = q["sourceKey"]
        st, dr = checks[key]["station"], q["direction"]
        kind = q["kind"]
        item = seen.pop((st, dr), None) if kind == "short" else None
        if item is None:
            item = entry(q, "published_" + kind + "_minute_absent", kind + "-" + Path(key).stem, q["to"])
            queue.append(item)
        item.update(
            toStation=q["to"],
            dateGroup=q["dateGroup"],
            manualReview=manual.copy(),
            sourceCandidates=attach(key, "getTimeinfos.json"),
            reviewStatus="withheld_boundary_difference",
            conclusion="retain_both_publications_without_inventing_trains",
        )
        item["currentCandidate"].update(reference=q, retimed=False)
    if seen:
        raise ValueError("已有末班差异未核对")
    for q in ref["terminalConflicts"]:
        key = q["sourceKey"]
        item = entry(
            q, "terminal_marker_conflict", "terminal-" + str(q["firstEventId"]), q["candidateTerminal"]
        )
        item.update(
            eventIds=[q["firstEventId"]],
            sourceCandidates=attach(
                key, *q["corroboratingKeys"], "github/17a3c350-line10.json5", "github/TODO.md"
            ),
            reviewStatus="warning_terminal_only",
            conclusion="retain_supported_route_warn_or_exclude_disputed_boarding",
            currentCandidate={**q, "retimed": False, "warningAtBoarding": True},
        )
        queue.append(item)

    groups = defaultdict(list)
    for r in rows(CHECKS / "loop_joins.jsonl"):
        groups[r["direction"], r["dateGroup"]].append(r)
    if len(groups) != 4 or sum(map(len, groups.values())) != 911:
        raise ValueError("首尾接续台账缺失")
    for i, ((dr, day), links) in enumerate(groups.items(), 1):
        start, end = links[0]["sourceKeys"]
        queue.append(
            dict(
                queueId=f"p0-l10-seam-{i}",
                lineId="L10",
                direction=dr,
                dateGroup=day,
                station=checks[start]["station"],
                toStation=checks[end]["station"],
                issueType="loop_seam_inference",
                eventIds=[r["firstEventId"] for r in links],
                currentCandidate=dict(
                    links=len(links),
                    pairedIds=[r["nextEventId"] for r in links],
                    audit="line10_2026-12-29/loop_joins.jsonl",
                ),
                sourceCandidates=attach(start, end, "github/17a3c350-line10.json5"),
                manualReview=manual.copy(),
                reviewStatus="inferred_ordered_seam",
                conclusion="trial_only_no_vehicle_identity",
            )
        )
    item = entry(
        {"sourceKey": "images/751.jpg", "direction": "外环", "dateGroup": "工作日"},
        "passenger_start",
        "first-75310",
        "双井",
    )
    item.update(
        eventIds=[75310],
        currentCandidate=dict(passengerStart="双井", firstMinute=504, operationalOrigin="成寿寺"),
        sourceCandidates=attach(
            "images/751.jpg", "images/712.jpg", "github/dd61d407-line10.json5", "github/fixes.json"
        ),
        reviewStatus="restricted_origin",
        conclusion="no_boarding_before_shuangjing",
    )
    queue.append(item)
